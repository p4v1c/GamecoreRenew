"""The LaunchBox index in a data folder with any name Windows accepts."""
import sqlite3
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

import pytest

from backend.services.gamemedia import common, lb_index


@pytest.mark.parametrize("folder", ["Games", "Jeux #1", "100%25 é", "Zoé & Co"])
def test_the_index_is_found_whatever_the_folder_is_called(folder, tmp_path, monkeypatch):
    """`#` ends an SQLite address and `%25` is decoded in it: the index was there and never used."""
    path = tmp_path / folder / "launchbox.sqlite"
    path.parent.mkdir()
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE meta (key TEXT, value TEXT)")
    db.execute("INSERT INTO meta VALUES ('schema', ?)", (str(lb_index.SCHEMA_VERSION),))
    db.commit()
    db.close()
    monkeypatch.setattr(common, "DB_PATH", path)
    assert lb_index.lb_index_ready()
