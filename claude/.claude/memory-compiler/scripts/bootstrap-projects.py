"""
Bootstrap the wiki with cross-cutting knowledge from all Obsidian project notes.

Reads all 01 Projects/ notes and extracts:
- Tech stack patterns (FastAPI+Docker, Socket.IO, GCP deployment, etc.)
- Architecture patterns (multi-agent, hotfolder daemon, real-time, etc.)
- Client-specific knowledge (Ford, Barclays, H&M, L'Oréal patterns)
- A navigable projects overview for cross-project navigation

Run once to seed the wiki. After that, sessions auto-compile via flush.py.

Usage:
    uv run python scripts/bootstrap-projects.py
    uv run python scripts/bootstrap-projects.py --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from config import (  # noqa: E402
    AGENTS_FILE,
    CONNECTIONS_DIR,
    INDEX_FILE,
    KNOWLEDGE_DIR,
    SCRIPTS_DIR,
    VAULT_DIR,
    now_iso,
    today_iso,
)

PROJECTS_DIR = VAULT_DIR / "01 Projects"


def read_project_notes() -> list[tuple[str, str]]:
    """Read all project .md notes. Returns list of (filename, content)."""
    notes = []
    for project_folder in sorted(PROJECTS_DIR.iterdir()):
        if not project_folder.is_dir():
            continue
        for note in project_folder.glob("*.md"):
            content = note.read_text(encoding="utf-8", errors="replace")
            # Include frontmatter + Overview + Tech Stack + Deployment
            # Skip the Sessions/Change Log sections (too much noise for bootstrap)
            sections = []
            in_skip_section = False
            for line in content.split("\n"):
                if line.startswith("## Sessions") or line.startswith("## Change Log"):
                    in_skip_section = True
                elif line.startswith("## ") and in_skip_section:
                    in_skip_section = False
                if not in_skip_section:
                    sections.append(line)
            trimmed = "\n".join(sections).strip()
            notes.append((note.name, trimmed))
    return notes


async def run_bootstrap(notes: list[tuple[str, str]]) -> None:
    from claude_agent_sdk import (
        ClaudeAgentOptions,
        ResultMessage,
        query,
    )

    # Build the combined notes context
    notes_context = "\n\n---\n\n".join(
        f"### {name}\n{content}" for name, content in notes
    )

    master_index = INDEX_FILE.read_text(encoding="utf-8") if INDEX_FILE.exists() else "(empty)"

    prompt = f"""You are a wiki librarian bootstrapping a knowledge base from project notes.

Below are {len(notes)} project notes from an Oliver Agency developer (Vadym).
Each note describes a real project with its tech stack, architecture, and deployment.

Your job: extract CROSS-CUTTING knowledge that is useful when working on any project —
NOT project-specific histories (those stay in 01 Projects/).

## What to create

### 1. wiki/projects-overview/_index.md
A navigable table of all projects:
| Project | Client | Status | Tech Stack | Server |
|---------|--------|--------|-----------|--------|
One row per project. This is the "map" for cross-project navigation.

### 2. Tech stack pattern articles
For each significant tech combination used across multiple projects, create one article.
Focus on patterns that repeat across 2+ projects. Examples:
- `wiki/tech-patterns/fastapi-docker-gcp.md` — FastAPI + Docker + GCP pattern
- `wiki/tech-patterns/python-ai-agents.md` — Claude/Gemini/OpenAI integration patterns
- `wiki/tech-patterns/react-vite-typescript.md` — Frontend stack patterns
- `wiki/tech-patterns/realtime-socketio.md` — Real-time Socket.IO architecture
- etc. (create whatever patterns you see in the data)

### 3. Architecture pattern articles
Cross-cutting architectural decisions that appear in multiple projects:
- Multi-agent systems, hotfolder daemons, GCP deployment, Box API integrations, etc.

### 4. Client knowledge articles (if a client has 2+ projects)
What Vadym knows about working with specific clients (Ford, Barclays, H&M, L'Oréal, etc.):
- Their tech preferences, constraints, API patterns, quirks

## Article format

```markdown
---
title: "Pattern Name"
aliases: [alternate-name]
tags: [relevant, tech, tags]
sources: [01 Projects/...]
created: {today_iso()}
updated: {today_iso()}
---

# Pattern Name

One-sentence summary.

## Key Takeaways
- bullet points (required)

## When to Use
- which projects use this / when it applies

## Key Details
Concise details, bullet points preferred.

## Projects Using This Pattern
- [[01 Projects/project-name/Note Name|Project Name]] — what specifically they use
- ...

## Gotchas & Lessons
- Known issues, workarounds, things to watch out for

## Related
- [[wiki/tech-patterns/other]] wikilinks to related articles
```

## File paths
- Projects overview: {KNOWLEDGE_DIR}/projects-overview/_index.md
- Tech patterns: {KNOWLEDGE_DIR}/tech-patterns/{{slug}}.md
- Tech patterns index: {KNOWLEDGE_DIR}/tech-patterns/_index.md
- Architecture: {KNOWLEDGE_DIR}/architecture/{{slug}}.md
- Architecture index: {KNOWLEDGE_DIR}/architecture/_index.md
- Client knowledge: {KNOWLEDGE_DIR}/client-knowledge/{{slug}}.md
- Client knowledge index: {KNOWLEDGE_DIR}/client-knowledge/_index.md
- Master index to update: {INDEX_FILE}

## After creating all articles, update wiki/_master-index.md
Add rows for each new topic folder created.

## Conventions
- File names: lowercase-with-hyphens.md
- Wikilinks to project notes: [[01 Projects/folder/Note Name|Display Name]]
- Wikilinks between wiki articles: [[wiki/tech-patterns/slug|Display Name]]
- Keep articles concise — bullet points over paragraphs
- Every article must have ## Key Takeaways

## Project Notes

{notes_context}
"""

    print(f"Bootstrapping wiki from {len(notes)} project notes...")
    print("This will take 5-15 minutes. Check scripts/compile-raw.log for progress.\n")

    try:
        async for message in query(
            prompt=prompt,
            options=ClaudeAgentOptions(
                cwd=str(ROOT),
                system_prompt={"type": "preset", "preset": "claude_code"},
                allowed_tools=["Read", "Write", "Edit", "Glob", "Grep"],
                permission_mode="acceptEdits",
                max_turns=60,
            ),
        ):
            if isinstance(message, ResultMessage):
                cost = message.total_cost_usd or 0.0
                print(f"\nBootstrap complete. Cost: ${cost:.4f}")
    except Exception as e:
        print(f"Error: {e}")
        raise


def main():
    parser = argparse.ArgumentParser(description="Bootstrap wiki from project notes")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be read")
    args = parser.parse_args()

    notes = read_project_notes()

    if not notes:
        print(f"No project notes found in {PROJECTS_DIR}")
        return

    print(f"Found {len(notes)} project notes:")
    for name, content in notes:
        lines = content.count("\n")
        print(f"  - {name} ({lines} lines)")

    if args.dry_run:
        return

    asyncio.run(run_bootstrap(notes))


if __name__ == "__main__":
    main()
