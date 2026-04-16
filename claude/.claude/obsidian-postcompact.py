#!/usr/bin/env python3
"""
Obsidian PostCompact logger.
Fires when Claude Code compacts context — receives the auto-generated summary.
Uses Haiku to write a structured session entry to the project note + daily note.
Cost: ~$0.001 per compaction. Zero Sonnet tokens.
"""
import json
import os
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
MAX_SUMMARY_CHARS = 4000


def get_api_key() -> str:
    # Try env first, then ~/.claude/apikey, then ~/.anthropic/api_key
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


def call_haiku(prompt: str, api_key: str) -> str:
    url = "https://api.anthropic.com/v1/messages"
    payload = json.dumps({
        "model": MODEL,
        "max_tokens": 600,
        "messages": [{"role": "user", "content": prompt}]
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())["content"][0]["text"].strip()
    except urllib.error.HTTPError as e:
        return f"(Haiku error {e.code}: {e.reason})"
    except Exception as e:
        return f"(Haiku unavailable: {e})"


def find_project_note(project: str) -> Path | None:
    if not project:
        return None
    note_dir = VAULT / "01 Projects" / project
    if not note_dir.exists():
        return None
    notes = sorted(note_dir.glob("*.md"))
    return notes[0] if notes else None


def prepend_to_sessions(note_path: Path, entry: str) -> None:
    """Insert entry right after ## Sessions header."""
    content = note_path.read_text()
    if "## Sessions" in content:
        content = content.replace(
            "## Sessions\n",
            f"## Sessions\n{entry}\n\n",
            1,
        )
    else:
        content += f"\n## Sessions\n{entry}\n"
    note_path.write_text(content)


def update_change_log(note_path: Path, date: str, request: str, change: str, files: str) -> None:
    content = note_path.read_text()
    row = f"| {date} | {request} | {change} | {files} |"
    lines = content.split("\n")
    for i, line in enumerate(lines):
        # Find the header row (contains "Date" and "---" in next line)
        if line.strip().startswith("| Date"):
            if i + 1 < len(lines) and "---" in lines[i + 1]:
                lines.insert(i + 2, row)
                note_path.write_text("\n".join(lines))
                return


def main():
    # Read PostCompact hook input from stdin
    try:
        raw = sys.stdin.read()
        hook_input = json.loads(raw) if raw.strip() else {}
    except Exception:
        hook_input = {}

    summary = hook_input.get("summary", "")
    if not summary:
        return

    cwd = os.getcwd()
    vault_path = str(VAULT)
    oliver_root = os.environ.get("PROJECTS_ROOT", "/Volumes/SSD/Projects/Oliver")

    if cwd == vault_path or cwd.startswith(vault_path + "/"):
        project = "obsidian-vault"
    elif cwd.startswith(oliver_root + "/"):
        project = cwd[len(oliver_root) + 1:].split("/")[0]
    elif cwd == oliver_root:
        project = "Oliver (root)"
    else:
        project = cwd.split("/")[-1] or cwd

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M")

    api_key = get_api_key()

    # --- Generate structured log entry via Haiku ---
    if api_key:
        prompt = f"""You are writing a concise Obsidian session note. Extract the key information from the summary below.

Output ONLY the markdown block — no preamble, no explanation.

Format exactly:
### {date_str} – <5-word title>
**Requested:** <one sentence — what was asked>
**Done:** <one sentence — what was accomplished>
**Files:** <comma-separated key files, or —>

Summary (first {MAX_SUMMARY_CHARS} chars):
{summary[:MAX_SUMMARY_CHARS]}"""

        log_entry = call_haiku(prompt, api_key)

        # Also get a one-line change log summary
        cl_prompt = f"""From this summary, extract two very short strings for a change log table row.
Output ONLY valid JSON, no other text:
{{"request": "<10 words max>", "change": "<10 words max>", "files": "<key files or —>"}}

Summary: {summary[:1500]}"""
        cl_raw = call_haiku(cl_prompt, api_key)
        try:
            cl = json.loads(cl_raw)
        except Exception:
            cl = {"request": "Session", "change": "Context compacted", "files": "—"}
    else:
        # No API key — write a minimal entry using the raw summary (first 200 chars)
        snippet = summary[:200].replace("\n", " ")
        log_entry = f"### {date_str} – Context compacted\n**Done:** {snippet}…\n**Files:** —"
        cl = {"request": "Session", "change": "Context compacted", "files": "—"}

    # --- Write to project note ---
    note = find_project_note(project)
    if note:
        prepend_to_sessions(note, log_entry)
        update_change_log(note, date_str, cl["request"], cl["change"], cl["files"])

    # --- Write to daily note ---
    daily_dir = VAULT / "99 Daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    daily_note = daily_dir / f"{date_str}.md"
    if not daily_note.exists():
        daily_note.write_text(f"# {date_str}\n\n## Sessions\n\n")

    daily_entry = f"\n- {time_str} — Compacted | `{project}` — {cl['change']}\n"
    with open(daily_note, "a") as f:
        f.write(daily_entry)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[obsidian-postcompact] {e}", file=sys.stderr)
        sys.exit(0)
