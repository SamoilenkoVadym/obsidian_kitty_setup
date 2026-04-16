"""
Compile raw articles from the Obsidian raw/ inbox into wiki topic articles.

Triggered automatically by launchd when new files appear in raw/.
Uses Claude Agent SDK to read each article and create structured wiki content.

Usage:
    uv run python scripts/compile-raw.py                    # compile all pending files
    uv run python scripts/compile-raw.py --file path/to.md  # compile one specific file
    uv run python scripts/compile-raw.py --dry-run          # show what would be compiled
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from config import (  # noqa: E402
    AGENTS_FILE,
    CONCEPTS_DIR,
    CONNECTIONS_DIR,
    INDEX_FILE,
    KNOWLEDGE_DIR,
    SCRIPTS_DIR,
    VAULT_DIR,
    now_iso,
    today_iso,
)
from utils import load_state, save_state, file_hash  # noqa: E402

# ── Paths ──────────────────────────────────────────────────────────────
RAW_DIR = VAULT_DIR / "raw"
PROCESSED_DIR = RAW_DIR / "_processed"
LOG_FILE = SCRIPTS_DIR / "compile-raw.log"
COOLDOWN_FILE = SCRIPTS_DIR / "last-raw-compile.json"
COOLDOWN_SECONDS = 30  # avoid double-trigger from iCloud sync events

# ── Logging ────────────────────────────────────────────────────────────
logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def get_pending_files() -> list[Path]:
    """Return raw/ files not yet compiled (skip _processed/, hidden, .icloud)."""
    if not RAW_DIR.exists():
        return []

    pending = []
    for f in RAW_DIR.iterdir():
        if f.name.startswith("."):
            continue
        if f.name.startswith("_"):
            continue
        if f.suffix in (".icloud", ".download"):
            continue  # iCloud sync temp files
        if f.is_file() and f.suffix in (".md", ".txt", ".pdf"):
            pending.append(f)

    return sorted(pending)


def check_cooldown() -> bool:
    """Return True if enough time has passed since the last compile."""
    import json
    if COOLDOWN_FILE.exists():
        try:
            state = json.loads(COOLDOWN_FILE.read_text())
            elapsed = time.time() - state.get("timestamp", 0)
            if elapsed < COOLDOWN_SECONDS:
                logging.info("Cooldown active (%.0fs elapsed, need %ds)", elapsed, COOLDOWN_SECONDS)
                return False
        except Exception:
            pass
    return True


def update_cooldown():
    import json
    COOLDOWN_FILE.write_text(json.dumps({"timestamp": time.time()}))


async def compile_raw_file(raw_path: Path) -> bool:
    """Compile a single raw article into wiki using Claude Agent SDK."""
    from claude_agent_sdk import (
        AssistantMessage,
        ClaudeAgentOptions,
        ResultMessage,
        TextBlock,
        query,
    )

    raw_content = raw_path.read_text(encoding="utf-8", errors="replace")

    # Read current wiki state for context
    master_index = INDEX_FILE.read_text(encoding="utf-8") if INDEX_FILE.exists() else "(empty)"

    # Read existing topic folders for context
    existing_topics = []
    for item in KNOWLEDGE_DIR.iterdir():
        if item.is_dir() and not item.name.startswith("_") and not item.name.startswith("."):
            existing_topics.append(item.name)

    prompt = f"""You are a wiki librarian. A new article has arrived in the raw/ inbox.
Read it and compile it into the knowledge base as a structured wiki article.

## Current Wiki State

### Master Index
{master_index}

### Existing Topic Folders
{', '.join(existing_topics) if existing_topics else '(none yet)'}

## Your Task

1. Read the raw article and identify its main topic
2. Choose the right topic folder:
   - Use an existing folder if it fits (e.g. "obsidian-rag", "concepts")
   - Create a new topic folder with a lowercase-hyphenated name if needed
