# Disable Fish welcome message
set fish_greeting

# PATH
fish_add_path ~/bin
fish_add_path /usr/local/bin

# Platform-specific: Homebrew (macOS) or Linuxbrew
if test -d /opt/homebrew/bin
    fish_add_path /opt/homebrew/bin
else if test -d /home/linuxbrew/.linuxbrew/bin
    fish_add_path /home/linuxbrew/.linuxbrew/bin
end

# Aliases — replace standard tools
alias ls='lsd'
alias ll='lsd -la'
alias cat='bat'
alias find='fd'
alias grep='rg'
alias c='clear'

# SSH servers
alias ssh-optical='ssh optical'
alias ssh-optical-dev='ssh optical-dev'
alias ssh-optical-prod='ssh optical-prod'
alias ssh-librechat-dev='ssh librechat-dev'
alias ssh-librechat-prod='ssh librechat-prod'
alias ssh-modcomms='ssh modocmms-dev'
alias ssh-baic='ssh baic'
alias ssh-box='ssh box-cli'
alias ssh-aimpress='ssh aimpress'

# Git
alias gs='git status'
alias ga='git add'
alias gc='git commit'
alias gp='git push'
alias gpl='git pull'
alias gd='git diff'
alias gl='git log --oneline'
alias lg='lazygit'

# Docker
alias d='docker'
alias dc='docker compose'
alias dps='docker ps'
alias dlog='docker logs -f'
alias dex='docker exec -it'

# Python
alias py='python3'
alias venv='python3 -m venv .venv && source .venv/bin/activate'

# Initialize zoxide
zoxide init fish | source

# NVM (Node)
set -gx NVM_DIR $HOME/.nvm
