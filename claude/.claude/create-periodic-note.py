#!/usr/bin/env python3
"""
Creates weekly or monthly Obsidian notes directly to vault.
Usage: python3 create-periodic-note.py weekly|monthly
"""
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

_DEFAULT_VAULT = str(Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/VadymSamoilenko")
VAULT = Path(os.environ.get("OBSIDIAN_VAULT", _DEFAULT_VAULT))


def note_exists(rel_path: str) -> bool:
    return (VAULT / rel_path).exists()


def write_note(rel_path: str, content: str) -> None:
    full_path = VAULT / rel_path
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_text(content, encoding="utf-8")


def create_weekly():
    now = datetime.now()
    monday = now - timedelta(days=now.weekday())
    # ISO week: e.g. 2026-W15
    week_num = int(monday.strftime("%W"))
    week_id = f"{monday.year}-W{week_num:02d}"
    note_path = f"99 Daily/{week_id}.md"

    prev_monday = monday - timedelta(weeks=1)
    next_monday = monday + timedelta(weeks=1)
    prev_week = f"{prev_monday.year}-W{int(prev_monday.strftime('%W')):02d}"
    next_week = f"{next_monday.year}-W{int(next_monday.strftime('%W')):02d}"

    if note_exists(note_path):
        print(f"[periodic] Weekly note already exists: {note_path}")
        return

    content = f"""---
date: {monday.strftime('%Y-%m-%d')}
week: {week_id}
type: review
tags: [weekly, review]
---

# Week {week_id} Review
{monday.strftime('%Y-%m-%d')} | << [[{prev_week}]] | [[{next_week}]] >>

## This Week

![[Daily.base#Monthly]]

## Pending Commands

![[Pending Commands]]

## What Shipped?
-

## What Was Friction?
-

## Stale Projects

```dataview
LIST
FROM "01 Projects"
WHERE status = "active" AND file.mtime < date(today) - dur(14 days) AND type != "dashboard"
SORT file.mtime ASC
LIMIT 5
```

## Focus for Next Week
- [ ]
"""
    write_note(note_path, content)
    print(f"[periodic] Created weekly note: {note_path}")


def create_monthly():
    now = datetime.now()
    month_id = now.strftime("%Y-%m")
    note_path = f"99 Daily/{month_id}.md"
    month_name = now.strftime("%B %Y")

    first = now.replace(day=1)
    prev_first = first - timedelta(days=1)
    prev_month = prev_first.strftime("%Y-%m")
    next_month = f"{now.year}-{now.month + 1:02d}" if now.month < 12 else f"{now.year + 1}-01"

    if note_exists(note_path):
        print(f"[periodic] Monthly note already exists: {note_path}")
        return

    content = f"""---
date: {now.strftime('%Y-%m-%d')}
month: {month_id}
aliases:
  - {month_name}
type: review
tags: [monthly, review]
---

# {month_name} — Monthly Review
{now.strftime('%Y-%m-%d')} | << [[{prev_month}]] | [[{next_month}]] >>

## This Month

![[Daily.base#Monthly]]

## Pending Commands

![[Pending Commands]]

## What Shipped?
-

## What Got Stuck?
-

## Key Decisions Made
-

## Stats
- Sessions:
- Projects touched:
- New projects started:

## Focus for Next Month
- [ ]
"""
    write_note(note_path, content)
    print(f"[periodic] Created monthly note: {note_path}")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "weekly"
    if mode == "weekly":
        create_weekly()
    elif mode == "monthly":
        create_monthly()
    else:
        print(f"Unknown mode: {mode}", file=sys.stderr)
        sys.exit(1)
