"""Where files are stored on each operating system."""

import os
import sys
from pathlib import Path


def user_data() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Motordoktor"
    # The specification says that a relative path must be ignored.
    configured = Path(os.environ.get("XDG_DATA_HOME", ""))
    base = configured if configured.is_absolute() else Path.home() / ".local" / "share"
    return base / "motordoktor"
