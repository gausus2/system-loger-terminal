"""Copy complete selected journal lines, not the clipped terminal display."""
import base64
import os
import shutil
import subprocess

def copy_lines(lines):
    text = "\n".join(lines) + "\n"
    data = text.encode("utf-8", errors="replace")
    # Prefer an available desktop clipboard helper; no mandatory dependencies.
    commands = []
    if not os.environ.get("SSH_CONNECTION"):
        if os.environ.get("WAYLAND_DISPLAY"):
            commands.append(["wl-copy"])
        if os.environ.get("DISPLAY"):
            commands.extend([["xclip", "-selection", "clipboard", "-in"],
                             ["xsel", "--clipboard", "--input"]])
    for cmd in commands:
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=data, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5, check=True)
                return "Copied to clipboard"
            except (OSError, subprocess.SubprocessError):
                pass
    # OSC 52 is an explicit clipboard request to the user's terminal.
    # Do not silently truncate a large selection.
    encoded = base64.b64encode(data)
    if len(encoded) > 100000:
        return "Clipboard too large for OSC 52; select fewer lines or use a desktop clipboard helper"
    try:
        with open("/dev/tty", "wb", buffering=0) as terminal:
            terminal.write(b"\x1b]52;c;" + encoded + b"\x07")
        return "Clipboard sent (OSC 52; terminal support required)"
    except OSError:
        return "Clipboard unavailable; terminal or desktop clipboard support required"
