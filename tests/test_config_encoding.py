"""config.toml may come from any editor."""

import pytest

from codexapter.config import load
from codexapter.errors import ConfigError


def test_a_byte_order_mark_is_ignored(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(b"\xef\xbb\xbfschema_version = 1\r\n")
    assert load(path).path == path


def test_another_encoding_is_explained(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes("schema_version = 1\n".encode("utf-16"))
    with pytest.raises(ConfigError, match="UTF-8"):
        load(path)
