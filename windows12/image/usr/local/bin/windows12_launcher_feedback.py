"""Report a launcher failure to the terminal and, if requested, the desktop."""
import os
import sys


def fail(message, desktop_entry, guidance):
    print(message, file=sys.stderr)
    dialog = "/usr/bin/kdialog"
    if not (
        desktop_entry
        and os.geteuid() != 0
        and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
        and os.access(dialog, os.X_OK)
    ):
        return 1

    import subprocess

    try:
        subprocess.Popen(
            [dialog, "--title", "Windows12", "--error", guidance],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        # The dialog is optional. The failure status and diagnostic remain.
        pass
    return 1
