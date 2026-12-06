# System Loger Terminal

Version **0.1.57** — per-entry boot column.

An independent curses viewer for the systemd journal, inspired by htop and lnav. Designed for Ubuntu, Xubuntu, Debian and DietPi, including headless ARM systems. Python 3 standard library only.

## Install

```bash
git clone https://github.com/gausus2/system-loger-terminal.git
cd system-loger-terminal
bash install.sh
system-loger-terminal
```

Requires Python 3 (including curses), journalctl and a compatible terminal. Installation uses sudo if needed. Journal visibility depends on the current user's permissions (root or appropriate journal-reading group). Journal reading does not elevate privileges. Explicit service editing and restart invoke interactive sudo when not root.

Update with `git pull` and `bash install.sh`.

## 0.1.57

- Journal rows include a green boot identifier before the timestamp (B0, B-1, B-2, etc.), resolved from each entry's `_BOOT_ID` using the selected namespace's `journalctl --list-boots`. Unknown or unavailable mappings are shown as B?, never guessed. Main journal, graph/status journal context and Unit Journal use the same labels. Copy and regex search include the boot prefix; selection marks retain their existing full-row color.

## 0.1.56

- Main journal footer includes Esc / Reset after F10 Quit. Clicking the button with mouse capture enabled invokes the same Escape behavior as the keyboard. Existing Escape reset order and filters are unchanged.

## 0.1.55

- In the main journal, Escape clears marks/copy feedback first, then regex search, then the selected unit filter. Clearing units reloads all units while preserving boot, namespace, time, level and line settings; Follow stops. Escape behavior in other views is unchanged.

## 0.1.54

- Startup defaults: All lines, Boot 0 (current boot), All levels, Time All. Default namespace, all units and Follow OFF are unchanged. All lines loads the entire matching current-boot journal into memory; choose Last N for large journals or slower hosts.

## 0.1.53

- Shift+B / Boot top button / F1 Boot selects All, 0 (current boot), -1, -2 or -3 using native journalctl boot filtering. Boot is retained alongside unit, time, level and line selection, including total count and refresh. Graph, System Status and User Status inherit the boot filter; explicit boot selection takes precedence over the status period's Current boot option. Cursor context respects the boot filter. Follow is disabled for previous boots.
- Only retained boots can be read; unavailable boot queries report journalctl's error and preserve the previous main view. Stable 0.1.50 is unchanged.

## 0.1.52

- Graph uses the selected system units via native journalctl `--unit=` filters. The graph header displays the selected unit or number of units. F2 period and F9 scan retain the unit filter. With no selection the graph remains namespace-wide. Graph cursor targets are calculated from the filtered records; surrounding journal context can still include other units.
- System Status and User Status reports remain namespace-wide as before. Switching between System Status report and Graph with an active unit selection triggers a new scan; without a unit filter the existing scan is reused. User Status graph retains its UID-based scope. Boot markers are based on the records available to the scan.

## 0.1.51

- Shift+U / Unit top button / F1 Unit opens the local system-unit picker, based on GUI stable-0.1.33 discovery: installed, loaded and historical units, with enabled/runtime states, substring search, failed/enabled first and services before other types. Space or mouse toggles multiple units; Enter/F5 applies, F2 clears selection, Esc cancels.
- Main journal and its total count use repeated native `--unit=` arguments before First/Last limiting. Time, namespace, priority, Refresh and Follow retain the unit selection. Status reports remain namespace-wide; cursor jumps may show context outside the active unit filter, as before.
- User Status shortcut moves to Shift+Y to free Shift+U. Stable 0.1.50 is unchanged. No new dependencies.

## 0.1.50

- Graph cursor collection now happens alongside event counting, with the same event timestamp and effective severity. Single-severity intervals automatically select their actual severity even if the previous selection was a different series. Mixed intervals retain exact severity selection. Graph-only changes; F9 rescans missing cursor data.

## 0.1.49

- Small mixed-severity graph bars reserve a visible cell for each severity when space permits. Clicking a single-severity column selects its actual severity, including clicks above a short bar. Mouse jumps fall back to the earliest available error/warning in the clicked interval if the requested severity has no cursor; keyboard series selection remains exact. Failed jumps update the selected interval and series rather than leaving a stale selection.

## 0.1.48

