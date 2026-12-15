"""Per-user local state paths shared by diagnostics and recording."""

import os
import sys
from pathlib import Path


def state_directory() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/PortSweep"
    if sys.platform == "win32":
        variable, fallback, name = "LOCALAPPDATA", "AppData/Local", "PortSweep"
    else:
        variable, fallback, name = "XDG_STATE_HOME", ".local/state", "portsweep"

    if (configured := os.environ.get(variable)) and (
        base := Path(configured)
    ).is_absolute():
        return base / name
    return Path.home() / fallback / name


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