3. Write a wiki article with:
   - YAML frontmatter:
     ```yaml
     ---
     title: "Human Readable Title"
     aliases: [alternative-name, another-alias]
     tags: [relevant, tags]
     sources: [raw/{raw_path.name}]
     created: {today_iso()}
     updated: {today_iso()}
     ---
     ```
   - Clear ## headings
   - **## Key Takeaways** section (bullet points, required)
   - [[wikilinks]] to related articles
   - Keep it concise — bullet points over paragraphs
4. Create or update the topic's `_index.md` (table with Article | Summary | Source | Updated)
5. Update `wiki/_master-index.md` — update the article count for the topic, or add new topic row

## File Paths
- Write wiki article to: {KNOWLEDGE_DIR}/{{topic}}/{{article-slug}}.md
- Topic index: {KNOWLEDGE_DIR}/{{topic}}/_index.md
- Master index: {INDEX_FILE}

## Conventions
- Article file names: lowercase-with-hyphens.md (e.g. "ai-agent-patterns.md")
- [[wikilinks]] format: [[wiki/topic/article|Display Name]]
- Every article must have at least 2 [[wikilinks]] to other articles
- Sources section at the bottom citing the raw file

## Raw Article to Compile

**File:** {raw_path.name}

{raw_content}
"""

    success = False
    try:
        async for message in query(
            prompt=prompt,
            options=ClaudeAgentOptions(
                cwd=str(ROOT),
                system_prompt={"type": "preset", "preset": "claude_code"},
                allowed_tools=["Read", "Write", "Edit", "Glob", "Grep"],
                permission_mode="acceptEdits",
                max_turns=25,
            ),
        ):
            if isinstance(message, ResultMessage):
                success = True
    except Exception as e:
        logging.error("Agent SDK error compiling %s: %s", raw_path.name, e)
        return False

    return success


def move_to_processed(raw_path: Path) -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    dest = PROCESSED_DIR / raw_path.name
    # Handle name collision
    if dest.exists():
        stem = raw_path.stem
        suffix = raw_path.suffix
        dest = PROCESSED_DIR / f"{stem}-{today_iso()}{suffix}"
    raw_path.rename(dest)
    logging.info("Moved %s → _processed/", raw_path.name)


def main():
    parser = argparse.ArgumentParser(description="Compile raw articles into wiki")
    parser.add_argument("--file", type=str, help="Compile a specific file")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be compiled")
    args = parser.parse_args()

    # Cooldown check (avoid double-firing from iCloud sync events)
    if not args.dry_run and not args.file:
        if not check_cooldown():
            print("Cooldown active — skipping. Run with --file to force.")
            return
        update_cooldown()

    # Determine files to compile
    if args.file:
        target = Path(args.file)
        if not target.is_absolute():
            target = RAW_DIR / target.name
        if not target.exists():
            print(f"Error: {args.file} not found")
            sys.exit(1)
        to_compile = [target]
    else:
        to_compile = get_pending_files()

    if not to_compile:
        print("raw/ is empty — nothing to compile.")
        logging.info("No pending files in raw/")
        return

    print(f"{'[DRY RUN] ' if args.dry_run else ''}Files to compile ({len(to_compile)}):")
    for f in to_compile:
        print(f"  - {f.name}")

    if args.dry_run:
        return

    # Compile each file
    for i, raw_path in enumerate(to_compile, 1):
        print(f"\n[{i}/{len(to_compile)}] Compiling: {raw_path.name}")
        logging.info("Compiling: %s", raw_path.name)

        success = asyncio.run(compile_raw_file(raw_path))

        if success:
            move_to_processed(raw_path)
            print(f"  Done — moved to _processed/")
            logging.info("Compiled OK: %s", raw_path.name)
        else:
            print(f"  Failed — file left in raw/ for retry")
            logging.error("Compile failed: %s", raw_path.name)

    print("\nRaw compilation complete.")


if __name__ == "__main__":
    main()
