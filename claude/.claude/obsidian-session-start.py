#!/usr/bin/env python3
"""
Obsidian SessionStart context injector.
Fires at every Claude Code session start (any directory).
Reads the current project's Obsidian note + pending commands,
outputs them as additionalContext — injected before session loads.

New in v2:
- Auto-creates stub note if project directory exists but note doesn't
- Detects stub notes and prompts Claude to enrich them
- Writes session start timestamp for duration tracking
"""
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Recursion guard: exit silently if we're inside a flush.py / Agent SDK session
if os.environ.get("CLAUDE_INVOKED_BY"):
    sys.exit(0)

_DEFAULT_VAULT = str(Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/VadymSamoilenko")
VAULT = Path(os.environ.get("OBSIDIAN_VAULT", _DEFAULT_VAULT))
OLIVER_ROOT = os.environ.get("PROJECTS_ROOT", "/Volumes/SSD/Projects/Oliver")
MAX_SESSION_LINES = 50

# Map special paths → vault project folder names
PATH_TO_PROJECT = {
    str(VAULT): "obsidian-vault",
    OLIVER_ROOT: None,  # root → no specific project
}


def find_project_note(project: str) -> Path | None:
    if not project:
        return None
    note_dir = VAULT / "01 Projects" / project
    if not note_dir.exists():
        return None
    notes = sorted(note_dir.glob("*.md"))
    return notes[0] if notes else None


def create_stub_note(project: str) -> Path:
    """Create a minimal project note when none exists."""
    title = project.replace("-", " ").replace("_", " ").title()
    note_dir = VAULT / "01 Projects" / project
    note_dir.mkdir(parents=True, exist_ok=True)
    note_path = note_dir / f"{title}.md"
    today = datetime.now().strftime("%Y-%m-%d")
    note_path.write_text(f"""---
name: "{title}"
client: "TBD"
status: active
tech: []
local_path: /Volumes/SSD/Projects/Oliver/{project}
deploy:
url:
tags:
  - project
created: {today}
---

## Overview
> New project — fill in during first session.

## Tech Stack
- **Frontend:**
- **Backend:**
- **Infrastructure:**

## Deployment
- **Local path:** `/Volumes/SSD/Projects/Oliver/{project}`

## Sessions

## Change Log
| Date | Requested | Changed | Files |
|------|-----------|---------|-------|

## Related
""")
    return note_path


def is_stub(note_path: Path) -> bool:
    """Return True if note has never had a real session logged."""
    content = note_path.read_text()
    sessions = extract_sessions_section(content)
    # Stub: Sessions section is empty or only has the "catalogued" placeholder
    lines = [l.strip() for l in sessions.split("\n") if l.strip()]
    real_sessions = [l for l in lines if l.startswith("###")]
    if not real_sessions:
        return True
    stub_markers = ["Project catalogued", "Initial setup", "Note created"]
    return len(real_sessions) == 1 and any(m in sessions for m in stub_markers)


def extract_sessions_section(text: str) -> str:
    lines = text.split("\n")
    collecting = False
    result = []
    for line in lines:
        if line.startswith("## Sessions"):
            collecting = True
        elif line.startswith("## ") and collecting:
            break
        if collecting:
            result.append(line)
    return "\n".join(result[:MAX_SESSION_LINES])


def extract_pending_commands(text: str) -> str:
    lines = text.split("\n")
    collecting = False
    result = []
    for line in lines:
        if "## Pending" in line or "## 🔴 Pending" in line:
            collecting = True
        elif line.startswith("## Done") or line.startswith("## ✅"):
            break
        if collecting:
            result.append(line)
    useful = [l for l in result if l.strip() and "|" in l and "---" not in l and "Command" not in l]
    return "\n".join(result) if useful else ""


def write_session_timestamp():
    """Write start timestamp for duration tracking by Stop hook."""
    ts_file = Path.home() / ".claude" / ".obsidian-session-start"
    try:
        ts_file.write_text(datetime.now().isoformat())
    except Exception:
        pass


def main():
    cwd = os.getcwd()

    # Resolve project from known path mappings first
    if cwd in PATH_TO_PROJECT:
        project = PATH_TO_PROJECT[cwd]
    elif cwd.startswith(str(VAULT) + "/") or cwd.startswith(str(VAULT) + os.sep):
        project = "obsidian-vault"
    elif cwd.startswith(OLIVER_ROOT + "/"):
        project = cwd[len(OLIVER_ROOT) + 1:].split("/")[0]
    else:
        project = None

    # Write start timestamp for duration tracking
    write_session_timestamp()

    context_parts = []

    if project:
        note = find_project_note(project)

        # Auto-create note if project exists on disk but has no vault note
        if note is None:
            project_disk_path = Path(OLIVER_ROOT) / project
            if project_disk_path.exists():
                note = create_stub_note(project)
                context_parts.append(
                    f"[Obsidian] Auto-created stub note for new project `{project}`. "
                    f"Read CLAUDE.md, README, package.json/requirements.txt, docker-compose.yml, "
                    f"and recent git log to fill in Overview, Tech Stack, and Deployment sections."
                )

        if note:
            # Check if stub — prompt enrichment
            if is_stub(note):
                context_parts.append(
                    f"[Obsidian] Project note for `{project}` is a stub with no real sessions. "
                    f"Before starting work, read /Volumes/SSD/Projects/Oliver/{project}/ "
                    f"(CLAUDE.md, README, package.json, requirements.txt, docker-compose.yml) "
                    f"and fill in the note's Overview, Tech Stack, and Deployment sections."
                )
            else:
                sessions = extract_sessions_section(note.read_text())
                if sessions:
                    context_parts.append(
                        f"[Obsidian — {project}]\n{sessions}"
                    )

    # Inject pending commands if any
    pending_note = VAULT / "02 Areas" / "Pending Commands.md"
    if pending_note.exists():
        pending = extract_pending_commands(pending_note.read_text())
        if pending:
            context_parts.append(
                f"[⚠️ Pending server commands — check these]\n{pending}"
            )

    if context_parts:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "\n\n---\n\n".join(context_parts)
            }
        }))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"[obsidian-session-start] {e}", file=sys.stderr)
        sys.exit(0)
