# System Loger Terminal

Version **0.1.01** — initial development version.

An independent read-only curses viewer for the systemd journal, inspired by htop and lnav. Designed for Ubuntu, Xubuntu, Debian and DietPi, including headless ARM systems. Python 3 standard library only.

## Install

```bash
git clone https://github.com/gausus2/system-loger-terminal.git
cd system-loger-terminal
bash install.sh
system-loger-terminal
```

Requires Python 3 (including curses), journalctl and a compatible terminal. Installation uses sudo if needed. Journal visibility depends on the current user's permissions (root or appropriate journal-reading group). The program never elevates privileges itself.

Update with `git pull` and `bash install.sh`.

## 0.1.01

Local system journal, latest 1000 entries, severity colors (including WARP embedded priorities), fixed header, selection, vertical/horizontal navigation, resize, manual refresh, counts of loaded entries. Opens at the latest entry. No SSH UI, automatic refresh or additional filters yet.

| Key | Action |
|---|---|
| Up / Down | Select |
| Left / Right | Scroll horizontally |
| Page Up / Down | Page |
| Home / End | First / last |
| e / E | Next / previous error or higher severity |
| w / W | Next / previous warning |
| i / I | Next / previous notice |
| F1 | Help |
| F5 / r | Refresh |
| F10 / q | Quit |

Refresh reads the latest 1000 entries again and moves to the end. Counts refer only to loaded entries. Journal warnings are displayed in the status line.

## Attribution and license

GPL-3.0. Reuses WarpJournal.py, JournalUnitTypes.py and Remote.py from [System Loger stable-0.1.33](https://github.com/gausus2/system-loger/tree/stable-0.1.33), including its upstream attribution to gausus2/system-monitoring-center. The GUI repository is independent and unchanged.

Initial development build: interactive terminal testing on Ubuntu and DietPi pending.
