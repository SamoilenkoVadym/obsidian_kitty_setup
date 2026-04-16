"""Path constants and configuration for the personal knowledge base."""

import os
from pathlib import Path
from datetime import datetime, timezone

# ── Paths ──────────────────────────────────────────────────────────────
ROOT_DIR = Path(__file__).resolve().parent.parent

# Working files (frequent writes, temp data) — stay local, never in iCloud
DAILY_DIR = ROOT_DIR / "daily"
REPORTS_DIR = ROOT_DIR / "reports"
SCRIPTS_DIR = ROOT_DIR / "scripts"
HOOKS_DIR = ROOT_DIR / "hooks"
AGENTS_FILE = ROOT_DIR / "AGENTS.md"
STATE_FILE = SCRIPTS_DIR / "state.json"

# Knowledge output (infrequent, user-visible) — lives inside Obsidian vault
# so it appears in Obsidian's graph view and is synced via iCloud
_DEFAULT_VAULT = str(Path.home() / "Library/Mobile Documents/iCloud~md~obsidian/Documents/VadymSamoilenko")
VAULT_DIR = Path(os.environ.get("OBSIDIAN_VAULT", _DEFAULT_VAULT))
KNOWLEDGE_DIR = VAULT_DIR / "wiki"
CONCEPTS_DIR = KNOWLEDGE_DIR / "concepts"
CONNECTIONS_DIR = KNOWLEDGE_DIR / "connections"
QA_DIR = KNOWLEDGE_DIR / "qa"
INDEX_FILE = KNOWLEDGE_DIR / "_master-index.md"
LOG_FILE = KNOWLEDGE_DIR / "log.md"

# ── Timezone ───────────────────────────────────────────────────────────
TIMEZONE = "Europe/London"


def now_iso() -> str:
    """Current time in ISO 8601 format."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def today_iso() -> str:
    """Current date in ISO 8601 format."""
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
