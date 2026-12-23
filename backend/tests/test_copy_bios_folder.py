"""install/steps/copy-bios-folder.sh: the owner's folder, copied and left as it was."""
import getpass
import subprocess
import sys
from pathlib import Path
from types import ModuleType

STEP = Path(__file__).resolve().parents[2] / "install" / "steps" / "copy-bios-folder.sh"


def _run(src: Path, dest: Path) -> int:
    return subprocess.run(["bash", str(STEP), str(src), str(dest), getpass.getuser()],
                          capture_output=True).returncode


def test_files_are_copied_links_are_not_and_what_is_there_stays(tmp_path):
    src, dest = tmp_path / "my files", tmp_path / "data" / "bios"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "a.bin").write_bytes(b"a")
    (src / "b.bin").write_bytes(b"new")
    (src / "link").symlink_to("/etc/passwd")
    dest.mkdir(parents=True)
    (dest / "b.bin").write_bytes(b"old")

    assert _run(src, dest) == 0
    assert (dest / "sub" / "a.bin").read_bytes() == b"a"
    assert (dest / "b.bin").read_bytes() == b"old"
    assert not (dest / "link").exists()
    assert (src / "b.bin").read_bytes() == b"new"


def test_a_folder_that_holds_the_data_or_does_not_exist_is_refused(tmp_path):
    dest = tmp_path / "data" / "bios"
    assert _run(tmp_path / "nothing", dest) != 0
    assert _run(tmp_path, dest) != 0
    assert _run(dest, dest) == 0


def test_the_wizard_refuses_a_folder_that_is_not_one_of_bios_files(tmp_path, monkeypatch):
    qt = ModuleType("PySide6.QtWidgets")
    qt.__getattr__ = lambda name: type(name, (), {})        # the page is never built here
    monkeypatch.setitem(sys.modules, "PySide6", ModuleType("PySide6"))
    monkeypatch.setitem(sys.modules, "PySide6.QtWidgets", qt)
    monkeypatch.syspath_prepend(str(STEP.parents[1] / "installer-gui"))
    from bios_page import bios_source_problem

    assert bios_source_problem("") == "" == bios_source_problem(str(tmp_path))
    for wrong in ("relative", str(tmp_path / "nothing"), "/", str(Path.home())):
        assert bios_source_problem(wrong)
