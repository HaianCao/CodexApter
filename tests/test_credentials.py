"""The .env file may be written by hand; keys here are made up."""

import pytest

from codexapter.config import Config
from codexapter.credentials import _read_dotenv, remove_token, store_token
from codexapter.errors import CredentialError


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    monkeypatch.setenv("B_TOKEN", "")


def test_files_from_windows_editors_and_shells_are_read(tmp_path):
    path = tmp_path / ".env"
    path.write_bytes(b"\xef\xbb\xbfA_TOKEN=one\r\nexport B_TOKEN = 'two'\r\nC_TOKEN=\"th\\u0072ee\"\r\n")
    assert _read_dotenv(path) == {"A_TOKEN": "one", "B_TOKEN": "two", "C_TOKEN": "three"}


def test_a_file_in_another_encoding_is_explained(tmp_path):
    path = tmp_path / ".env"
    path.write_bytes("A_TOKEN=one\n".encode("utf-16"))
    with pytest.raises(CredentialError, match="UTF-8"):
        _read_dotenv(path)


def test_saving_and_removing_a_key_leave_the_other_lines_alone(tmp_path):
    path = tmp_path / ".env"
    config = Config(env_file=path)
    path.write_text("# mine\nB_TOKEN=old\n\nOTHER=1 # note\nB_TOKEN=older\n", encoding="utf-8")
    store_token("B_TOKEN", "new", config=config)
    assert path.read_text(encoding="utf-8") == '# mine\nB_TOKEN="new"\n\nOTHER=1 # note\n'
    remove_token("B_TOKEN", config=config)
    assert path.read_text(encoding="utf-8") == "# mine\n\nOTHER=1 # note\n"


def test_the_file_goes_with_its_last_key(tmp_path):
    path = tmp_path / ".env"
    store_token("B_TOKEN", "new", path)
    remove_token("B_TOKEN", path)
    assert not path.exists()
