import sys

import pytest

# These need a Unix shell. The Windows job accepts no skipped test, so they are not collected there.
collect_ignore = ["test_uninstall_unix.py"] if sys.platform == "win32" else []


@pytest.fixture(autouse=True)
def _isolated_catalog_cache(tmp_path, monkeypatch):
    """Launch code reads the model catalog cache; never let tests touch the real one."""
    monkeypatch.setenv("CODEX_CA_CACHE", str(tmp_path / "isolated-catalog-cache.json"))
