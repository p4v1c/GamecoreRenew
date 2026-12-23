"""The wizard page that takes a folder of BIOS, firmware and key files."""
from pathlib import Path

from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWizardPage)

from widgets import subtitle, title


def bios_source_problem(folder: str) -> str:
    """Why this folder of BIOS files cannot be taken, or "". Empty is fine."""
    if not folder:
        return ""
    if not folder.startswith("/") or "\n" in folder or not Path(folder).is_dir():
        return "This folder does not exist. Choose another one, or leave the field empty."
    if Path(folder).resolve() in (Path("/"), Path("/home"), Path.home().resolve()):
        return "Choose the folder that holds the BIOS files, not a whole disk or home folder."
    return ""


class BiosPage(QWizardPage):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.addWidget(title("BIOS, firmware and keys (optional)"))
        lay.addWidget(subtitle("Some consoles need files from your own machine: PlayStation 1, 2 and 3, "
                               "Switch, Saturn, Mega-CD, and the DS for local multiplayer. If you have "
                               "them in a folder, choose it: GameCore recognises each file and puts it "
                               "in its place. Your folder is copied, never changed. You can also do "
                               "this later, in the bios folder of your data path."))
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("No folder")
        choose = QPushButton("Choose a folder")
        choose.setProperty("flat", True)
        choose.clicked.connect(self._choose)
        row = QHBoxLayout(); row.addWidget(self.folder); row.addWidget(choose)
        lay.addSpacing(10); lay.addLayout(row)
        lay.addStretch()

    def _choose(self):
        if folder := QFileDialog.getExistingDirectory(self, "BIOS files", self.folder.text()):
            self.folder.setText(folder)

    def validatePage(self):
        problem = bios_source_problem(self.folder.text().strip())
        if problem:
            QMessageBox.warning(self, "GameCore", problem)
        return not problem