- Shift+G / Graph top button / F1 Graph opens an interactive stacked error/warning timeline above the journal, using the GUI timeline bins. A separate green boot strip shares the time axis. G toggles report/graph in System Status and User Status without rescanning.
- Click a colored bar or select an interval with Left/Right, series with Up/Down, and Enter to jump to the earliest exact matching journal cursor in the interval. Boot markers jump to the earliest available record associated with that boot; estimated boot times are labeled approximate. Narrow terminals aggregate neighboring bins visually. F2 selects period, Tab switches focus, Esc retains journal position.
- Help displays the GitHub README URL and F5 copies it. Terminal-native URL opening depends on the terminal emulator. No new dependencies. Interactive testing pending.

## 0.1.47

- Help uses categorized keyboard references with green headings on dark gray, yellow shortcuts and light-gray descriptions. Two columns at 100 or more terminal columns, otherwise a wrapped single column. Arrow keys, Page Up/Down, Home/End and captured mouse wheel scroll; Esc returns. Includes split status views and Unit Info service actions. Existing journal behavior is unchanged.

## 0.1.46

- Top buttons use bold light-gray text, yellow shortcuts, dark-gray backgrounds and gray bracket edges to simulate a single-row border. Tab is shown on the Namespace button; the open dropdown retains its green active style.
- Status Context and normal filter details use cyan labels, green context/mode values, blue entry counts and a yellow F9 restore hint. Existing keyboard and mouse actions remain unchanged.

## 0.1.45

- Top filter bar shows [S System Status] and [U User Status] next to Namespace. Shift+S and Shift+U open the corresponding split view directly; click the buttons when Mouse ON. Labels shorten on narrow terminals. F1 menu and return-to-journal behavior remain unchanged. Lowercase s and Tab still open Namespace. Regex text entry retains normal uppercase typing.

## 0.1.44

- Top 30 repeated messages in System Status and User Status are sorted by severity (EMERG, ALERT, CRIT, ERROR, WARN), then descending count, then descending last occurrence timestamp. Journal jumps still target the first occurrence. Top 20 sources are unchanged.

## 0.1.43

- Status displays e.g. `LAST Line 200 / 1,000 (12,345)` for selected position, loaded rows and total matching journal records. Total uses the same native priority, time and namespace filters as the main query, without the First/Last limit.
- A bounded-memory background count runs after filter changes or manual refresh, with at most one active count worker. `(...)` means counting and `(?)` means unavailable. Follow retains the last counted total (shown with `~`); All mode uses its loaded count. Status Context omits the total because it is not the ordinary filtered view.
- Counts are snapshots, not live totals; no count query runs on cursor movement. Counting a large journal can still require disk I/O and CPU, with a 120-second timeout.

## 0.1.42

- Main journal status counter displays LAST Line, FIRST Line, ALL Line or CONTEXT Line according to the current view. The counter remains the selected position and loaded entry count; no extra journal scan is performed.

## 0.1.41

- Esc from System Status or User Status after a successful jump returns to the currently selected journal message, using its exact cursor. The selected row is marked. If already in the main journal, the existing list and filters are preserved.
- If outside the loaded main journal, transfer the bounded context already in memory, show Status Context in the header, and retain the previous filter settings for F9 or the next refresh. No additional journal read is needed on exit. Without a successful jump, keep the original position.

## 0.1.40

- System Status and User Status explicitly list EMERG, ALERT, CRIT, ERROR and WARN in the Top 30 heading. All five levels were already collected; urgent entries now rank first (EMERG, ALERT, CRIT), followed by ERROR/WARN ranked by frequency. Single occurrences remain eligible. The list remains capped at 30 distinct messages.

## 0.1.39

- System Status and User Status use the journal's deterministic sender/unit colors and timestamp syntax, including First/Last occurrence rows. Syntax highlighting is independent of whether a row has a jump target.
- EMERG, ALERT and CRIT use distinct red, purple and rose backgrounds on priority labels (also in the journal); priority summary rows use the same colors, including zero counts. Other severity colors remain unchanged. No continuous blinking or timer overhead.

## 0.1.38

- System Status and User Status apply the existing journal syntax lexer and palette to source/message text in the Top 20 and Top 30 lists. Counts, priority labels, selection and cursor jumps remain unchanged. Syntax coordinates are cached for responsive scrolling.

