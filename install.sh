set -eu
project=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
base="$HOME/.local/share/a1d-tuient"
if ! command -v python3 >/dev/null || ! python3 -c 'import venv' 2>/dev/null; then
    if command -v pkg >/dev/null; then
        pkg install -y python python-pip
    else
        printf '%s\n' 'Install Python 3.10+, pip and venv (Debian: python3-venv).' >&2
        exit 1
    fi
fi
(cd "$project" && python3 -B -m a1d_tuient.update "$base")
path_line='export PATH="$HOME/.local/share/a1d-tuient/bin:$PATH"'
add_path() {
    if ! grep -Fqx -- "$path_line" "$1" 2>/dev/null; then
        printf '\n%s\n' "$path_line" >> "$1"
    fi
}
add_path "$HOME/.profile"
add_path "$HOME/.bashrc"
for startup in "$HOME/.bash_profile" "$HOME/.bash_login"; do
    if [ -f "$startup" ]; then
        add_path "$startup"
    fi
done
shell=${SHELL:-}
if [ "${1:-${shell##*/}}" = zsh ] || [ -f "${ZDOTDIR:-$HOME}/.zshrc" ]; then
    add_path "${ZDOTDIR:-$HOME}/.zshrc"
fi
printf '%s\n' 'Open a new terminal session and run a1d config.'
