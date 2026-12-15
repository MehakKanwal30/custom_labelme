from PyQt5 import QtCore, QtGui, QtWidgets

# Space works as Enter in every labelme window: it finishes the polygon being drawn,
# finalises Pixel Paint and presses OK / the default button in dialogs.
# Space keeps its normal job where it has one:
#   - typing in text boxes / spin boxes / editable combo boxes (labels like "soft plaque")
#   - clicking / ticking a focused button, checkbox or radio button
#   - any shortcut the caller says should win (keep(widget) -> True), e.g. Remove
#     Selected Point bound to Space while hovering a point in Edit mode.

_TEXT_INPUT = (QtWidgets.QLineEdit, QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit,
               QtWidgets.QAbstractSpinBox)


class SpaceAsEnterFilter(QtCore.QObject):
    def __init__(self, parent=None, keep=None):
        super().__init__(parent)
        self._keep = keep or (lambda widget: False)

    def _convert(self, obj, ev):
        if not isinstance(obj, QtWidgets.QWidget):
            return False
        if ev.key() != QtCore.Qt.Key_Space or ev.modifiers() != QtCore.Qt.NoModifier:
            return False
        if isinstance(obj, _TEXT_INPUT) or isinstance(obj, QtWidgets.QAbstractButton):
            return False
        if isinstance(obj, QtWidgets.QComboBox) and obj.isEditable():
            return False
        return not self._keep(obj)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.ShortcutOverride:
            # claim the key so a Space shortcut does not run instead of Enter
            if self._convert(obj, ev):
                ev.accept()
                return True
        elif t in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            if self._convert(obj, ev):
                enter = QtGui.QKeyEvent(t, QtCore.Qt.Key_Return, QtCore.Qt.NoModifier,
                                        "\r", ev.isAutoRepeat())
                QtWidgets.QApplication.sendEvent(obj, enter)
                return True
        return False
