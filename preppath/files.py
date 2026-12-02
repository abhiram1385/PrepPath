"""Small file helpers shared by ingestion and indexing."""

import os
import time
from pathlib import Path

from preppath import config


def replace_file(source: str | Path, target: str | Path) -> None:
    """os.replace, tried a few times.

    On Windows a virus scanner or the search indexer can hold a newly written
    file for a moment. Excel holds a file until it is closed, so that still
    raises PermissionError after the last try.
    """
    for attempt in range(1, config.FILE_REPLACE_ATTEMPTS + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == config.FILE_REPLACE_ATTEMPTS:
                raise
            time.sleep(config.FILE_REPLACE_WAIT * attempt)
