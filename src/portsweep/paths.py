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


def ordinary_windows_path(path: Path) -> bool:
    """Reject Windows network, device, reserved, stream and drive-relative paths."""
    if path.drive.startswith("\\\\") or (path.drive and not path.is_absolute()):
        return False
    parts = path.parts[1:] if path.anchor else path.parts
    reserved = getattr(os.path, "isreserved", None)
    if reserved is None:
        return all(
            ":" not in part and not type(path)(part).is_reserved() for part in parts
        )
    return all(not reserved(part) for part in parts)