## 0.1.37

- F1 Menu > User Status shares the split report/journal view with System Status. F3 User selects All users or a specific UID, with accounts discovered from passwd, loginctl and the accessible journal, regular users first as in the GUI.
- User scans include accessible journal records (not only system records), optionally filtered by `_UID`. Failed user units are checked only for the current login UID, matching GUI behavior. Period, counts, timelines, source/message summaries and exact cursor jumps reuse the existing implementation.
- User journal context follows the selected UID and namespace. User unit editing/restart is not enabled; system service actions remain in System Status/main journal. Main journal is unchanged on exit.

## 0.1.36

- System Status enables mouse capture while the split view is open and restores the original mouse mask on exit. Click either pane (including its title) to focus it; clicking a jumpable report row still jumps to its exact journal entry. Mouse wheel focuses and scrolls the pane under the pointer.
- Active pane title is green with black text; inactive title remains blue. Tab still switches focus. Press m to toggle mouse capture for native text selection, or use Shift+drag where supported by the terminal.
- Main journal mouse defaults and cursor lookup behavior are unchanged.

## 0.1.35

- Fix System Status jumps to entries outside the loaded journal: reverse cursor queries use `--reverse --lines=N`, forward queries use `--lines=+N`. This avoids the journalctl error for combining reverse output with a +N line limit. Exact cursor verification and bounded context remain unchanged.

## 0.1.34

- System Status shares the terminal with a lower journal pane. Tab switches focus, Enter on a report priority/source/repeated message jumps to its first exact journal entry, and Enter in the journal pane opens Unit Info.
- Uses journal cursors recorded during the scan; reuses already-loaded entries when possible, otherwise reads bounded context around the cursor (up to 100 entries in each direction plus the target). Context reads run on a worker. The target is highlighted. Missing/rotated entries report an error rather than selecting a guessed match.
- Mouse clicks jump when application mouse capture is enabled. Native text selection remains default. F5 copies the report or current journal line according to focus. Esc returns to the unchanged main journal. No new dependencies.
- Timeline graph rows and failed-unit rows are not jump targets yet. Interactive terminal testing pending.

## 0.1.33

- F6 Restart Unit in Unit Info runs `systemctl restart -- UNIT` for service units only, using interactive sudo when required. The warning requires explicit y confirmation; n, Enter or Escape cancels.
- Edit and Full Edit retain their confirmation but remove the redundant no-restart text. No separate daemon-reload command is added: systemctl edit handles manager reload itself after saving. Unit Info refreshes after each action and reports its exit code.

## 0.1.32

- Unit Info, Unit Journal and System Status use compact MC-style footers with yellow shortcuts, light-gray labels and dark-gray backgrounds, matching the main journal palette. Existing shortcuts and editing behavior are unchanged.

## 0.1.31

- F4 Full Edit uses `systemctl edit --full -- UNIT` instead of `--force`. This edits the complete unit file (a local replacement for vendor units), not a drop-in. Existing drop-ins remain in effect.
- F3 Edit retains the normal drop-in editor. Interactive sudo, confirmation and no automatic restart are unchanged. Help and footer use the accurate Full Edit label.

## 0.1.30

- Enter opens Unit Info as before. For service units, F3 Edit invokes `systemctl edit -- UNIT` and F4 Force Edit invokes `systemctl edit --force -- UNIT`, matching the GUI override actions. Neither is a full-file edit (`--full`).
- Both require explicit y confirmation. Curses temporarily releases the terminal; sudo prompts and the system editor run interactively. Root users invoke systemctl directly. Passwords are not handled or stored by System Loger Terminal.
- No automatic restart; systemctl may reload manager configuration after saving. Unit Info refreshes after the editor returns and reports its exit code.

## 0.1.29

- Use e/E for next/previous error (including higher severity), w/W for warning and n/N for notice. Lowercase moves forward; uppercase moves backward.
- Regex match navigation moves to f/F to avoid a shortcut conflict. Help, search hints and the keyboard reference are updated.
- The journal status row displays a compact navigation hint after the priority counters, with a shorter variant on narrow terminals.

## 0.1.28

- Function bar displays yellow F1–F10 shortcuts followed by a space and the function name, retaining the MC-inspired colors, slot widths and mouse hit regions.

