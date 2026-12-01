from PyQt5 import QtCore, QtWidgets
from PyQt5.QtCore import Qt


class KeepHiddenDialog(QtWidgets.QDialog):
    """Choose labels that stay hidden on every image until you show them again.

    Non-modal: ticking a label hides it right away. Checked labels are never shown by
    Show / Hide / Toggle Polygons or by moving to another image."""

    hiddenChanged = QtCore.pyqtSignal(list)

    def __init__(self, labels, hidden, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Keep hidden"))
        self.setMinimumWidth(320)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel(self.tr(
            "Tick the labels to hide. They stay hidden on every image, and the\n"
            "Show / Toggle Polygons keys will not show them. Untick to show again.")))
        self.list = QtWidgets.QListWidget()
        self.list.setMinimumHeight(160)
        layout.addWidget(self.list)

        addRow = QtWidgets.QHBoxLayout()
        self.addEdit = QtWidgets.QLineEdit()
        self.addEdit.setPlaceholderText(self.tr("another label to hide..."))
        addBtn = QtWidgets.QPushButton(self.tr("Add"))
        addRow.addWidget(self.addEdit, 1)
        addRow.addWidget(addBtn)
        layout.addLayout(addRow)
        self.clearBtn = QtWidgets.QPushButton(self.tr("Show all labels (clear)"))
        layout.addWidget(self.clearBtn)

        self.setLabels(labels, hidden)
        self.list.itemChanged.connect(self._emit)
        addBtn.clicked.connect(self._add)
        self.addEdit.returnPressed.connect(self._add)
        self.clearBtn.clicked.connect(self._clear)

    def setLabels(self, labels, hidden):
        """Rebuild the list: every known label plus every hidden one, hidden ones ticked."""
        hidden = set(hidden)
        self.list.blockSignals(True)
        self.list.clear()
        for name in sorted(set(labels) | hidden, key=str.lower):
            item = QtWidgets.QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if name in hidden else Qt.Unchecked)
            self.list.addItem(item)
        self.list.blockSignals(False)

    def hidden(self):
        return [self.list.item(i).text() for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.Checked]

    def _emit(self, *_):
        self.hiddenChanged.emit(self.hidden())

    def _add(self):
        name = self.addEdit.text().strip()
        if not name:
            return
        for i in range(self.list.count()):
            if self.list.item(i).text() == name:
                self.list.item(i).setCheckState(Qt.Checked)
                break
        else:
            self.list.blockSignals(True)
            item = QtWidgets.QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.list.addItem(item)
            self.list.blockSignals(False)
        self.addEdit.clear()
        self._emit()

    def _clear(self):
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(Qt.Unchecked)
        self.list.blockSignals(False)
        self._emit()
