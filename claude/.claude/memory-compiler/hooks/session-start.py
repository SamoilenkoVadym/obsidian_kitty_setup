"""
SessionStart hook - injects knowledge base context into every conversation.

This is the "context injection" layer. When Claude Code starts a session,
this hook reads the knowledge base index and recent daily log, then injects
them as additional context so Claude always "remembers" what it has learned.

If CWD matches a known Oliver project, it also injects tech-specific wiki
articles relevant to that project's stack.

Runs globally from any project directory. The hook resolves all paths via
config.py so they always point to the correct vault/wiki location.
"""

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Resolve paths via config.py (single source of truth for vault location)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from config import INDEX_FILE, DAILY_DIR, VAULT_DIR, KNOWLEDGE_DIR  # noqa: E402

MAX_CONTEXT_CHARS = 24_000
MAX_LOG_LINES = 30
PROJECTS_DIR = VAULT_DIR / "01 Projects"


def parse_frontmatter(text: str) -> dict:
    """Extract YAML frontmatter as a simple dict (key: value or key: [list])."""
    match = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return {}
    fm = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        # Handle inline array: [Python, FastAPI, Docker]
        if val.startswith("[") and val.endswith("]"):
            items = [x.strip().strip('"').strip("'") for x in val[1:-1].split(",")]
            fm[key] = [i for i in items if i]
        else:
            fm[key] = val.strip('"').strip("'")
    return fm


def detect_project_from_cwd() -> tuple[str | None, list[str]]:
    """
    Match CWD against local_path in project notes.
    Returns (project_name, tech_list) or (None, []).
    """
    cwd = str(Path.cwd())
    if not PROJECTS_DIR.exists():
        return None, []

    for project_folder in PROJECTS_DIR.iterdir():
        if not project_folder.is_dir():
            continue
        for note in project_folder.glob("*.md"):
            try:
                text = note.read_text(encoding="utf-8", errors="replace")
                fm = parse_frontmatter(text)
                local_path = fm.get("local_path", "")
                if local_path and cwd.startswith(str(local_path)):
                    name = fm.get("name", note.stem)
                    tech = fm.get("tech", [])
                    if isinstance(tech, str):
                        tech = [tech]
                    return name, tech
            except Exception:
                continue
    return None, []


def find_relevant_articles(tech_tags: list[str]) -> list[tuple[str, str]]:
    """
    Search wiki topic folders for articles relevant to the project's tech stack.
    Returns list of (article_path_str, content) — up to 3 articles.
    """
    if not KNOWLEDGE_DIR.exists():
        return []

    # Normalise tech tags for matching
    tech_lower = {t.lower() for t in tech_tags}

    # Topics that map to tech (check tech-patterns first, then architecture)
    priority_folders = ["tech-patterns", "architecture"]
    all_folders = [
        f for f in KNOWLEDGE_DIR.iterdir()
        if f.is_dir() and not f.name.startswith("_") and not f.name.startswith(".")
    ]

    # Sort: priority folders first
    all_folders.sort(key=lambda f: (0 if f.name in priority_folders else 1, f.name))

    matches: list[tuple[str, str]] = []

    for folder in all_folders:
        if len(matches) >= 3:
            break
        for article in sorted(folder.glob("*.md")):
            if article.name.startswith("_"):
                continue
            try:
                content = article.read_text(encoding="utf-8", errors="replace")
                # Check if any tech tag appears in the article file name or content header
                stem_lower = article.stem.lower()
                header_200 = content[:400].lower()
                for tag in tech_lower:
                    tag_short = tag.split("/")[-1].lower()  # "tech/fastapi" → "fastapi"
                    if tag_short in stem_lower or tag_short in header_200:
                        # Keep article short for context injection
                        lines = content.splitlines()
                        snippet = "\n".join(lines[:40])
                        rel = f"wiki/{folder.name}/{article.stem}"
                        matches.append((rel, snippet))
                        break
            except Exception:
                continue
            if len(matches) >= 3:
                break

    return matches


def get_recent_log() -> str:
    """Read the most recent daily log (today or yesterday)."""
    today = datetime.now(timezone.utc).astimezone()

    for offset in range(2):
        date = today - timedelta(days=offset)
        log_path = DAILY_DIR / f"{date.strftime('%Y-%m-%d')}.md"
        if log_path.exists():
            lines = log_path.read_text(encoding="utf-8").splitlines()
            # Return last N lines to keep context small
            recent = lines[-MAX_LOG_LINES:] if len(lines) > MAX_LOG_LINES else lines
            return "\n".join(recent)

    return "(no recent daily log)"


def build_context() -> str:
    """Assemble the context to inject into the conversation."""
    parts = []

    # Today's date
    today = datetime.now(timezone.utc).astimezone()
    parts.append(f"## Today\n{today.strftime('%A, %B %d, %Y')}")

    # Knowledge base index (the core retrieval mechanism)
    if INDEX_FILE.exists():
        index_content = INDEX_FILE.read_text(encoding="utf-8")
        parts.append(f"## Knowledge Base Index\n\n{index_content}")
    else:
        parts.append("## Knowledge Base Index\n\n(empty - no articles compiled yet)")

    # Project-aware wiki injection
    project_name, tech_tags = detect_project_from_cwd()
    if project_name and tech_tags:
        relevant = find_relevant_articles(tech_tags)
        if relevant:
            section = f"## Relevant Wiki Articles for {project_name}\n"
            section += f"Tech stack: {', '.join(tech_tags)}\n\n"
            for path, snippet in relevant:
                section += f"### [[{path}]]\n{snippet}\n\n---\n\n"
            parts.append(section)

    # Recent daily log
    recent_log = get_recent_log()
    parts.append(f"## Recent Daily Log\n\n{recent_log}")

    context = "\n\n---\n\n".join(parts)

    # Truncate if too long
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n\n...(truncated)"

    return context


def main():
    context = build_context()

    output = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": context,
        }
    }

    print(json.dumps(output))


if __name__ == "__main__":
    main()