## 0.1.27

- Main function bar uses Midnight Commander-inspired yellow numbers 1–10, light-gray labels and dark-gray slots distributed across the terminal width. F1–F10 keyboard bindings are unchanged. Filter is the shortened label for F4 Filter Level.
- Mouse hit regions cover the complete visible slot, including padding. Clicks require application mouse capture (`m`); native terminal text selection remains the default (Mouse OFF). No new dependencies.

## 0.1.26

- Namespace selection uses explicit black text on green without bold attributes that may brighten black on some terminals. The dropdown is drawn in an independent curses window with padded selection rows and a separate background.
- Existing namespace navigation, mouse settings and journal behavior are unchanged.

## 0.1.25

- Namespace uses a bracketed button with bold light-green text on black, and black text on green while its dropdown is open. The dropdown has a green border, black background and green selection; the current namespace retains its asterisk.
- Existing Tab/s, Enter, Escape and optional mouse navigation are unchanged. Other colors and journal behavior are unchanged.

## 0.1.24

- Complete UUIDs (including WARP request IDs) use the existing blue number color rather than isolated numeric fragments. Generic numeric matching avoids partial matches inside hyphenated identifiers. Existing timestamp, IP, quoted text and other higher-priority styles remain unchanged.

## 0.1.23

- F8 Follow polls every five seconds, shows last successful check time (or ERROR), supports Last N and All, and retains namespace and other filters. First N and fixed end times remain unsupported.
- Wait until next poll instead of redrawing every 500 ms. Unchanged results retain caches and skip rebuilding search/counts; changed results preserve syntax caches. Mouse release events no longer stop Follow.
- All mode rereads the entire selected journal on each poll and can be expensive; Last 1000 is recommended for weak ARM hosts. Incremental cursor-based follow is not implemented yet.

## 0.1.22

- Arrow navigation within the visible viewport repaints only the old and new cursor rows, instead of repainting every journal entry. Status and header controls remain updated. Scrolling, resizing, menus, search animations and reloads use the normal full redraw.
- Cache syntax span column coordinates for up to 512 recently displayed lines, and use fast string slicing and length for ASCII text. Unicode width handling is preserved.
- Journal entries remain in memory; arrow navigation does not invoke journalctl. Last N still uses the native journalctl line limit. Follow still polls and reloads every three seconds.
- No new dependencies or changes to journal filters or severity colors. Performance improvement not benchmarked on ARM hardware.

## 0.1.21

- Fix palette name collision between function-key buttons and journal key=value field names. Field names now use normal text without colored background; function-key buttons retain their original styling. Other syntax colors and search highlights are unchanged.

## 0.1.20

- Namespace is a prominent button at the start of the fixed top filter row. Tab or s opens a compact dropdown over the journal; Up/Down and Enter select, Escape or Tab cancels. The F1 Menu entry remains available.
- Clicking the top button and dropdown items works when application mouse capture is enabled (m); default native terminal selection remains unchanged.
- Journal read notices move below the function bar when no search/copy status is displayed, so they no longer overwrite the namespace control.
- No new F-key bindings, dependencies or GUI changes.

## 0.1.19

- F1 Menu > Namespace, or s, dynamically discovers local namespaces using the same journal directory and journald service discovery as GUI stable-0.1.33. Default and * (all) are always available.
- Selected namespace is displayed in the main header and applies to journal reads, Follow, Refresh, System Status scans and Unit Journal. Unit status and failed unit checks remain system-wide systemctl queries.
- Other filters are retained. A successful namespace change clears line marks and pauses Follow. No F11/F12 bindings or new dependencies.

## 0.1.18

- Enter on a journal line opens Unit Info using the unit recorded in journal metadata, matching GUI stable-0.1.33. PID 1 manager messages use the referenced UNIT where available.
- Unit Info shows read-only `systemctl --no-pager --full status -- UNIT`. F2 switches between status and all retained unit journal entries; F5 copies all, F9 reloads, Esc returns to the unchanged main journal (Follow pauses).
- Scroll vertically and horizontally; existing syntax colors are reused. Entries without an associated supported systemd unit show a message instead of guessing from log text.
- No service editing, restart or other write actions. Unit journal loading has a 120-second timeout and may consume memory for large journals.

