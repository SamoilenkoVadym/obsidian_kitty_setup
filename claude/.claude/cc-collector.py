#!/usr/bin/env python3
"""
CC Dashboard Collector
======================
Reads recent Claude Code session logs from ~/.claude/projects/ and POSTs them
to the CC Dashboard API. Designed to run as a Claude Code Stop hook.

Setup:
  1. Save this file to ~/.claude/cc-collector.py
  2. In your Claude Code settings.json, add:
       "hooks": {
         "Stop": [{"hooks": [{"type": "command",
           "command": "CC_API_KEY=cc_YOUR_KEY CC_SERVER=https://your-server/cc-dashboard python3 ~/.claude/cc-collector.py 2>/dev/null || true",
           "async": true, "statusMessage": "Syncing to CC Dashboard…"}]}]
       }

Environment variables:
  CC_API_KEY    — your API key from CC Dashboard
  CC_SERVER     — full base URL, e.g. https://optical-dev.oliver.solutions/cc-dashboard
  CC_ROOT_PATH  — (optional) label for your projects root dir
  CC_LOOKBACK   — how many hours back to scan (default: 2)
"""
import json
import os
import re
import subprocess
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Recursion guard: exit silently if we're inside a flush.py / Agent SDK session
if os.environ.get("CLAUDE_INVOKED_BY"):
    import sys; sys.exit(0)

# ── Config ────────────────────────────────────────────────────────────────────
API_KEY   = os.environ.get("CC_API_KEY", "")
SERVER    = os.environ.get("CC_SERVER", "https://optical-dev.oliver.solutions/cc-dashboard").rstrip("/")
ROOT_PATH = os.environ.get("CC_ROOT_PATH", str(Path.home()))
LOOKBACK_HOURS = int(os.environ.get("CC_LOOKBACK", "2"))

CLAUDE_PROJECTS = Path.home() / ".claude" / "projects"
STATE_FILE = Path.home() / ".claude" / ".cc-collector-state.json"

# Tools that indicate meaningful work (skip internal/meta tools)
SKIP_TOOLS = {"ExitPlanMode", "EnterPlanMode", "TodoWrite", "TodoRead",
              "TaskCreate", "TaskUpdate", "TaskGet", "TaskList"}


# ── State ─────────────────────────────────────────────────────────────────────
def _load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except Exception:
            pass
    return {}


def _save_state(state: dict):
    STATE_FILE.write_text(json.dumps(state, default=str))


# ── Session parsing ───────────────────────────────────────────────────────────
def _active_hours(timestamps: list, gap_minutes: int = 60) -> float:
    if not timestamps:
        return 0.25
    if len(timestamps) < 2:
        return 0.5
    total = 0.0
    gap_sec = gap_minutes * 60
    for i in range(1, len(timestamps)):
        diff = (timestamps[i] - timestamps[i - 1]).total_seconds()
        if diff <= gap_sec:
            total += diff
    total += 15 * 60  # 15min overhead per session
    return max(total / 3600, 0.25)


def _extract_work(messages: list) -> dict:
    agent_tasks, files_changed, bash_ops = [], set(), []
    seen_agents = set()

    for obj in messages:
        msg = obj.get("message", {})
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        content = msg.get("content", [])
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = block.get("name", "")
            inp = block.get("input", {})
            if name in SKIP_TOOLS:
                continue
            if name == "Agent":
                desc = inp.get("description", "").strip()
                if desc and desc not in seen_agents:
                    agent_tasks.append(desc)
                    seen_agents.add(desc)
            elif name in ("Write", "Edit", "NotebookEdit"):
                fp = inp.get("file_path", "")
                if fp and not fp.endswith(".md"):
                    files_changed.add(fp.split("/")[-1])
            elif name == "Bash":
                cmd = inp.get("command", "").strip()
                if any(cmd.startswith(p) for p in
                       ("git commit", "git push", "npm run", "npm install",
                        "docker", "python", "pytest", "uv ")):
                    short = cmd.split("\n")[0][:80]
                    if short not in bash_ops:
                        bash_ops.append(short)

    return {
        "agent_tasks": agent_tasks[:6],
        "files_changed": sorted(files_changed)[:10],
        "bash_ops": bash_ops[:4],
    }


