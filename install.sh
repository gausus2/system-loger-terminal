#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
command -v python3 >/dev/null
python3 -c 'import curses'
command -v journalctl >/dev/null
if (( EUID != 0 )); then
    exec sudo bash "$PWD/install.sh"
fi
install -d /usr/local/lib/system-loger-terminal/system_loger_terminal
install -m 644 system_loger_terminal/*.py /usr/local/lib/system-loger-terminal/system_loger_terminal/
install -m 755 launcher /usr/local/bin/system-loger-terminal
echo "Installed System Loger Terminal 0.1.05"