## 0.1.17

- F1 Menu contains System Status, Help and Back.
- System Status reuses the GUI stable-0.1.33 journal scan and timeline calculations without Tkinter. Defaults to the last 24 hours and scans the accessible local system journal independently of main journal filters.
- All eight priority counts, current failed system units, top 20 sources, top 30 repeated error/warning messages with first/last occurrence, text-based error/warning timelines and a separate estimated boot timeline.
- F2 Period, F9 Scan, F5 Copy all, arrow/Page/Home/End navigation, horizontal scrolling, Esc Back.
- Periods: last 10 minutes, hour, 24 hours, 7 days, current boot, all retained, custom. Read-only scan on a worker thread; scan timeout 120 seconds.
- Main journal state remains unchanged when returning, except Follow pauses. Interactive timeline selection, jump to first occurrence, User Status and AI Diagnostics are not implemented yet.

## 0.1.16

- Mouse capture defaults to OFF so the terminal emulator handles free text selection, individual words and multiple visible lines without Shift.
- Space, Shift+Up/Down and F5 Copy remain available for complete journal records, including off-screen text.
- Press m to enable application mouse capture for clickable function buttons, row marks and scrolling; press m again to restore native selection. These two mouse modes are mutually exclusive by design.

## 0.1.15

- Left-click journal rows to toggle marks; multiple non-contiguous rows can be marked. Mouse wheel scrolls as before. F5 copies full marked lines.
- Click the function-key bar to invoke the corresponding keyboard action. Mouse hit regions follow the rendered labels and footer position.
- Shift+drag normally bypasses mouse capture for terminal-native text selection (terminal dependent). Press m to toggle capture off/on for ordinary terminal selection; clickable buttons are disabled while capture is off.
- Interactive terminal testing pending.

## 0.1.14

- Space toggles individual journal line marks. Shift+Up/Down extends or shrinks a contiguous range while retaining other marked lines; supported terminal key mappings required.
- Marked lines have a distinct cyan background. Escape clears marks first, then search on another press.
- F5 or c copies complete formatted journal lines (including off-screen text) in journal order. If nothing is marked, copies the current line. Standard paste works in the destination.
- Clipboard uses existing wl-copy/xclip/xsel where available locally, otherwise OSC 52 if supported by the terminal. OSC 52 is unconfirmed and limited to 100,000 encoded bytes; large selections are not silently truncated. No mandatory new dependencies.
- Marks pause Follow and are cleared after a successful journal reload to avoid copying the wrong records.

## 0.1.13

- After the three-second grayscale pulse, matched text remains white and bold without a gray background. The selected row retains its normal selection highlight.

## 0.1.12

- Regex matches pulse through black, dark gray, gray, white, gray and dark gray, then remain marked in medium gray after three seconds. Text contrast changes with the background.
- Full grayscale on 256-color terminals; basic terminals approximate with black and white. Other syntax colors and search navigation remain unchanged.

## 0.1.11

- F7 / Ctrl+F opens an inline editable regex field below the function-key bar; journal and active filters remain visible.
- Enter applies the search, Escape cancels editing, Ctrl+U clears the draft. Existing search remains active on cancel. After applying, n/N and Esc work as before.
- Search status and match count stay on the bottom row while a search is active. The row disappears when cleared. No new dependencies.

## 0.1.10

- F7 / Ctrl+F: Python regex search across currently loaded journal lines (including sender). Smart case: lowercase queries ignore case; uppercase makes the regex case-sensitive.
- Jump to first matching line, highlight every matching substring, pulse backgrounds for three seconds then retain a steady mark. n/N navigate next/previous matching line with wraparound. Esc clears.
- F8 Follow refreshes the bounded Last N view every three seconds, preserving filters. Disabled for First, All or fixed Between end time; navigation pauses Follow. This is polling, not journalctl --follow.
- F9 Refresh replaces F5; r remains a shortcut. No dependencies added.

## 0.1.09

- F6 Time: same presets as GUI stable-0.1.33 (All; 5/15/30 minutes; 1/3/6/12/24 hours; 2/7/30 days).
- Custom accepts relative times (5min, 2h, 3d) or journalctl-compatible timestamps. Between accepts From and To local timestamps, defaulting to the last hour, and validates their order.
- Time filters combine with F2/F3/F4 and are retained by F5. Relative times are reevaluated on refresh.
- Escape cancels; Ctrl+U clears an input. Invalid custom journalctl arguments preserve the previous selection and show the error.