def _tool_counts(messages: list) -> dict:
    counts = defaultdict(int)
    for obj in messages:
        msg = obj.get("message", {})
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        for block in (msg.get("content") or []):
            if isinstance(block, dict) and block.get("type") == "tool_use":
                name = block.get("name", "")
                if name and name not in SKIP_TOOLS:
                    counts[name] += 1
    return dict(counts)


def _git_commits(repo_path: Path, start: datetime, end: datetime) -> list:
    try:
        since = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        until = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        result = subprocess.run(
            ["git", "-C", str(repo_path), "log",
             f"--after={since}", f"--before={until}",
             "--pretty=format:%s", "--no-merges"],
            capture_output=True, text=True, timeout=5,
        )
        return [l.strip() for l in result.stdout.splitlines() if l.strip()]
    except Exception:
        return []


def _build_summary(commits: list, work: dict) -> str:
    if commits:
        return "\n".join(f"• {c}" for c in commits[:8])
    parts = [f"• {t}" for t in work["agent_tasks"]]
    if work["files_changed"]:
        parts.append("Files: " + ", ".join(work["files_changed"]))
    return "\n".join(parts) if parts else "—"


def _slug_to_name(folder_name: str) -> str:
    # Strip common path prefixes like "-Volumes-SSD-Projects-Oliver-"
    # Keep only the last segment
    parts = folder_name.split("-")
    # Find where the actual project slug starts (heuristic: last non-empty segment after common prefix)
    return folder_name.replace("-", " ").replace("_", " ").title().strip()


# ── Main scan ─────────────────────────────────────────────────────────────────
def _root_prefix(root_path: str) -> str:
    """Convert /Volumes/SSD/Projects/Oliver → -Volumes-SSD-Projects-Oliver"""
    return root_path.rstrip("/").replace("/", "-")


