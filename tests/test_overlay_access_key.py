"""The overlay's private key: generated once, private to the user, never replaced by accident."""

import stat
from concurrent.futures import ThreadPoolExecutor

import pytest

from todo_app.overlay import access_key


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_key_is_generated_once_and_readable_only_by_the_user(tmp_path):
    path = tmp_path / "state" / "key"
    key = access_key.load_or_create_access_key(path)
    assert len(key) >= 40 and mode(path) == 0o600
    assert access_key.load_or_create_access_key(path) == key
    assert [item.name for item in path.parent.iterdir()] == ["key"]


def test_loose_permissions_are_tightened(tmp_path):
    path = tmp_path / "key"
    path.write_text("existing\n")
    path.chmod(0o644)
    assert access_key.load_or_create_access_key(path) == "existing"
    assert mode(path) == 0o600


def test_empty_key_file_is_an_error_not_an_empty_key(tmp_path):
    path = tmp_path / "key"
    path.write_text("\n")
    with pytest.raises(RuntimeError, match="empty"):
        access_key.load_or_create_access_key(path)


def test_processes_starting_together_agree_on_one_key(tmp_path):
    with ThreadPoolExecutor(8) as pool:
        keys = set(pool.map(lambda _: access_key.load_or_create_access_key(tmp_path / "key"), range(16)))
    assert len(keys) == 1


def test_private_text_replaces_a_world_readable_file(tmp_path):
    path = tmp_path / "page.html"
    path.write_text("old")
    path.chmod(0o644)
    access_key.write_private_text(path, "new")
    assert path.read_text() == "new" and mode(path) == 0o600
