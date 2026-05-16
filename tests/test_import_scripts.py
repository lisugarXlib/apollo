import pytest

from src.scripts.flush_and_import_db import flush_and_import


def test_flush_and_import_refuses_without_destructive_confirm(tmp_path, monkeypatch):
    pack_path = tmp_path / "pack.db"
    pack_path.write_bytes(b"not used")
    monkeypatch.delenv("APOLLO_ALLOW_DESTRUCTIVE_REFRESH", raising=False)

    with pytest.raises(RuntimeError, match="Refusing destructive refresh"):
        flush_and_import(str(pack_path))
