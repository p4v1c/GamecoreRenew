"""Every system file the installer writes is one the uninstaller removes.

Two services, a helper that ran as root, two sudoers rules and three udev rules
were still on the machine after an uninstall on a clean Arch: the uninstaller
named its files one by one, and nobody had added the new ones.
"""
import re
import subprocess
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "install"
SYSTEM_FILE = re.compile(
    r"(?:/etc/(?:systemd/(?:system|logind\.conf\.d)|security/limits\.d|sudoers\.d|udev/rules\.d|sddm\.conf\.d"
    r"|modules-load\.d)|/usr/local/bin|/usr/share/xsessions)/[\w.*@\[\]-]+(?:/[\w.*-]+)?")
# KDE's own file: patched, then restored from its backup.
RESTORED = {"/etc/sddm.conf.d/kde_settings.conf"}


def _named_in(path: Path) -> set[str]:
    code = "\n".join(line for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                     if not line.lstrip().startswith("#"))
    return {p.rstrip(".") for p in SYSTEM_FILE.findall(code)}


def test_nothing_the_installer_writes_outlives_the_uninstall():
    written = {"/usr/local/bin/" + f.name for f in (INSTALL / "bin").iterdir()}
    written |= {"/etc/systemd/system/" + f.name for f in (INSTALL / "system").glob("*.service")}
    written |= {"/etc/udev/rules.d/" + f.name for f in (INSTALL / "system").glob("*.rules")}
    sources = [INSTALL / "arch.sh", *(INSTALL / "steps").glob("*.sh"), *(INSTALL / "bin").iterdir(),
               *ROOT.glob("catalog/*/steps/*.sh"), *(ROOT / "backend/services/installer").glob("*.py")]
    for source in sources:
        written |= _named_in(source)
    assert len(written) > 25, "the installer's files are no longer found by this test"

    removed = _named_in(INSTALL / "uninstall.sh")
    # A bare *.wants is systemd's own folder, not a file of ours.
    left = sorted(p for p in written - RESTORED
                  if not p.endswith(".wants") and not any(fnmatch(p, r) for r in removed))
    assert left == []


def test_the_packages_a_boot_needs_are_never_removed():
    """`initrd /intel-ucode.img` in a boot entry, and a machine that no longer starts."""
    never = re.search(r"NEVER='(.+)'", (INSTALL / "uninstall.sh").read_text(encoding="utf-8"))[1]
    added = set(re.findall(r"pacman_optional (\S+-ucode)", (INSTALL / "arch.sh").read_text(encoding="utf-8")))
    assert added == {"intel-ucode", "amd-ucode"}
    assert [p for p in added if not re.fullmatch(never, p)] == []


def test_a_package_that_was_replaced_stays_protected():
    """`pacman -Qq sddm` answers `sddm-git` where the owner swapped it: that name
    is not on the list, and the login screen was offered for removal."""
    loop = re.search(r"    NEVER=.*?\n    done\n", (INSTALL / "uninstall.sh").read_text(encoding="utf-8"), re.S)[0]
    out = subprocess.run(["bash", "-c", """
        info() { :; }; CANDIDATES=(sddm p7zip gone); REMOVABLE=()
        pacman() { case "$*" in "-Qq sddm") echo sddm-git;; "-Qq p7zip") echo 7zip;;
                   -Qi*) echo "Required By     : None";; *) return 1;; esac; }
        """ + loop + 'echo "${REMOVABLE[*]}"'], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "7zip"
