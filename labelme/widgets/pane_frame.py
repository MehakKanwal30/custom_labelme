from PyQt5 import QtCore, QtGui, QtWidgets

# Panes beside the main canvas (Image, HU, Mask, Overlay, Fixed JSON) each sit in a
# PaneFrame with a small title bar. Drag a title bar onto another pane to move it to
# the left or right of that pane. PaneSplitter does the actual reordering.

_MIME = "application/x-labelme-pane"


class _TitleBar(QtWidgets.QLabel):
    def __init__(self, frame, title):
        super().__init__("☰  " + title)
        self._frame = frame
        self._press = None
        self.setAutoFillBackground(True)
        self.setBackgroundRole(QtGui.QPalette.Button)
        self.setForegroundRole(QtGui.QPalette.ButtonText)
        self.setContentsMargins(6, 2, 6, 2)
        font = self.font()
        font.setBold(True)
        self.setFont(font)
        self.setCursor(QtCore.Qt.OpenHandCursor)
        self.setToolTip(self.tr("Drag onto another pane to move this one beside it"))

    def mousePressEvent(self, ev):
        if ev.button() == QtCore.Qt.LeftButton:
            self._press = ev.pos()
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        self._press = None
        super().mouseReleaseEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._press is None or not (ev.buttons() & QtCore.Qt.LeftButton):
            return
        if (ev.pos() - self._press).manhattanLength() < QtWidgets.QApplication.startDragDistance():
            return
        self._press = None
        drag = QtGui.QDrag(self)
        mime = QtCore.QMimeData()
        mime.setData(_MIME, self._frame.key.encode())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab())
        drag.setHotSpot(ev.pos())
        PaneFrame._dragging = self._frame
        try:
            drag.exec_(QtCore.Qt.MoveAction)
        finally:
            PaneFrame._dragging = None


class PaneFrame(QtWidgets.QWidget):
    """Title bar + content. Follows the content's show/hide, so code can keep
    calling setVisible on the content widget itself."""

    _dragging = None

    def __init__(self, key, title, content):
        super().__init__()
        self.key = key
        self.content = content
        self.titleBar = _TitleBar(self, title)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.titleBar)
        lay.addWidget(content, 1)
        self.setAcceptDrops(True)
        self._marker = QtWidgets.QWidget(self)
        self._marker.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self._marker.setStyleSheet("background: rgba(80, 160, 255, 90); border: 2px solid rgb(80, 160, 255);")
        self._marker.hide()
        self.setVisible(not content.isHidden())
        content.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.content:
            if ev.type() == QtCore.QEvent.ShowToParent:
                self.show()
            elif ev.type() == QtCore.QEvent.HideToParent:
                self.hide()
        return False

    def setTitleBarVisible(self, on):
        self.titleBar.setVisible(on)

    # -- drop target --------------------------------------------------------------

    def _accepts(self, ev):
        src = PaneFrame._dragging
        return ev.mimeData().hasFormat(_MIME) and src is not None and src is not self

    def _after(self, ev):
        return ev.pos().x() >= self.width() / 2

    def dragEnterEvent(self, ev):
        if self._accepts(ev):
            ev.acceptProposedAction()
            self._showMarker(self._after(ev))
        else:
            ev.ignore()

    def dragMoveEvent(self, ev):
        if self._accepts(ev):
            ev.acceptProposedAction()
            self._showMarker(self._after(ev))
        else:
            ev.ignore()

    def dragLeaveEvent(self, ev):
        self._marker.hide()

    def dropEvent(self, ev):
        self._marker.hide()
        if not self._accepts(ev):
            ev.ignore()
            return
        ev.acceptProposedAction()
        splitter = self.parentWidget()
        if isinstance(splitter, PaneSplitter):
            splitter.movePane(PaneFrame._dragging, self, self._after(ev))

    def _showMarker(self, after):
        half = self.width() // 2
        self._marker.setGeometry(half if after else 0, 0, self.width() - half, self.height())
        self._marker.show()
        self._marker.raise_()


class PaneSplitter(QtWidgets.QSplitter):
    orderChanged = QtCore.pyqtSignal()

    def frames(self):
        return [self.widget(i) for i in range(self.count())]

    def order(self):
        return [f.key for f in self.frames()]

    def movePane(self, src, target, after):
        frames = self.frames()
        sizes = dict(zip(frames, self.sizes()))
        frames.remove(src)
        frames.insert(frames.index(target) + (1 if after else 0), src)
        self._apply(frames, sizes)

    def setOrder(self, keys):
        """Reorder by key; unknown keys are ignored, missing panes keep their place at the end."""
        frames = self.frames()
        by_key = {f.key: f for f in frames}
        ordered = [by_key[k] for k in keys if k in by_key]
        ordered += [f for f in frames if f not in ordered]
        if ordered != frames:
            self._apply(ordered, dict(zip(frames, self.sizes())), emit=False)

    def _apply(self, frames, sizes, emit=True):
        for i, f in enumerate(frames):
            self.insertWidget(i, f)
        self.setSizes([sizes[f] for f in frames])
        if emit:
            self.orderChanged.emit()
