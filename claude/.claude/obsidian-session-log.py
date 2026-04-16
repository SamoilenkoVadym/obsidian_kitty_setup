#!/usr/bin/env python3
"""
Obsidian Stop hook — writes structured session data to:
  1. 99 Daily/YYYY-MM-DD.md          (session log entry)
  2. 01 Projects/{project}/*.md      (Sessions, Change Log, Timeline, frontmatter)

Uses a single Haiku call to produce Asked/Done summary + Change Log row.
Git info (last_commit, commits count, new timeline rows) is read directly.

Cost: ~$0.001 per session. Runs async — never blocks Claude from stopping.
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
import urllib.request
import urllib.error

# Recursion guard: exit silently if we're inside a flush.py / Agent SDK session
if os.environ.get("CLAUDE_INVOKED_BY"):
    sys.exit(0)

_DEFAULT_VAULT = str(Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/VadymSamoilenko")
VAULT = Path(os.environ.get("OBSIDIAN_VAULT", _DEFAULT_VAULT))
MODEL = "claude-haiku-4-5-20251001"
MAX_TRANSCRIPT_CHARS = 6000
SKIP_PROJECTS = {"obsidian-vault", "Oliver (root)", "memory-compiler", "aimpress"}


# ── API ──────────────────────────────────────────────────────────────────────

def get_api_key() -> str:
    for source in [
        lambda: os.environ.get("ANTHROPIC_API_KEY", ""),
        lambda: Path.home().joinpath(".claude/apikey").read_text().strip()
            if Path.home().joinpath(".claude/apikey").exists() else "",
        lambda: Path.home().joinpath(".anthropic/api_key").read_text().strip()
            if Path.home().joinpath(".anthropic/api_key").exists() else "",
    ]:
        try:
            key = source()
            if key:
                return key
        except Exception:
            continue
    return ""


def call_haiku(prompt: str, api_key: str, max_tokens: int = 500) -> str:
    url = "https://api.anthropic.com/v1/messages"
    payload = json.dumps({
        "model": MODEL,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}]
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read())["content"][0]["text"].strip()
    except Exception as e:
        return f"(Haiku error: {e})"


# ── Transcript ───────────────────────────────────────────────────────────────

def extract_transcript_text(transcript_path: str) -> str:
    path = Path(transcript_path)
    if not path.exists():
        return ""

    user_msgs, assistant_msgs = [], []
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except Exception:
                continue
            msg = entry.get("message", entry)
            role = msg.get("role", entry.get("type", ""))
            content = msg.get("content", "")
            text = ""
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "text":
                        text += block.get("text", "")
            text = text.strip()
            if not text:
                continue
            if role in ("user", "human"):
                user_msgs.append(text[:500])
            elif role in ("assistant", "ai"):
                assistant_msgs.append(text[:500])
    except Exception:
        return ""

    if not user_msgs and not assistant_msgs:
        return ""

    parts = [f"USER: {m}" for m in user_msgs[:3]]
    parts += [f"ASSISTANT: {m}" for m in assistant_msgs[-2:]]
    return "\n\n".join(parts)


# ── Session duration ─────────────────────────────────────────────────────────

def get_session_duration() -> str:
    ts_file = Path.home() / ".claude" / ".obsidian-session-start"
    try:
        if ts_file.exists():
            start = datetime.fromisoformat(ts_file.read_text().strip())
            minutes = int((datetime.now() - start).total_seconds() / 60)
            ts_file.unlink()
            return "<1min" if minutes < 1 else f"{minutes}min"
    except Exception:
        pass
    return ""


# ── Project resolution ───────────────────────────────────────────────────────

def get_project_name(cwd: str) -> str:
    vault_path = str(VAULT)
    oliver_root = os.environ.get("PROJECTS_ROOT", "/Volumes/SSD/Projects/Oliver")
    if cwd == vault_path or cwd.startswith(vault_path + "/"):
        return "obsidian-vault"
    elif cwd.startswith(oliver_root + "/"):
        return cwd[len(oliver_root) + 1:].strip("/").split("/")[0]
    elif cwd == oliver_root:
        return "Oliver (root)"
    else:
        return cwd.split("/")[-1] or cwd


def find_project_note(project: str) -> Path | None:
    if not project or project in SKIP_PROJECTS:
        return None
    note_dir = VAULT / "01 Projects" / project
    if not note_dir.exists():
        return None
    notes = sorted(note_dir.glob("*.md"))
    return notes[0] if notes else None


# ── Git helpers ───────────────────────────────────────────────────────────────

def git_run(args: list[str], cwd: str) -> str:
    try:
        r = subprocess.run(
            ["git"] + args, cwd=cwd,
            capture_output=True, text=True, timeout=5
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def get_git_info(cwd: str, since_date: str) -> tuple[str, int, list[tuple[str, str]]]:
    """Returns (latest_commit_date, total_count, [(date, msg), ...] new since since_date)."""
    if not git_run(["rev-parse", "--git-dir"], cwd):
        return "", 0, []

    latest_date = git_run(["log", "-1", "--format=%cd", "--date=short"], cwd)
    total_str = git_run(["rev-list", "--count", "HEAD"], cwd)
    total = int(total_str) if total_str.isdigit() else 0

    new_commits: list[tuple[str, str]] = []
    if since_date and latest_date and latest_date > since_date:
        raw = git_run(["log", f"--after={since_date}", "--format=%cd|%s", "--date=short"], cwd)
        for line in raw.splitlines():
            if "|" in line:
                date, msg = line.split("|", 1)
                date = date.strip()
                # strictly after since_date (git --after includes the date itself)
                if date > since_date:
                    new_commits.append((date, msg.strip().replace("|", "/")))

    return latest_date, total, new_commits


# ── Note editing helpers ──────────────────────────────────────────────────────

def get_frontmatter_value(note_path: Path, key: str) -> str:
    try:
        parts = note_path.read_text().split("---", 2)
        if len(parts) >= 2:
            for line in parts[1].splitlines():
                if line.startswith(f"{key}:"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    return ""


def update_frontmatter(note_path: Path, updates: dict[str, str]) -> None:
    try:
        content = note_path.read_text()
        parts = content.split("---", 2)
        if len(parts) < 3:
            return
        fm = parts[1]
        for key, value in updates.items():
            fm = re.sub(rf"^{re.escape(key)}:.*$", f"{key}: {value}", fm, flags=re.MULTILINE)
        note_path.write_text("---" + fm + "---" + parts[2])
    except Exception:
        pass


def prepend_to_sessions(note_path: Path, entry: str) -> None:
    """Insert entry right after ## Sessions header (latest first)."""
    content = note_path.read_text()
    if "## Sessions" in content:
        content = content.replace("## Sessions\n", f"## Sessions\n{entry}\n", 1)
    else:
        content += f"\n## Sessions\n{entry}\n"
    note_path.write_text(content)


