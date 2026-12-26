"""The API key file may be written by hand, and may be a link; keys here are made up."""

import os

import pytest

from codexapter import settings_store
from codexapter.errors import ConfigError
from codexapter.key_file import checked_key, delete_keys, read_keys, save_key


@pytest.fixture
def path(tmp_path):
    return tmp_path / "keys" / ".env"


def write(path, content):
    path.parent.mkdir()
    path.write_bytes(content if isinstance(content, bytes) else content.encode())


def test_files_from_windows_editors_and_shells_are_read(path):
    write(path, b"\xef\xbb\xbfA_TOKEN=one\r\nexport B_TOKEN = 'two'\r\nC_TOKEN=\"th\\u0072ee\"\r\n")
    assert read_keys(path) == {"A_TOKEN": "one", "B_TOKEN": "two", "C_TOKEN": "three"}


def test_a_file_in_another_encoding_is_explained(path):
    write(path, "A_TOKEN=one\n".encode("utf-16"))
    with pytest.raises(ConfigError, match="UTF-8"):
        read_keys(path)


def test_an_odd_line_does_not_hide_the_other_keys(path):
    write(path, 'stray text\n=no name\nBROKEN="half\nA_TOKEN=one\n')
    assert read_keys(path)["A_TOKEN"] == "one"


def test_saving_and_removing_a_key_leave_the_other_lines_alone(path):
    write(path, "# mine\nB_TOKEN=old\n\nOTHER=1 # note\nB_TOKEN=older\n")
    save_key(path, "B_TOKEN", "new")
    assert path.read_text(encoding="utf-8") == '# mine\nB_TOKEN="new"\n\nOTHER=1 # note\n'
    delete_keys(path, {"B_TOKEN"})
    assert path.read_text(encoding="utf-8") == "# mine\n\nOTHER=1 # note\n"


def test_the_file_goes_with_its_last_key(path):
    save_key(path, "B_TOKEN", "new")
    delete_keys(path, {"B_TOKEN"})
    assert not path.exists()
    delete_keys(path, {"B_TOKEN"})


def test_a_linked_file_stays_a_link(path, tmp_path):
    write(path, "A_TOKEN=one\n")
    link = tmp_path / "link.env"
    try:
        link.symlink_to(path)
    except OSError:
        pytest.skip("this account may not create links")
    save_key(link, "B_TOKEN", "two")
    assert link.is_symlink()
    assert read_keys(path) == {"A_TOKEN": "one", "B_TOKEN": "two"}


def test_a_file_held_for_a_moment_is_still_saved(path, monkeypatch):
    replace, failures = os.replace, [PermissionError(), PermissionError()]

    def busy(source, target):
        if failures:
            raise failures.pop()
        replace(source, target)

    monkeypatch.setattr(settings_store.os, "replace", busy)
    save_key(path, "A_TOKEN", "one")
    assert read_keys(path) == {"A_TOKEN": "one"}


def test_the_home_folder_of_an_unknown_user_is_only_a_missing_file(monkeypatch):
    def unknown(self):
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(settings_store.Path, "expanduser", unknown)
    assert settings_store.user_path("~nobody/keys").parts == ("~nobody", "keys")


@pytest.mark.parametrize("value", ["", "  ", None, "a\nb", "a\0", "“synthetic”", "clé"])
def test_a_key_that_cannot_be_sent_is_refused(value):
    with pytest.raises(ConfigError) as error:
        checked_key(value)
    assert "synthetic" not in str(error.value)
    assert checked_key(" synthetic ") == "synthetic"
