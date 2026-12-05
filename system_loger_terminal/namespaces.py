"""Local namespace discovery from GUI stable-0.1.33 (GPL-3.0)."""
import glob
import re
import subprocess

def discover_namespaces():
    """Find named journals from journal directories and journald instances."""
    found = set()
    for root in ("/var/log/journal", "/run/log/journal"):
        for path in glob.glob(root + "/*.*"):
            name = path.rsplit("/", 1)[-1]
            if re.fullmatch(r"[0-9a-fA-F]{32}\.[A-Za-z0-9_.-]+", name):
                found.add(name.split(".", 1)[1])
    try:
        result = subprocess.run(
            ["systemctl", "list-units", "--all", "--type=service",
             "--plain", "--no-legend", "systemd-journald@*.service"],
            capture_output=True, text=True, timeout=2, check=False,
        )
        for line in result.stdout.splitlines():
            unit = line.split(None, 1)[0] if line.strip() else ""
            match = re.fullmatch(r"systemd-journald@([A-Za-z0-9_.-]+)\.service", unit)
            if match:
                found.add(match.group(1))
    except (OSError, subprocess.TimeoutExpired):
        pass
    return sorted(found, key=str.casefold)


