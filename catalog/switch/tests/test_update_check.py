"""Ryujinx starts without its "update available" dialog.

"PromptAtStartup" opened a dialog that stayed over the game (measured on the
TV). The seed fixes new installs; `prepare_launch` fixes the boxes installed
before it.
"""
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("test_switch_update_gen",
                                              ROOT / "catalog/switch/generator.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

SEED = ROOT / "catalog/switch/seed/Config.json"


def test_the_seed_ships_the_update_check_off():
    assert json.loads(SEED.read_text())["update_checker_type"] == "Off"


def test_an_installed_box_has_the_prompt_turned_off_and_the_rest_kept(tmp_path):
    cfg = tmp_path / "Config.json"
    cfg.write_text(json.dumps({"update_checker_type": "PromptAtStartup",
                               "input_config": [{"id": "0-abc"}]}))
    assert gen.disable_update_check(cfg) is True
    data = json.loads(cfg.read_text())
    assert data["update_checker_type"] == "Off"
    assert data["input_config"] == [{"id": "0-abc"}]
    assert gen.disable_update_check(cfg) is False        # second launch: no write


def test_an_unreadable_config_is_left_alone(tmp_path):
    cfg = tmp_path / "Config.json"
    cfg.write_text("{not json")
    assert gen.disable_update_check(cfg) is False
    assert cfg.read_text() == "{not json"
    assert gen.disable_update_check(tmp_path / "missing.json") is False


def test_prepare_launch_writes_the_box_config(tmp_path, monkeypatch):
    from backend.services import catalog, configgen, paths
    (tmp_path / "Config.json").write_text(json.dumps({"update_checker_type": "PromptAtStartup"}))
    monkeypatch.setattr(catalog, "load_catalog", lambda *a, **k: {"switch": None})
    monkeypatch.setattr(configgen, "resolve_config_dir", lambda pack, home: tmp_path)
    monkeypatch.setattr(paths, "logs_dir", lambda: tmp_path / "logs")
    gen.prepare_launch(rom_path="/roms/a.nsp", home=tmp_path, exec_path="flatpak",
                       exec_args="", deadline=0.0)
    assert json.loads((tmp_path / "Config.json").read_text())["update_checker_type"] == "Off"
