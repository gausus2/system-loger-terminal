"""User discovery from GUI stable-0.1.33 (GPL-3.0)."""
import subprocess
from . import Remote

def discover_users(connection, namespace="Default"):
    """Account names plus numeric UIDs present in accessible journal records."""
    users = {}
    commands = [["getent", "passwd"], ["loginctl", "list-users", "--no-legend", "--no-pager"]]
    journal = ["journalctl", "--no-pager", "--quiet", "--field=_UID"]
    if namespace != "Default":
        journal.append("--namespace=" + namespace)
    commands.append(journal)
    for index, cmd in enumerate(commands):
        try:
            result = Remote.run(connection, cmd, timeout=12 if connection else 5)
            if result.returncode:
                continue
            for line in result.stdout.splitlines():
                if index == 0:
                    parts = line.split(":")
                    if len(parts) >= 3 and parts[2].isdigit():
                        users[int(parts[2])] = parts[0]
                elif index == 1:
                    parts = line.split()
                    if len(parts) >= 2 and parts[0].isdigit():
                        users.setdefault(int(parts[0]), parts[1])
                elif line.strip().isdigit():
                    users.setdefault(int(line.strip()), "UID")
        except (OSError, subprocess.TimeoutExpired):
            continue
    # Regular user IDs first, then system accounts; alphabetical in each group.
    return dict(sorted(users.items(), key=lambda item: (item[0] < 1000, item[1].casefold(), item[0])))


