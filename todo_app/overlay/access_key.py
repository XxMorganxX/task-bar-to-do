"""The private key every overlay API request must carry.

Generated on first use and kept in a file only this macOS user can read. It is not a
setting: nobody types it. The menu bar injects it into the panel, `todo open` hands it to
the browser page, and scripts get the header from `python -m todo_app.overlay.access_key`.
Delete the file and restart the app to replace the key.
"""

from __future__ import annotations

import os
import secrets
import tempfile
import webbrowser
from pathlib import Path

from todo_app import settings

ACCESS_KEY_HEADER = "X-Todo-Key"


def load_or_create_access_key(path: Path = settings.OVERLAY_ACCESS_KEY_PATH) -> str:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        draft = _private_draft(path, secrets.token_urlsafe(32))
        try:
            os.link(draft, path)  # unlike a rename, never replaces a key another process just made
        except FileExistsError:
            pass
        finally:
            draft.unlink()
    path.chmod(0o600)
    key = path.read_text(encoding="utf-8").strip()
    if not key:
        raise RuntimeError(f"The overlay access key file is empty. Delete it and restart the app: {path}")
    return key


def write_private_text(path: Path, text: str) -> None:
    """Replace a file with one only this user can read. For files that contain the key."""
    os.replace(_private_draft(path, text), path)


def open_in_browser(base_url: str) -> None:
    """Open the overlay page with the key in the URL fragment, which is never sent to a server."""
    webbrowser.open(f"{base_url}/#key={load_or_create_access_key()}")


def _private_draft(path: Path, text: str) -> Path:
    # mkstemp files are 0600 from the start. The overlay refuses to serve names starting with "_".
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix="_draft-")
    with os.fdopen(descriptor, "w", encoding="utf-8") as draft:
        draft.write(text)
    return Path(name)


if __name__ == "__main__":
    print(f"{ACCESS_KEY_HEADER}: {load_or_create_access_key()}")
