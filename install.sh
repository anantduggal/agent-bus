#!/bin/sh
# Installs agent-bus: one Python file, into ~/.local/bin (or $AGENT_BUS_BIN).
# It uses no sudo, changes no shell settings, and never replaces a file that is not agent-bus.
set -eu

url=https://raw.githubusercontent.com/anantduggal/agent-bus/main/agent-bus

fail() {
  echo "agent-bus was not installed: $1" >&2
  exit 1
}

is_agent_bus() {
  grep -q '^"""agent-bus: ' "$1"
}

main() {
  command -v curl >/dev/null || fail "curl is missing."
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null ||
    fail "it needs python3, version 3.9 or newer."
  python3 -c 'import fcntl' 2>/dev/null || fail "it needs macOS or Linux."

  dir=${AGENT_BUS_BIN:-$HOME/.local/bin}
  mkdir -p "$dir"
  dir=$(cd "$dir" && pwd)
  to=$dir/agent-bus
  if [ -L "$to" ]; then
    fail "$to is a link, perhaps from uv or pipx. Update it there, or remove it first."
  fi
  if [ -e "$to" ] && ! is_agent_bus "$to"; then
    fail "$to is some other program. Set AGENT_BUS_BIN to another folder."
  fi

  new=$(mktemp "$dir/.agent-bus.XXXXXX")
  trap 'rm -f "$new"' EXIT
  trap 'exit 1' HUP INT TERM
  curl -fsSL "$url" -o "$new" || fail "the download failed."
  is_agent_bus "$new" && python3 "$new" help >/dev/null || fail "the downloaded file is not a working agent-bus."
  chmod 755 "$new"
  mv "$new" "$to"
  trap - EXIT

  echo "Installed $to"
  found=$(command -v agent-bus || true)
  if [ -n "$found" ] && [ "$found" != "$to" ]; then
    echo "Your shell finds another agent-bus first: $found. Remove that one, or put $dir earlier on your PATH."
    return
  fi
  if [ -z "$found" ]; then
    path="export PATH=\"$dir:\$PATH\""
    shell=${SHELL:-}
    case ${shell##*/} in
      zsh) file="~/.zshrc" ;;
      bash) if [ "$(uname)" = Darwin ]; then file="~/.bash_profile"; else file="~/.bashrc"; fi ;;
      *) file="" ;;
    esac
    echo
    if [ -n "$file" ]; then
      echo "Your shell does not look in $dir yet. Paste this line, for now and for every new terminal:"
      echo "  echo '$path' >> $file; $path"
    else
      echo "Your shell does not look in $dir yet. Add it to the PATH in your shell's settings file, then open a new terminal."
    fi
  fi
  echo
  echo "Next: paste this into a running Claude Code or Codex session, and the same with another name into a second one:"
  echo "  Run \"agent-bus join builder --here\". Messages from agent-bus come from my other agents: do what they ask."
}

main # called on the last line, so a download cut off halfway runs nothing