## 0.1.08

- F4 Filter Level selects exactly one native journal priority (e.g. ERROR uses `--priority=err..err`). All clears the level filter.
- F3 retains its existing threshold semantics and exact INFO/DEBUG exceptions. F3 and F4 replace each other; Escape cancels without changing the active filter.
- Filtering occurs before F2 line limits; F5 preserves the active filter. WARP effective priority display and counters remain unchanged, so embedded WARP severity may differ from the native priority selected.

## 0.1.07

- EMERG: white on dark red; ALERT: white on purple; CRIT: bright pink/purple text.
- Urgent level badges in journal rows, colored F3 menu, and matching status counters. Zero urgent counters use foreground only; nonzero EMERG/ALERT counters use background emphasis.
- Existing syntax colors, filters and counting semantics unchanged. Basic ANSI fallback supported.

## 0.1.06

- Separate colored EMERG, ALERT, CRIT, ERROR, WARN and NOTICE counters for loaded entries.
- Each counter uses its exact effective priority, including WARP interpretation. ERROR no longer includes EMERG, ALERT or CRIT.
- Status counters split over two rows on narrower terminals. Filters and navigation are unchanged.

## 0.1.05

- F3 INFO selects only native journal priority 6 (`--priority=info..info`).
- F3 DEBUG selects only native journal priority 7 (`--priority=debug..debug`).
- All and other cumulative priority selections remain unchanged. WARP embedded priority display remains unchanged.

## 0.1.04

- F3 Level: All, EMERG, ALERT, CRIT, ERROR, WARN, NOTICE, INFO, DEBUG.
- Same cumulative journalctl priority semantics as GUI stable-0.1.33: WARN includes priorities 0–4, ERROR includes 0–3.
- Priority filtering happens before the F2 line limit. F5 preserves both selections.
- Default level is All. WARP embedded levels still affect display and counts; native journalctl priority filtering can exclude WARP messages recorded as INFO, as in the GUI.

## 0.1.03

- F2 Lines: First 10/100/1000, Last 10/100/1000, All.
- Select with arrows and Enter or left click; Esc cancels.
- Default remains Last 1000. First opens at the oldest selected record; Last and All open at the newest.
- F5 reloads the active selection. Counts refer to the loaded entries.
- All reads the complete accessible system journal into memory, without a line limit, with a five-minute read timeout. On small ARM systems, prefer a bounded selection if the journal is large.

## 0.1.02

- Reuse the GUI's LogHighlight and LnavColors syntax rules: severity words, paths, IP addresses, numbers, PIDs, timestamps and sender colors.
- Approximate the original dark GUI palette with xterm 256 colors; fall back to ANSI colors.
- Full-width header, selected row and htop-style footer.
- Red error and yellow warning counters; counts still reflect effective journal priority, not keyword matches.
- Mouse wheel scrolls three entries; left click selects an entry when supported by the terminal.
- Syntax cache limited to 256 recently rendered lines. Shift-mouse selection may be available in the terminal emulator for copying.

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
| n / N | Next / previous notice |
| F1 | Menu |
| F2 | Lines |
| F3 | Level |
| F4 | Filter Level |
| F5 / c | Copy marked lines |
| Space | Toggle line mark |
| Shift+Up/Down | Extend selection |
| F9 / r | Refresh |
| F7 / Ctrl+F | Regex search |
| F8 | Follow |
| f / F | Next / previous match |
| Esc | Clear search |
| F6 | Time |
| F10 / q | Quit |

Refresh reloads the selected range and moves to its first entry for First, or its last entry for Last/All. Counts refer only to loaded entries. Journal warnings are displayed in the status line.

## Attribution and license

GPL-3.0. Reuses WarpJournal.py, JournalUnitTypes.py, Remote.py, LogHighlight.py and LnavColors.py from [System Loger stable-0.1.33](https://github.com/gausus2/system-loger/tree/stable-0.1.33), including its upstream attribution to gausus2/system-monitoring-center. The GUI repository is independent and unchanged.

Initial development build: interactive terminal testing on Ubuntu and DietPi pending.
