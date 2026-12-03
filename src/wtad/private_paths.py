"""Keep writable coding work separate from archive inputs and the repository."""

import os
from pathlib import Path

from .config import DataPaths, PROJECT_ROOT


def coding_paths(source, project=PROJECT_ROOT):
    root = os.environ.get("WTAD_CODING_ROOT")
    if root:
        path = Path(root).expanduser()
        if not path.is_absolute():
            raise ValueError("WTAD_CODING_ROOT must be an absolute path outside the repository")
        return DataPaths(path.resolve())
    return source
