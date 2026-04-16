#!/usr/bin/env bash
# uninstall.sh — Remove dotfiles symlinks (does NOT delete config files from repo)
#
# Usage:
#   ./uninstall.sh              # Unstow all packages
#   ./uninstall.sh kitty fish   # Unstow specific packages

set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$REPO_DIR/lib/helpers.sh"
source "$REPO_DIR/lib/stow.sh"

MODULES=("$@")
ALL_MODULES=(kitty fish nvim btop fastfetch starship git claude)
[[ ${#MODULES[@]} -eq 0 ]] && MODULES=("${ALL_MODULES[@]}")

ensure_stow

step "Removing symlinks for: ${MODULES[*]}"
for mod in "${MODULES[@]}"; do
  unstow_package "$REPO_DIR" "$mod"
done

success "Symlinks removed. Config files remain in the repo at $REPO_DIR"