def collect() -> list:
    if not CLAUDE_PROJECTS.exists():
        return []

    state = _load_state()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)
    sessions_to_send = []

    # Derive the expected folder name prefix from ROOT_PATH so we only pick up
    # projects that live under the configured root (same logic as time_tracker.py).
    folder_prefix = _root_prefix(ROOT_PATH)  # e.g. "-Volumes-SSD-Projects-Oliver"

    for folder in sorted(CLAUDE_PROJECTS.iterdir()):
        if not folder.is_dir():
            continue
        folder_key = folder.name

        # Only process folders that are exactly the root dir or a child of it
        if folder_key != folder_prefix and not folder_key.startswith(folder_prefix + "-"):
            continue

        # Infer project slug: strip machine path prefix, use last component
        slug = _infer_slug(folder_key)

        # Raw sessions grouped by session_id
        raw_sessions: dict = defaultdict(lambda: {"timestamps": [], "messages": []})

        for jf in sorted(folder.glob("*.jsonl")):
            # Skip if file hasn't been modified since last run + cutoff
            mtime = datetime.fromtimestamp(jf.stat().st_mtime, tz=timezone.utc)
            last_sync = state.get(str(jf))
            if last_sync and mtime <= datetime.fromisoformat(last_sync):
                continue

            try:
                with open(jf, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        ts = obj.get("timestamp")
                        sid = obj.get("sessionId")
                        if not ts or not sid:
                            continue
                        try:
                            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                        except ValueError:
                            continue
                        if dt < cutoff:
                            continue
                        raw_sessions[sid]["timestamps"].append(dt)
                        raw_sessions[sid]["messages"].append(obj)
            except Exception:
                continue

            # Update state
            state[str(jf)] = datetime.now(timezone.utc).isoformat()

        # Try to find repo root
        # Derive repo path from folder name by replacing dashes with slashes after common prefix
        repo_path = _infer_repo_path(folder_key)

        repo_url = _get_repo_url(repo_path)

        for sid, data in raw_sessions.items():
            if not data["timestamps"]:
                continue

            paired = sorted(zip(data["timestamps"], data["messages"]), key=lambda x: x[0])

            # Split by calendar day
            day_buckets: dict = defaultdict(lambda: {"timestamps": [], "messages": []})
            for dt, obj in paired:
                day_buckets[dt.strftime("%Y-%m-%d")]["timestamps"].append(dt)
                day_buckets[dt.strftime("%Y-%m-%d")]["messages"].append(obj)

            for date_str, bucket in day_buckets.items():
                ts_sorted = bucket["timestamps"]
                start = ts_sorted[0]
                end = ts_sorted[-1]
                hours = _active_hours(ts_sorted)
                work = _extract_work(bucket["messages"])
                tools = _tool_counts(bucket["messages"])
                commits = _git_commits(repo_path, start, end) if (repo_path and repo_path.exists()) else []
                summary = _build_summary(commits, work)

                sessions_to_send.append({
                    "session_id": sid,
                    "project_slug": slug,
                    "date": date_str,
                    "start_at": start.isoformat(),
                    "end_at": end.isoformat(),
                    "message_count": len(ts_sorted),
                    "active_hours": round(hours, 4),
                    "work_summary": summary,
                    "commits": commits,
                    "tools_used": tools,
                    "files_changed": work["files_changed"],
                    "repo_url": repo_url,
                    "raw_stats": {},
                })

    _save_state(state)
    return sessions_to_send


def _infer_slug(folder_name: str) -> str:
    """Strip root prefix, return full project slug.
    '-Volumes-SSD-Projects-Oliver-ford-gechub-sftp' → 'ford-gechub-sftp'
    '-Volumes-SSD-Projects-Oliver' (root itself)    → 'general'
    """
    prefix = _root_prefix(ROOT_PATH).lstrip("-")  # e.g. "Volumes-SSD-Projects-Oliver"
    name = folder_name.lstrip("-")
    if name == prefix:
        return "general"
    if name.startswith(prefix + "-"):
        return name[len(prefix) + 1:]
    # fallback: last segment
    return name.split("-")[-1] or name


def _infer_repo_path(folder_name: str) -> Path | None:
    """Resolve the filesystem path for a Claude project folder.
    Uses ROOT_PATH + slug as the primary lookup (exact match).
    Falls back to a heuristic path walk for edge cases.
    """
    try:
        slug = _infer_slug(folder_name)
        if slug == "general":
            return Path(ROOT_PATH)
        # Direct lookup: ROOT_PATH / slug is the expected on-disk folder
        direct = Path(ROOT_PATH) / slug
        if direct.exists() and direct.is_dir():
            return direct
        # Some repos use underscores where the slug has dashes
        direct_underscore = Path(ROOT_PATH) / slug.replace("-", "_")
        if direct_underscore.exists() and direct_underscore.is_dir():
            return direct_underscore
        # Fallback: walk up from the heuristic slash-replaced path
        path_str = "/" + folder_name.lstrip("-").replace("-", "/")
        p = Path(path_str)
        while p != p.parent:
            if p.exists() and p.is_dir():
                return p
            p = p.parent
    except Exception:
        pass
    return None


def _get_repo_url(repo_path: Path | None) -> str:
    """Return the HTTPS remote URL for the repo at repo_path, or ''."""
    if not repo_path or not (repo_path / ".git").exists():
        return ""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_path), "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=3,
        )
        raw = result.stdout.strip()
        if not raw:
            return ""
        # git@bitbucket.org:zlalani/repo.git  →  https://bitbucket.org/zlalani/repo
        # git@github.com:org/repo.git         →  https://github.com/org/repo
        if raw.startswith("git@"):
            raw = re.sub(r"^git@([^:]+):", r"https://\1/", raw)
        # Strip basic-auth userinfo: https://user@host/path → https://host/path
        raw = re.sub(r"https://[^@/]+@", "https://", raw)
        # Strip trailing .git
        raw = raw.removesuffix(".git")
        if not raw.endswith("/"):
            raw += "/"
        return raw
    except Exception:
        return ""


# ── Send ──────────────────────────────────────────────────────────────────────
def send(sessions: list):
    if not sessions:
        return
    payload = json.dumps({
        "root_path": ROOT_PATH,
        "sessions": sessions,
    })

    import urllib.request
    req = urllib.request.Request(
        f"{SERVER}/api/ingest",
        data=payload.encode(),
        headers={
            "Content-Type": "application/json",
            "X-API-Key": API_KEY,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            result = json.loads(resp.read())
    except Exception as e:
        pass  # silent fail — hook must not block Claude


if __name__ == "__main__":
    if not API_KEY:
        raise SystemExit("CC_API_KEY not set")
    sessions = collect()
    if sessions:
        send(sessions)
