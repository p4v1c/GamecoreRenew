"""DuckStation starts without its update check.

The AppImage checks at every start: the "Automatic Updater" window covered the
game and held ~9 s of black before it (measured on the TV). The seed fixes new
installs; `prepare_launch` fixes the boxes installed before it.
"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("test_duckstation_gen",
                                              ROOT / "catalog/duckstation/generator.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

from backend.services.configgen.helpers.ini import section

SEED = ROOT / "catalog/duckstation/seed/settings.ini"


def _check_at_startup(text: str) -> str | None:
    body = section(text, "AutoUpdater") or ""
    line = next((l for l in body.splitlines() if l.startswith("CheckAtStartup = ")), None)
    return line.split(" = ", 1)[1] if line else None


def test_the_seed_ships_the_update_check_off():
    assert _check_at_startup(SEED.read_text()) == "false"


def test_an_installed_box_has_the_check_turned_off_and_the_rest_kept(tmp_path):
    ini = tmp_path / "settings.ini"
    ini.write_text("[UI]\nMainWindowWidth = 1920\n\n[AutoUpdater]\n"
                   "LastVersion = abc\n\n[Folders]\nCache = cache\n")
    assert gen.disable_update_check(ini) is True
    text = ini.read_text()
    assert _check_at_startup(text) == "false"
    assert "LastVersion = abc" in text and "Cache = cache" in text
    assert gen.disable_update_check(ini) is False        # second launch: no write


def test_a_check_the_owner_turned_on_is_turned_off(tmp_path):
    ini = tmp_path / "settings.ini"
    ini.write_text("[AutoUpdater]\nCheckAtStartup = true\n")
    gen.disable_update_check(ini)
    assert _check_at_startup(ini.read_text()) == "false"


def test_a_config_without_the_section_gets_it(tmp_path):
    ini = tmp_path / "settings.ini"
    ini.write_text("[UI]\nMainWindowWidth = 1920\n")
    gen.disable_update_check(ini)
    assert _check_at_startup(ini.read_text()) == "false"


def test_no_config_yet_is_left_alone(tmp_path):
    assert gen.disable_update_check(tmp_path / "settings.ini") is False
    assert not (tmp_path / "settings.ini").exists()


def test_prepare_launch_writes_the_box_config(tmp_path, monkeypatch):
    from backend.services import catalog, configgen
    (tmp_path / "settings.ini").write_text("[AutoUpdater]\nLastVersion = abc\n")
    monkeypatch.setattr(catalog, "load_catalog", lambda *a, **k: {"duckstation": None})
    monkeypatch.setattr(configgen, "resolve_config_dir", lambda pack, home: tmp_path)
    assert gen.prepare_launch(rom_path="/roms/a.cue", home=tmp_path, exec_path="x",
                              exec_args="", deadline=0.0) == {}
    assert _check_at_startup((tmp_path / "settings.ini").read_text()) == "false"
