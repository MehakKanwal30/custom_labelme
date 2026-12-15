from PyQt5 import QtCore, QtWidgets


class CleanFolderDialog(QtWidgets.QDialog):
    """Lists the extra folders labelme made (masks/, overlays/, fixed/) with a tick box
    each. Nothing is deleted here: selected() returns the ticked paths."""

    def __init__(self, entries, parent=None):
        """entries: [(path, kind text, file count)]"""
        super().__init__(parent)
        self.setWindowTitle(self.tr("Clean Folder"))
        self.setMinimumWidth(620)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(self.tr(
            "These folders were made by labelme. Ticked folders and everything in them "
            "will be deleted permanently. Images and JSON files are not touched.")))
        lay.itemAt(0).widget().setWordWrap(True)
        self.list = QtWidgets.QListWidget()
        for path, kind, count in entries:
            item = QtWidgets.QListWidgetItem("%s   [%s, %d file(s)]" % (path, kind, count))
            item.setData(QtCore.Qt.UserRole, path)
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.Checked)
            item.setToolTip(path)
            self.list.addItem(item)
        lay.addWidget(self.list)
        row = QtWidgets.QHBoxLayout()
        for text, state in ((self.tr("Tick all"), QtCore.Qt.Checked),
                            (self.tr("Untick all"), QtCore.Qt.Unchecked)):
            b = QtWidgets.QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, s=state: self._setAll(s))
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Cancel)
        self.deleteBtn = buttons.addButton(self.tr("Delete"), QtWidgets.QDialogButtonBox.AcceptRole)
        # Cancel is the default so Enter / Space never deletes by accident
        self.deleteBtn.setAutoDefault(False)
        buttons.button(QtWidgets.QDialogButtonBox.Cancel).setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.list.itemChanged.connect(self._refresh)
        self._refresh()

    def _setAll(self, state):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def selected(self):
        return [self.list.item(i).data(QtCore.Qt.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == QtCore.Qt.Checked]

    def _refresh(self, *_):
        n = len(self.selected())
        self.deleteBtn.setText(self.tr("Delete %d folder(s)") % n)
        self.deleteBtn.setEnabled(n > 0)
