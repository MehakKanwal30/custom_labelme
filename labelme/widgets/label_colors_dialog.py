from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import Qt


def _rgb(value):
    """Plain Python ints (labelme's palette holds numpy numbers, which JSON cannot store)."""
    return tuple(int(x) for x in value)


def _swatch(rgb, size=18):
    pm = QtGui.QPixmap(size, size)
    pm.fill(QtGui.QColor(*rgb))
    p = QtGui.QPainter(pm)
    p.setPen(QtGui.QColor(0, 0, 0))
    p.drawRect(0, 0, size - 1, size - 1)
    p.end()
    return QtGui.QIcon(pm)


class LabelColorsDialog(QtWidgets.QDialog):
    """Assign the colour each label is drawn with.

    labels:   labels to list (in the order shown)
    current:  {label: (r, g, b)} colour in use now
    defaults: {label: (r, g, b)} colour the label gets with no custom assignment
    Changes apply live (colorsChanged carries {label: (r, g, b)} for labels that differ
    from their default)."""

    colorsChanged = QtCore.pyqtSignal(dict)

    def __init__(self, labels, current, defaults, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("Assign label colours"))
        self.setMinimumWidth(340)
        self._defaults = {k: _rgb(v) for k, v in defaults.items()}
        self._colors = {k: _rgb(v) for k, v in current.items()}

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel(self.tr(
            "Double-click a label to pick its colour.\n"
            "Drag labels up or down to rearrange the colours between them\n"
            "(the colours stay in place, the labels move).")))
        self.list = QtWidgets.QListWidget()
        self.list.setMinimumHeight(200)
        self.list.setDragDropMode(QtWidgets.QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setIconSize(QtCore.QSize(18, 18))
        layout.addWidget(self.list)

        row = QtWidgets.QHBoxLayout()
        self.pickBtn = QtWidgets.QPushButton(self.tr("Pick colour..."))
        self.resetBtn = QtWidgets.QPushButton(self.tr("Reset selected"))
        self.resetAllBtn = QtWidgets.QPushButton(self.tr("Reset all"))
        for b in (self.pickBtn, self.resetBtn, self.resetAllBtn):
            row.addWidget(b)
        layout.addLayout(row)

        self._fill(labels)
        self.list.itemDoubleClicked.connect(lambda it: self._pick(it.data(Qt.UserRole)))
        self.pickBtn.clicked.connect(self._pickSelected)
        self.resetBtn.clicked.connect(self._resetSelected)
        self.resetAllBtn.clicked.connect(self._resetAll)
        self.list.model().rowsMoved.connect(self._applyOrder)

    # -- helpers -----------------------------------------------------------------

    def _fill(self, labels):
        self.list.blockSignals(True)
        self.list.clear()
        for name in labels:
            item = QtWidgets.QListWidgetItem(name)
            item.setData(Qt.UserRole, name)
            item.setIcon(_swatch(self._colors.get(name, self._defaults.get(name, (128, 128, 128)))))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._slot_colors = [self._colors.get(n, (128, 128, 128)) for n in self.labels()]

    def labels(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def setLabels(self, labels, current, defaults):
        self._defaults = {k: _rgb(v) for k, v in defaults.items()}
        self._colors = {k: _rgb(v) for k, v in current.items()}
        self._fill(labels)

    def overrides(self):
        return {l: c for l, c in self._colors.items() if c != self._defaults.get(l)}

    def _refreshIcons(self):
        for i in range(self.list.count()):
            name = self.list.item(i).data(Qt.UserRole)
            self.list.item(i).setIcon(_swatch(self._colors.get(name, (128, 128, 128))))
        self._slot_colors = [self._colors.get(n, (128, 128, 128)) for n in self.labels()]

    def _emit(self):
        self._refreshIcons()
        self.colorsChanged.emit(self.overrides())

    # -- actions -----------------------------------------------------------------

    def setColor(self, label, rgb):
        self._colors[label] = _rgb(rgb)
        self._emit()

    def _pick(self, label):
        r, g, b = self._colors.get(label, (128, 128, 128))
        col = QtWidgets.QColorDialog.getColor(QtGui.QColor(r, g, b), self, self.tr("Colour for '%s'") % label)
        if col.isValid():
            self.setColor(label, (col.red(), col.green(), col.blue()))

    def _pickSelected(self):
        item = self.list.currentItem()
        if item is not None:
            self._pick(item.data(Qt.UserRole))

    def _resetSelected(self):
        item = self.list.currentItem()
        if item is None:
            return
        label = item.data(Qt.UserRole)
        if label in self._defaults:
            self._colors[label] = self._defaults[label]
        self._emit()

    def _resetAll(self):
        for label in self.labels():
            if label in self._defaults:
                self._colors[label] = self._defaults[label]
        self._emit()

    def _applyOrder(self, *_):
        """After a drag: the colours stay in their slots, so each label takes the colour of
        the slot it was dropped into."""
        for name, col in zip(self.labels(), self._slot_colors):
            self._colors[name] = col
        self._emit()
