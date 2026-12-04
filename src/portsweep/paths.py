"""Per-user local state paths shared by diagnostics and recording."""

import os
import sys
from pathlib import Path


def state_directory() -> Path:
    home = Path.home()
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
        return (base if base.is_absolute() else home / "AppData/Local") / "PortSweep"
    if sys.platform == "darwin":
        return home / "Library/Application Support/PortSweep"
    base = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state")
    return (base if base.is_absolute() else home / ".local/state") / "portsweep"


def history_path() -> Path:
    return state_directory() / "history.sqlite3"