def prepend_table_row(note_path: Path, section_header: str, row: str) -> None:
    """Insert a row immediately after the separator line of a Markdown table."""
    content = note_path.read_text()
    if section_header not in content:
        return
    lines = content.splitlines(keepends=True)
    in_section = False
    table_rows_seen = 0
    insert_idx = None
    for i, line in enumerate(lines):
        if section_header in line:
            in_section = True
            continue
        if in_section:
            stripped = line.strip()
            if stripped.startswith("|"):
                table_rows_seen += 1
                if table_rows_seen == 2:   # header row + separator row → insert after this
                    insert_idx = i + 1
                    break
            elif stripped and not stripped.startswith("|"):
                break   # left the table without finding it
    if insert_idx is not None:
        lines.insert(insert_idx, row + "\n")
        note_path.write_text("".join(lines))


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    try:
        raw = sys.stdin.read()
        hook_input = json.loads(raw) if raw.strip() else {}
    except Exception:
        hook_input = {}

    transcript_path = hook_input.get("transcript_path", "")
    cwd = os.getcwd()
    project = get_project_name(cwd)

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M")
    duration = get_session_duration()
    duration_str = f" ({duration})" if duration else ""

    transcript_text = extract_transcript_text(transcript_path) if transcript_path else ""
    api_key = get_api_key()

    # ── Find project note + git state ────────────────────────────────────────
    project_note = find_project_note(project)
    last_commit_in_note = get_frontmatter_value(project_note, "last_commit") if project_note else ""
    latest_git_date, total_commits, new_commits = get_git_info(cwd, last_commit_in_note)

    # ── Single Haiku call — Asked / Done / Change Log row ───────────────────
    requested = "—"
    done = "—"
    changelog_row = None

    if api_key and transcript_text:
        prompt = f"""You are writing a concise Obsidian log for a developer session.

Analyse the transcript and output EXACTLY 3 lines — no preamble, no headers:

Line 1 (Asked): one short sentence — what the developer asked for
Line 2 (Done): one short sentence — what was accomplished
Line 3 (Log): a Markdown table row with 3 pipe-separated values (no leading/trailing pipes):
  <short label for what was requested> | <what was changed, comma-separated> | <files changed, comma-separated>

Example Line 3: Logo update | Replace SVG in sidebar and PDF | Sidebar.tsx, PDFReport.tsx

Transcript:
{transcript_text[:MAX_TRANSCRIPT_CHARS]}"""

        summary = call_haiku(prompt, api_key, max_tokens=500)
        lines = [l.strip() for l in summary.strip().splitlines() if l.strip()]

        def strip_prefix(s: str, *prefixes: str) -> str:
            for p in prefixes:
                s = s.removeprefix(p)
            return s.strip()

        if lines:
            requested = strip_prefix(lines[0], "Line 1 (Asked):", "Asked:")
        if len(lines) > 1:
            done = strip_prefix(lines[1], "Line 2 (Done):", "Done:")
        if len(lines) > 2:
            raw_log = strip_prefix(lines[2], "Line 3 (Log):", "Log:")
            # Wrap into a full table row
            changelog_row = f"| {date_str} | {raw_log} |"

    # ── 1. Daily note ────────────────────────────────────────────────────────
    daily_dir = VAULT / "99 Daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    daily_note = daily_dir / f"{date_str}.md"

    if not daily_note.exists():
        daily_note.write_text(f"---\ndate: {date_str}\ntags: [daily]\n---\n\n## Session Log\n\n")

    content = daily_note.read_text()
    if "## Session Log" not in content:
        with open(daily_note, "a") as f:
            f.write("\n## Session Log\n\n")

    if api_key and transcript_text:
        daily_entry = (
            f"- {time_str}{duration_str} | `{project}`\n"
            f"  - **Asked:** {requested}\n"
            f"  - **Done:** {done}\n"
        )
    else:
        daily_entry = f"- {time_str}{duration_str} — session ended | `{project}`\n"

    with open(daily_note, "a") as f:
        f.write(daily_entry)

    # ── 2. Project note updates ──────────────────────────────────────────────
    if not project_note:
        return

    if api_key and transcript_text:
        # Sessions (latest first)
        title = " ".join(requested.rstrip(".").split()[:6])
        session_entry = (
            f"### {date_str} – {title}\n"
            f"**Asked:** {requested}\n"
            f"**Done:** {done}\n"
        )
        prepend_to_sessions(project_note, session_entry)

        # Change Log
        if changelog_row:
            prepend_table_row(project_note, "## Change Log", changelog_row)

    # Timeline — new git commits (each as its own row, newest first)
    for commit_date, commit_msg in new_commits:
        prepend_table_row(project_note, "## Timeline", f"| {commit_date} | {commit_msg} |")

    # Frontmatter — last_commit + commits count
    fm_updates: dict[str, str] = {}
    if latest_git_date:
        fm_updates["last_commit"] = latest_git_date
    if total_commits:
        fm_updates["commits"] = str(total_commits)
    if fm_updates:
        update_frontmatter(project_note, fm_updates)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[obsidian-session-log] {e}", file=sys.stderr)
        sys.exit(0)
