{
  "env": {
    "ANTHROPIC_API_KEY": "${ANTHROPIC_API_KEY}",
    "OBSIDIAN_VAULT": "${OBSIDIAN_VAULT}",
    "PROJECTS_ROOT": "${PROJECTS_ROOT}"
  },
  "permissions": {
    "allow": [
      "WebFetch(domain:github.com)",
      "WebFetch(domain:raw.githubusercontent.com)",
      "WebFetch(domain:api.github.com)",
      "WebFetch(domain:exiftool.org)",
      "Bash(git add:*)",
      "Bash(git push:*)",
      "Bash(ls:*)",
      "Bash(git commit:*)",
      "Bash(grep:*)",
      "Bash(wc:*)",
      "Bash(docker compose build:*)",
      "Bash(open:*)",
      "Bash(python -c:*)",
      "Bash(uv python list:*)",
      "Bash(uv venv:*)",
      "Bash(uv pip install:*)",
      "Bash(.venv/bin/pip install:*)",
      "Bash(.venv/bin/python -m pytest:*)",
      "Bash(.venv/bin/python:*)",
      "Bash(npm install:*)",
      "Bash(docker compose:*)",
      "Bash(curl:*)",
      "Bash(docker exec:*)",
      "Bash(git status:*)",
      "Bash(npx next build:*)",
      "Bash(python3:*)",
      "Bash(npx tsc:*)",
      "Bash(cat:*)",
      "Bash(find:*)",
      "Bash(gh api:*)",
      "Bash(echo:*)",
      "Bash(npx --yes md-to-pdf:*)",
      "Bash(npx -y @mermaid-js/mermaid-cli --version)",
      "Bash(node build-pdfs.mjs:*)"
    ],
    "defaultMode": "default",
    "additionalDirectories": [
      "${OBSIDIAN_VAULT}"
    ]
  },
  "model": "opusplan",
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 ${HOME}/.claude/obsidian-session-start.py 2>/dev/null || true",
            "statusMessage": "Loading Obsidian context..."
          }
        ]
      },
      {
        "hooks": [
          {
            "type": "command",
            "command": "uv run --directory ${HOME}/.claude/memory-compiler python ${HOME}/.claude/memory-compiler/hooks/session-start.py 2>/dev/null || true",
            "timeout": 15,
            "statusMessage": "Loading knowledge context..."
          }
        ]
      }
    ],
    "PreCompact": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "uv run --directory ${HOME}/.claude/memory-compiler python ${HOME}/.claude/memory-compiler/hooks/pre-compact.py 2>/dev/null || true",
            "timeout": 10,
            "statusMessage": "Capturing context for knowledge base..."
          }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "uv run --directory ${HOME}/.claude/memory-compiler python ${HOME}/.claude/memory-compiler/hooks/session-end.py 2>/dev/null || true",
            "timeout": 10,
            "statusMessage": "Saving session to knowledge base..."
          }
        ]
      }
    ],
    "PostCompact": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 ${HOME}/.claude/obsidian-postcompact.py 2>/dev/null || true",
            "statusMessage": "Writing session notes to Obsidian..."
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 ${PROJECTS_ROOT}/time_tracker.py 2>/dev/null || true",
            "statusMessage": "Updating time log..."
          }
        ]
      },
      {
        "hooks": [
          {
            "type": "command",
            "command": "CC_API_KEY=${CC_API_KEY} CC_SERVER=${CC_SERVER} CC_ROOT_PATH=${PROJECTS_ROOT} python3 ${HOME}/.claude/cc-collector.py 2>/dev/null || true",
            "statusMessage": "Syncing to CC Dashboard..."
          }
        ]
      },
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 ${HOME}/.claude/obsidian-session-log.py 2>/dev/null || true",
            "statusMessage": "Logging session to Obsidian..."
          }
        ]
      }
    ]
  },
  "enabledPlugins": {
    "frontend-design@claude-code-plugins": true,
    "obsidian@obsidian-skills": true,
    "warp@claude-code-warp": true
  },
  "extraKnownMarketplaces": {
    "obsidian-skills": {
      "source": {
        "source": "github",
        "repo": "kepano/obsidian-skills"
      }
    }
  },
  "skipDangerousModePermissionPrompt": true
}
