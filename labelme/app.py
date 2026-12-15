# -*- coding: utf-8 -*-

import functools
import html
import math
import os
import os.path as osp
import json
import re
import shutil
import webbrowser

import imgviz
import natsort
import numpy as np
from loguru import logger
from PyQt5 import QtCore
from PyQt5 import QtGui
from PyQt5 import QtWidgets
from PyQt5.QtCore import Qt

#EDITED FREEHAND DISTANCE
from PyQt5.QtWidgets import QDoubleSpinBox, QLabel
#END

from labelme import __appname__
from labelme._automation import bbox_from_text
from labelme import label_colors
from labelme.config import get_config
from labelme.label_file import LabelFile
from labelme.label_file import LabelFileError
from labelme.shape import Shape
from labelme.widgets import AiPromptWidget
from labelme.widgets import BrightnessContrastDialog
from labelme.widgets import Canvas
from labelme.widgets import FileDialogPreview
from labelme.widgets import LabelDialog
from labelme.widgets import LabelListWidget
from labelme.widgets import LabelListWidgetItem
from labelme.widgets import MaskLabelDialog
from labelme.widgets import MirrorSnapDialog
from labelme.widgets import ShrinkPolygonsDialog
from labelme.widgets import HuView
from labelme.widgets import KeepHiddenDialog
from labelme.widgets import PaneFrame
from labelme.widgets import SpaceAsEnterFilter
from labelme.widgets import CleanFolderDialog
from labelme.widgets import PaneSplitter
from labelme.widgets import LabelColorsDialog
from labelme.widgets import get_existing_directory
from labelme.widgets import slim_file_dialog
from labelme.widgets import HuWindowDialog
from labelme.widgets import ReferenceView
from labelme.widgets import ToolBar
from labelme.widgets import UniqueLabelQListWidget
from labelme.widgets import ZoomWidget

#EDITED SHOW OG
from PyQt5.QtCore import QTimer
#END

from . import utils

# FIXME
# - [medium] Set max zoom value to something big enough for FitWidth/Window

# TODO(unknown):
# - Zoom is too "steppy".


LABEL_COLORMAP = imgviz.label_colormap()


class MainWindow(QtWidgets.QMainWindow):
    FIT_WINDOW, FIT_WIDTH, MANUAL_ZOOM = 0, 1, 2

    def __init__(
        self,
        config=None,
        filename=None,
        output=None,
        output_file=None,
        output_dir=None,
    ):
        if output is not None:
            logger.warning("argument output is deprecated, use output_file instead")
            if output_file is None:
                output_file = output

        # see labelme/config/default_config.yaml for valid configuration
        if config is None:
            config = get_config()
        self._config = config

        # set default shape colors
        Shape.line_color = QtGui.QColor(*self._config["shape"]["line_color"])  # type: ignore[assignment]
        Shape.fill_color = QtGui.QColor(*self._config["shape"]["fill_color"])  # type: ignore[assignment]
        Shape.select_line_color = QtGui.QColor(  # type: ignore[assignment]
            *self._config["shape"]["select_line_color"]
        )
        Shape.select_fill_color = QtGui.QColor(  # type: ignore[assignment]
            *self._config["shape"]["select_fill_color"]
        )
        Shape.vertex_fill_color = QtGui.QColor(  # type: ignore[assignment]
            *self._config["shape"]["vertex_fill_color"]
        )
        Shape.hvertex_fill_color = QtGui.QColor(  # type: ignore[assignment]
            *self._config["shape"]["hvertex_fill_color"]
        )

        # Set point size from config file
        Shape.point_size = self._config["shape"]["point_size"]

        super(MainWindow, self).__init__()
        self.setWindowTitle(__appname__)

        # Whether we need to save or not.
        self.dirty = False

        self._noSelectionSlot = False

        self._copied_shapes = None

        # Main widgets and related state.
        self.labelDialog = LabelDialog(
            parent=self,
            labels=self._config["labels"],
            sort_labels=self._config["sort_labels"],
            show_text_field=self._config["show_label_text_field"],
            completion=self._config["label_completion"],
            fit_to_content=self._config["fit_to_content"],
            flags=self._config["label_flags"],
        )

        self.labelList = LabelListWidget()
        self.lastOpenDir = None

        self.flag_dock = self.flag_widget = None
        self.flag_dock = QtWidgets.QDockWidget(self.tr("Flags"), self)
        self.flag_dock.setObjectName("Flags")
        self.flag_widget = QtWidgets.QListWidget()
        if config["flags"]:
            self.loadFlags({k: False for k in config["flags"]})
        self.flag_dock.setWidget(self.flag_widget)
        self.flag_widget.itemChanged.connect(self.setDirty)

        self.labelList.itemSelectionChanged.connect(self.labelSelectionChanged)
        self.labelList.itemDoubleClicked.connect(self._edit_label)
        self.labelList.itemChanged.connect(self.labelItemChanged)
        self.labelList.itemDropped.connect(self.labelOrderChanged)
        self.shape_dock = QtWidgets.QDockWidget(self.tr("Polygon Labels"), self)
        self.shape_dock.setObjectName("Labels")
        self.shape_dock.setWidget(self.labelList)

        self.uniqLabelList = UniqueLabelQListWidget()
        self.uniqLabelList.setToolTip(
            self.tr(
                "Select label to start annotating for it. " "Press 'Esc' to deselect."
            )
        )
        if self._config["labels"]:
            for label in self._config["labels"]:
                item = self.uniqLabelList.createItemFromLabel(label)
                self.uniqLabelList.addItem(item)
                rgb = self._get_rgb_by_label(label)
                self.uniqLabelList.setItemLabel(item, label, rgb)
        self.label_dock = QtWidgets.QDockWidget(self.tr("Label List"), self)
        self.label_dock.setObjectName("Label List")
        self.label_dock.setWidget(self.uniqLabelList)

        self.fileSearch = QtWidgets.QLineEdit()
        self.fileSearch.setPlaceholderText(self.tr("Search Filename"))
        self.fileSearch.textChanged.connect(self.fileSearchChanged)
        self.fileListWidget = QtWidgets.QListWidget()
        self.fileListWidget.itemSelectionChanged.connect(self.fileSelectionChanged)
        fileListLayout = QtWidgets.QVBoxLayout()
        fileListLayout.setContentsMargins(0, 0, 0, 0)
        fileListLayout.setSpacing(0)
        fileListLayout.addWidget(self.fileSearch)
        fileListLayout.addWidget(self.fileListWidget)
        self.file_dock = QtWidgets.QDockWidget(self.tr("File List"), self)
        self.file_dock.setObjectName("Files")
        fileListWidget = QtWidgets.QWidget()
        fileListWidget.setLayout(fileListLayout)
        self.file_dock.setWidget(fileListWidget)

        self.zoomWidget = ZoomWidget()
        self.setAcceptDrops(True)

        #EDITED ZOOM
        self._last_global_zoom = None
        self._last_global_zoom_mode = None
        self._last_scroll_h_ratio = 0.0
        self._last_scroll_v_ratio = 0.0
        #END

        #EDITED HIDE ANNOTATIONS
        self._hide_annotations = False
        #END

        #EDITED KEEP HIDDEN LABELS
        self._hidden_labels = set()
        self._label_colors = {}  # user-assigned colours {label: (r, g, b)}
        self._syncing_label_visibility = False
        #END

        self._replace_polygon_template = None

        self.canvas = Canvas(
            epsilon=self._config["epsilon"],
            double_click=self._config["canvas"]["double_click"],
            num_backups=self._config["canvas"]["num_backups"],
            crosshair=self._config["canvas"]["crosshair"],
        )
        self.canvas.zoomRequest.connect(self.zoomRequest)
        self.canvas.splitRequested.connect(self.splitPolygon)
        self.canvas.splitMessage.connect(lambda m: self.status(m, 8000))
        self.canvas.mouseMoved.connect(
            lambda pos: self.status(f"Mouse is at: x={pos.x()}, y={pos.y()}")
        )

        scrollArea = QtWidgets.QScrollArea()
        scrollArea.setWidget(self.canvas)
        scrollArea.setWidgetResizable(True)
        self.scrollArea = scrollArea
        self.scrollBars = {
            Qt.Vertical: scrollArea.verticalScrollBar(),  # type: ignore[attr-defined]
            Qt.Horizontal: scrollArea.horizontalScrollBar(),  # type: ignore[attr-defined]
        }
        self.canvas.scrollRequest.connect(self.scrollRequest)

        self.canvas.newShape.connect(self.newShape)
        self.canvas.shapeMoved.connect(self.setDirty)
        self.canvas.selectionChanged.connect(self.shapeSelectionChanged)
        self.canvas.drawingPolygon.connect(self.toggleDrawingSensitive)

        # Central splitter: main canvas + optional read-only Mask / Overlay panes
        self.maskView = ReferenceView("Mask")
        self.overlayView = ReferenceView("Overlay")
        self.fixedView = ReferenceView("Fixed JSON")
        self.huView = HuView(
            self.canvas,
            epsilon=self._config["epsilon"],
            double_click=self._config["canvas"]["double_click"],
            num_backups=self._config["canvas"]["num_backups"],
            crosshair=self._config["canvas"]["crosshair"],
        )
        self.huView.hide()
        self.huView.canvas.zoomRequest.connect(self._huZoomRequest)
        self.huView.canvas.scrollRequest.connect(self.scrollRequest)
        self.maskView.hide()
        self.overlayView.hide()
        self.fixedView.hide()
        # Each pane sits in a PaneFrame with a title bar; drag a title bar onto
        # another pane to reorder them. The order is remembered (view/pane_order).
        self.viewSplitter = PaneSplitter(Qt.Horizontal)  # type: ignore[attr-defined]
        self.viewSplitter.setChildrenCollapsible(False)
        for _key, _title, _w in (
            ("image", self.tr("Image"), scrollArea),
            ("hu", self.tr("HU window"), self.huView),
            ("mask", self.tr("Mask"), self.maskView),
            ("overlay", self.tr("Overlay"), self.overlayView),
            ("fixed", self.tr("Fixed JSON"), self.fixedView),
        ):
            _frame = PaneFrame(_key, _title, _w)
            _frame.setTitleBarVisible(False)  # shown once a second pane is open
            self.viewSplitter.addWidget(_frame)
        self.viewSplitter.orderChanged.connect(self._savePaneOrder)
        self.setCentralWidget(self.viewSplitter)
        for _bar in self.scrollBars.values():
            _bar.valueChanged.connect(lambda *_: self._syncReferenceViews())
            _bar.rangeChanged.connect(lambda *_: self._syncReferenceViews())

        features = QtWidgets.QDockWidget.DockWidgetFeatures()
        for dock in ["flag_dock", "label_dock", "shape_dock", "file_dock"]:
            if self._config[dock]["closable"]:
                features = features | QtWidgets.QDockWidget.DockWidgetClosable
            if self._config[dock]["floatable"]:
                features = features | QtWidgets.QDockWidget.DockWidgetFloatable
            if self._config[dock]["movable"]:
                features = features | QtWidgets.QDockWidget.DockWidgetMovable
            getattr(self, dock).setFeatures(features)
            if self._config[dock]["show"] is False:
                getattr(self, dock).setVisible(False)

        self.addDockWidget(Qt.RightDockWidgetArea, self.flag_dock)  # type: ignore[attr-defined]
        self.addDockWidget(Qt.RightDockWidgetArea, self.label_dock)  # type: ignore[attr-defined]
        self.addDockWidget(Qt.RightDockWidgetArea, self.shape_dock)  # type: ignore[attr-defined]
        self.addDockWidget(Qt.RightDockWidgetArea, self.file_dock)  # type: ignore[attr-defined]

        # Actions
        action = functools.partial(utils.newAction, self)
        shortcuts = self._config["shortcuts"]
        quit = action(
            self.tr("&Quit"),
            self.close,
            shortcuts["quit"],
            "quit",
            self.tr("Quit application"),
        )
        open_ = action(
            self.tr("&Open\n"),
            self.openFile,
            shortcuts["open"],
            "open",
            self.tr("Open image or label file"),
        )
        opendir = action(
            self.tr("Open Dir"),
            self.openDirDialog,
            shortcuts["open_dir"],
            "open",
            self.tr("Open Dir"),
        )
        openNextImg = action(
            self.tr("&Next Image"),
            self.openNextImg,
            shortcuts["open_next"],
            "next",
            self.tr("Open next (hold Ctl+Shift to copy labels)"),
            enabled=False,
        )
        openPrevImg = action(
            self.tr("&Prev Image"),
            self.openPrevImg,
            shortcuts["open_prev"],
            "prev",
            self.tr("Open prev (hold Ctl+Shift to copy labels)"),
            enabled=False,
        )
        save = action(
            self.tr("&Save\n"),
            self.saveFile,
            shortcuts["save"],
            "save",
            self.tr("Save labels to file"),
            enabled=False,
        )
        saveAs = action(
            self.tr("&Save As"),
            self.saveFileAs,
            shortcuts["save_as"],
            "save-as",
            self.tr("Save labels to a different file"),
            enabled=False,
        )

        deleteFile = action(
            self.tr("&Delete File"),
            self.deleteFile,
            shortcuts["delete_file"],
            "delete",
            self.tr("Delete current label file"),
            enabled=False,
        )

        changeOutputDir = action(
            self.tr("&Change Output Dir"),
            slot=self.changeOutputDirDialog,
            shortcut=shortcuts["save_to"],
            icon="open",
            tip=self.tr("Change where annotations are loaded/saved"),
        )

        saveAuto = action(
            text=self.tr("Save &Automatically"),
            slot=lambda x: self.actions.saveAuto.setChecked(x),  # type: ignore[attr-defined]
            icon="save",
            tip=self.tr("Save automatically"),
            checkable=True,
            enabled=True,
        )
        saveAuto.setChecked(self._config["auto_save"])

        saveWithImageData = action(
            text=self.tr("Save With Image Data"),
            slot=self.enableSaveImageWithData,
            tip=self.tr("Save image data in label file"),
            checkable=True,
            checked=self._config["store_data"],
        )

        close = action(
            self.tr("&Close"),
            self.closeFile,
            shortcuts["close"],
            "close",
            self.tr("Close current file"),
        )

        toggle_keep_prev_mode = action(
            self.tr("Keep Annotation"),
            self.toggleKeepPrevMode,
            shortcuts["toggle_keep_prev_mode"],
            None,
            self.tr('Toggle "keep previous annotation" mode'),
            checkable=True,
        )
        toggle_keep_prev_mode.setChecked(self._config["keep_prev"])

        createMode = action(
            self.tr("Create Polygons"),
            lambda: self.toggleDrawMode(False, createMode="polygon"),
            shortcuts["create_polygon"],
            "objects",
            self.tr("Start drawing polygons"),
            enabled=False,
        )
        createRectangleMode = action(
            self.tr("Create Rectangle"),
            lambda: self.toggleDrawMode(False, createMode="rectangle"),
            shortcuts["create_rectangle"],
            "objects",
            self.tr("Start drawing rectangles"),
            enabled=False,
        )
        createCircleMode = action(
            self.tr("Create Circle"),
            lambda: self.toggleDrawMode(False, createMode="circle"),
            shortcuts["create_circle"],
            "objects",
            self.tr("Start drawing circles"),
            enabled=False,
        )
        createLineMode = action(
            self.tr("Create Line"),
            lambda: self.toggleDrawMode(False, createMode="line"),
            shortcuts["create_line"],
            "objects",
            self.tr("Start drawing lines"),
            enabled=False,
        )
        createPointMode = action(
            self.tr("Create Point"),
            lambda: self.toggleDrawMode(False, createMode="point"),
            shortcuts["create_point"],
            "objects",
            self.tr("Start drawing points"),
            enabled=False,
        )
        createLineStripMode = action(
            self.tr("Create LineStrip"),
            lambda: self.toggleDrawMode(False, createMode="linestrip"),
            shortcuts["create_linestrip"],
            "objects",
            self.tr("Start drawing linestrip. Ctrl+LeftClick ends creation."),
            enabled=False,
        )
        createAiPolygonMode = action(
            self.tr("Create AI-Polygon"),
            lambda: self.toggleDrawMode(False, createMode="ai_polygon"),
            None,
            "objects",
            self.tr("Start drawing ai_polygon. Ctrl+LeftClick ends creation."),
            enabled=False,
        )
        createAiMaskMode = action(
            self.tr("Create AI-Mask"),
            lambda: self.toggleDrawMode(False, createMode="ai_mask"),
            None,
            "objects",
            self.tr("Start drawing ai_mask. Ctrl+LeftClick ends creation."),
            enabled=False,
        )
        #EDITED PIXEL PAINT
        createPixelPaintMode = action(
            self.tr("Pixel\nPaint"),
            lambda: self.toggleDrawMode(False, createMode="pixelpaint"),
            "Ctrl+R",
            "color",
            self.tr(
                "Paint individual pixels. LMB drag = paint, RMB drag = erase. "
                "Ctrl+LMB or Enter to confirm and assign a label."
            ),
            checkable=True,
            enabled=False,
        )
        #END
        editMode = action(
            self.tr("Edit Polygons"),
            self.setEditMode,
            shortcuts["edit_polygon"],
            "edit",
            self.tr("Move and edit the selected polygons"),
            enabled=False,
        )

        delete = action(
            self.tr("Delete Polygons"),
            self.deleteSelectedShape,
            shortcuts["delete_polygon"],
            "cancel",
            self.tr("Delete the selected polygons"),
            enabled=False,
        )
        # Add Shift variants of every delete shortcut so Shift+<key> skips the confirmation popup.
        _del_shortcuts = shortcuts["delete_polygon"]
        if not isinstance(_del_shortcuts, (list, tuple)):
            _del_shortcuts = [_del_shortcuts]
        _shift_variants = [f"Shift+{s}" for s in _del_shortcuts if s]
        delete.setShortcuts(list(_del_shortcuts) + _shift_variants)
        duplicate = action(
            self.tr("Duplicate Polygons"),
            self.duplicateSelectedShape,
            shortcuts["duplicate_polygon"],
            "copy",
            self.tr("Create a duplicate of the selected polygons"),
            enabled=False,
        )
        copy = action(
            self.tr("Copy Polygons"),
            self.copySelectedShape,
            shortcuts["copy_polygon"],
            "copy_clipboard",
            self.tr("Copy selected polygons to clipboard"),
            enabled=False,
        )
        paste = action(
            self.tr("Paste Polygons"),
            self.pasteSelectedShape,
            shortcuts["paste_polygon"],
            "paste",
            self.tr("Paste copied polygons"),
            enabled=False,
        )
        
        removePoint = action(
            text=self.tr("Remove Selected Point"),
            slot=self.removeSelectedPoint,
            shortcut=shortcuts["remove_selected_point"],
            icon="edit",
            tip=self.tr("Remove selected point from polygon"),
            enabled=False,
        )

        undoLastPoint = action(
            self.tr("Undo last point"),
            self.canvas.undoLastPoint,
            shortcuts["undo_last_point"],
            "undo",
            self.tr("Undo last drawn point"),
            enabled=False,
        )

        undo = action(
            self.tr("Undo\n"),
            self.undoShapeEdit,
            shortcuts["undo"],
            "undo",
            self.tr("Undo last add and edit of shape"),
            enabled=False,
        )

        #EDITED REDO
        redoLastPoint = action(
            self.tr("Redo last point"),
            self.canvas.redoLastPoint,  # make sure this method exists in Canvas
            shortcuts.get("redo_last_point", "Ctrl+Y"),
            "redo_point",
            self.tr("Redo last undone point"),
            enabled=False,
        )

        # --- Redo last shape edit (shape-level redo) ---
        redoShape = action(
            self.tr("Redo shape edit"),
            self.redoShapeEdit,  # make sure this method exists in MainWindow
            shortcuts.get("redo_shape", "Ctrl+Y"),
            "redo",
            self.tr("Redo last undone shape edit (flip, move, delete, add)"),
            enabled=False,
        )
        #END

        #EDITED GHOST FLIP
        flip_horizontal = action(
            self.tr("&Flip Horizontal View"),
            self.toggleFlipHorizontal,
            "H",  # shortcut key
            "flip",  # icon name if you want to add a custom one later
            self.tr("Flip the image horizontally for easier annotation"),
            checkable=True  # allows toggling on/off
        )
        flip_vertical = action(
            self.tr("&Flip Vertical View"),
            self.toggleFlipVertical,
            "V",  # shortcut key
            "flip_vertical",  # icon name (optional — you can use same "flip" if no vertical icon)
            self.tr("Flip the image vertically for easier annotation"),
            checkable=True
        )
        
        #END

        #EDITED ANNOTATION FOLLOW MOUSE
        annotationFollowMouse = action(
            self.tr("Follow Mouse"),
            self.toggleAnnotationFollowMouse,
            "C",
            None,
            self.tr("When only one annotation is visible, its center follows the mouse cursor"),
            checkable=True,
            enabled=True,
        )
        #END

        #EDITED SELECTED SHAPE PRIORITY
        selectedShapePriority = action(
            self.tr("Selection\nPriority"),
            self.toggleSelectedShapePriority,
            "Z",
            None,
            self.tr("When on, hovering/clicking near points prioritizes the selected shape over shapes on top"),
            checkable=True,
            enabled=True,
        )
        selectedShapePriority.setChecked(True)
        #END

        #EDITED SHOW OG
        showOriginal = action(
            self.tr("&Show Original"),
            self.toggleShowOriginal,       # <-- we'll define this below
            "B",                           # shortcut key
            "reset",                       # icon name (you can change this to any existing icon name)
            self.tr("Temporarily show the original image without flips or adjustments"),
            checkable=True,                # ✅ make it a toggle button
            enabled=True,
        )
        #END

        hideAll = action(
            self.tr("&Hide\nPolygons"),
            functools.partial(self._togglePolygonsFromUser, False),
            shortcuts["hide_all_polygons"],
            icon="eye",
            tip=self.tr("Hide all polygons"),
            enabled=False,
        )
        showAll = action(
            self.tr("&Show\nPolygons"),
            functools.partial(self._togglePolygonsFromUser, True),
            shortcuts["show_all_polygons"],
            icon="eye",
            tip=self.tr("Show all polygons"),
            enabled=False,
        )
        toggleAll = action(
            self.tr("&Toggle\nPolygons"),
            functools.partial(self._togglePolygonsFromUser, None),
            shortcuts["toggle_all_polygons"],
            icon="eye",
            tip=self.tr("Toggle all polygons"),
            enabled=False,
        )

        help = action(
            self.tr("&Tutorial"),
            self.tutorial,
            icon="help",
            tip=self.tr("Show tutorial page"),
        )

        zoom = QtWidgets.QWidgetAction(self)
        zoomBoxLayout = QtWidgets.QVBoxLayout()
        zoomLabel = QtWidgets.QLabel(self.tr("Zoom"))
        zoomLabel.setAlignment(Qt.AlignCenter)  # type: ignore[attr-defined]
        zoomBoxLayout.addWidget(zoomLabel)
        zoomBoxLayout.addWidget(self.zoomWidget)
        zoom.setDefaultWidget(QtWidgets.QWidget())
        zoom.defaultWidget().setLayout(zoomBoxLayout)  # type: ignore[union-attr]
        self.zoomWidget.setWhatsThis(
            str(
                self.tr(
                    "Zoom in or out of the image. Also accessible with "
                    "{} and {} from the canvas."
                )
            ).format(
                utils.fmtShortcut(
                    "{},{}".format(shortcuts["zoom_in"], shortcuts["zoom_out"])
                ),
                utils.fmtShortcut(self.tr("Ctrl+Wheel")),
            )
        )
        self.zoomWidget.setEnabled(False)

        #EDITED FREEHAND DISTANCE
        lasso = QtWidgets.QWidgetAction(self)
        lassoBoxLayout = QtWidgets.QVBoxLayout()

        lassoLabel = QtWidgets.QLabel(self.tr("Lasso Step"))
        lassoLabel.setAlignment(Qt.AlignCenter)
        self.lassoSpin = QtWidgets.QDoubleSpinBox()
        self.lassoSpin.setRange(0.1, 50.0)
        self.lassoSpin.setSingleStep(0.1)
        self.lassoSpin.setValue(2.0)
        self.lassoSpin.setToolTip(self.tr("Distance between lasso points in freehand mode"))
        self.lassoSpin.valueChanged.connect(self.updateLassoStep)

        lassoBoxLayout.addWidget(lassoLabel)
        lassoBoxLayout.addWidget(self.lassoSpin)

        lasso.setDefaultWidget(QtWidgets.QWidget())
        lasso.defaultWidget().setLayout(lassoBoxLayout)
        #END

        zoomIn = action(
            self.tr("Zoom &In"),
            functools.partial(self.addZoom, 1.1),
            shortcuts["zoom_in"],
            "zoom-in",
            self.tr("Increase zoom level"),
            enabled=False,
        )
        zoomOut = action(
            self.tr("&Zoom Out"),
            functools.partial(self.addZoom, 0.9),
            shortcuts["zoom_out"],
            "zoom-out",
            self.tr("Decrease zoom level"),
            enabled=False,
        )
        zoomOrg = action(
            self.tr("&Original size"),
            functools.partial(self.setZoom, 100),
            shortcuts["zoom_to_original"],
            "zoom",
            self.tr("Zoom to original size"),
            enabled=False,
        )
        keepPrevScale = action(
            self.tr("Keep Scale"),
            self.enableKeepPrevScale,
            tip=self.tr("Keep previous zoom scale"),
            checkable=True,
            checked=self._config["keep_prev_scale"],
            enabled=True,
        )
        fitWindow = action(
            self.tr("&Fit Window"),
            self.setFitWindow,
            shortcuts["fit_window"],
            "fit-window",
            self.tr("Zoom follows window size"),
            checkable=True,
            enabled=False,
        )
        fitWidth = action(
            self.tr("Fit &Width"),
            self.setFitWidth,
            shortcuts["fit_width"],
            "fit-width",
            self.tr("Zoom follows window width"),
            checkable=True,
            enabled=False,
        )
        brightnessContrast = action(
            self.tr("&Brightness Contrast"),
            self.brightnessContrast,
            None,
            "color",
            self.tr("Adjust brightness and contrast"),
            enabled=False,
        )
        keepPrevBrightness = action(
            self.tr("Keep\nBrightness"),
            self.enableKeepPrevBrightness,
            tip=self.tr("Carry brightness/contrast settings to each new image"),
            checkable=True,
            checked=self._config.get("keep_prev_brightness", False),
            enabled=True,
        )
        #EDITED PIXEL GRID
        pixelGrid = action(
            self.tr("Pixel\nGrid"),
            self.togglePixelGrid,
            "X",
            tip=self.tr("Show pixel grid overlay (best used when zoomed in)"),
            checkable=True,
            checked=False,
            enabled=True,
        )
        #END

        #EDITED HIDE ANNOTATIONS
        hideAnnotations = action(
            self.tr("Hide\nAnnotations"),
            self.toggleHideAnnotations,
            "G",
            tip=self.tr("Persist annotation visibility across image changes"),
            checkable=True,
            checked=False,
            enabled=True,
        )
        #END

        #EDITED KEEP HIDDEN LABELS
        keepHiddenLabels = action(
            self.tr("Keep\nHidden"),
            self.openKeepHiddenDialog,
            "L",
            tip=self.tr("Choose labels that stay hidden on every image (Show / Toggle Polygons won't show them)"),
            checkable=True,
            checked=False,
            enabled=True,
        )
        #END

        assignColors = action(
            self.tr("Assign Label Colours..."),
            self.openLabelColorsDialog,
            tip=self.tr("Choose or rearrange the colour each label is drawn with"),
        )

        #EDITED ANNOTATION OPS
        deletePolygon = action(
            self.tr("Auto Delete"),
            self.deletePolygonOp,
            tip=self.tr("Toggle: auto-delete the annotation in view on each image switch (needs exactly 1 in view)"),
            checkable=True,
            enabled=True,
        )
        deletePolygonMulti = action(
            self.tr("Delete All"),
            None,
            tip=self.tr("When active, auto-delete removes ALL annotations in view instead of requiring exactly 1"),
            checkable=True,
            enabled=True,
        )
        replaceLabel = action(
            self.tr("Replace Label"),
            self.replaceLabelOp,
            tip=self.tr("Toggle: auto-replace the label of the annotation in view on each image switch (needs exactly 1 in view)"),
            checkable=True,
            enabled=True,
        )

        _OP_BTN_W  = 130  # shared fixed width for all annotation-op toolbar widgets
        _OP_BTN_H  = 26
        _OP_SUB_H  = 16
        _OP_SUB_PT = 8

        # Auto Delete: button + "Delete All" checkbox stacked in one toolbar widget
        autoDeleteWidget = QtWidgets.QWidgetAction(self)
        _adContainer = QtWidgets.QWidget()
        _adContainer.setFixedWidth(_OP_BTN_W)
        _adLayout = QtWidgets.QVBoxLayout(_adContainer)
        _adLayout.setContentsMargins(2, 1, 2, 1)
        _adLayout.setSpacing(1)
        _adBtn = QtWidgets.QToolButton()
        _adBtn.setDefaultAction(deletePolygon)
        _adBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _adBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        self.deleteAllCheck = QtWidgets.QCheckBox(self.tr("Delete All"))
        _adFont = self.deleteAllCheck.font()
        _adFont.setPointSize(_OP_SUB_PT)
        self.deleteAllCheck.setFont(_adFont)
        self.deleteAllCheck.setFixedHeight(_OP_SUB_H)
        self.deleteAllCheck.toggled.connect(deletePolygonMulti.setChecked)
        deletePolygonMulti.toggled.connect(self.deleteAllCheck.setChecked)
        _adLayout.addWidget(_adBtn)
        _adLayout.addWidget(self.deleteAllCheck)
        autoDeleteWidget.setDefaultWidget(_adContainer)

        # Replace Label: button + old-label + new-label text boxes stacked in one toolbar widget
        replaceLabelWidget = QtWidgets.QWidgetAction(self)
        _rlContainer = QtWidgets.QWidget()
        _rlContainer.setFixedWidth(_OP_BTN_W)
        _rlLayout = QtWidgets.QVBoxLayout(_rlContainer)
        _rlLayout.setContentsMargins(2, 1, 2, 1)
        _rlLayout.setSpacing(1)
        _rlBtn = QtWidgets.QToolButton()
        _rlBtn.setDefaultAction(replaceLabel)
        _rlBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _rlBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        _rlFont = QtGui.QFont()
        _rlFont.setPointSize(_OP_SUB_PT)
        self.replaceLabelOldEdit = QtWidgets.QLineEdit()
        self.replaceLabelOldEdit.setPlaceholderText(self.tr("old label (opt)"))
        self.replaceLabelOldEdit.setFont(_rlFont)
        self.replaceLabelOldEdit.setFixedHeight(_OP_SUB_H)
        self.replaceLabelEdit = QtWidgets.QLineEdit()
        self.replaceLabelEdit.setPlaceholderText(self.tr("new label"))
        self.replaceLabelEdit.setFont(_rlFont)
        self.replaceLabelEdit.setFixedHeight(_OP_SUB_H)
        _rlLayout.addWidget(_rlBtn)
        _rlLayout.addWidget(self.replaceLabelOldEdit)
        _rlLayout.addWidget(self.replaceLabelEdit)
        replaceLabelWidget.setDefaultWidget(_rlContainer)

        replacePolygon = action(
            self.tr("Replace Polygon"),
            self.replacePolygonOp,
            tip=self.tr("Toggle: click with 1 annotation in view to store template; auto-replaces on each image switch"),
            checkable=True,
            enabled=True,
        )

        # Replace Polygon: button + template-info label stacked in one toolbar widget
        replacePolygonWidget = QtWidgets.QWidgetAction(self)
        _rpContainer = QtWidgets.QWidget()
        _rpContainer.setFixedWidth(_OP_BTN_W)
        _rpLayout = QtWidgets.QVBoxLayout(_rpContainer)
        _rpLayout.setContentsMargins(2, 1, 2, 1)
        _rpLayout.setSpacing(1)
        _rpBtn = QtWidgets.QToolButton()
        _rpBtn.setDefaultAction(replacePolygon)
        _rpBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _rpBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        self.replacePolygonTemplateLabel = QtWidgets.QLabel(self.tr("(none)"))
        _rpFont = self.replacePolygonTemplateLabel.font()
        _rpFont.setPointSize(_OP_SUB_PT)
        self.replacePolygonTemplateLabel.setFont(_rpFont)
        self.replacePolygonTemplateLabel.setFixedHeight(_OP_SUB_H)
        self.replacePolygonTemplateLabel.setAlignment(Qt.AlignCenter)  # type: ignore[attr-defined]
        _rpLayout.addWidget(_rpBtn)
        _rpLayout.addWidget(self.replacePolygonTemplateLabel)
        replacePolygonWidget.setDefaultWidget(_rpContainer)

        separateLR = action(
            self.tr("Separate L/R"),
            self.separateLROp,
            tip=self.tr("Toggle: auto-add left/right prefix to all annotations on each image switch"),
            checkable=True,
            enabled=True,
        )

        # Separate L/R: toggle button + one-shot folder button stacked in one toolbar widget
        separateLRWidget = QtWidgets.QWidgetAction(self)
        _slContainer = QtWidgets.QWidget()
        _slContainer.setFixedWidth(_OP_BTN_W)
        _slLayout = QtWidgets.QVBoxLayout(_slContainer)
        _slLayout.setContentsMargins(2, 1, 2, 1)
        _slLayout.setSpacing(1)
        _slBtn = QtWidgets.QToolButton()
        _slBtn.setDefaultAction(separateLR)
        _slBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _slBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        _slFolderBtn = QtWidgets.QPushButton(self.tr("Apply Folder"))
        _slFolderFont = _slFolderBtn.font()
        _slFolderFont.setPointSize(_OP_SUB_PT)
        _slFolderBtn.setFont(_slFolderFont)
        _slFolderBtn.setFixedHeight(_OP_SUB_H)
        _slFolderBtn.clicked.connect(self.separateLRFolderOp)
        _slLayout.addWidget(_slBtn)
        _slLayout.addWidget(_slFolderBtn)
        separateLRWidget.setDefaultWidget(_slContainer)
        #END

        #EDITED AUTO ADVANCE
        autoAdvance = action(
            self.tr("Auto\nAdvance"),
            self.toggleAutoAdvance,
            "T",
            None,
            self.tr("Automatically advance to the next image on a timer"),
            checkable=True,
            enabled=True,
        )

        autoAdvanceWidget = QtWidgets.QWidgetAction(self)
        _aaContainer = QtWidgets.QWidget()
        _aaContainer.setFixedWidth(_OP_BTN_W)
        _aaLayout = QtWidgets.QVBoxLayout(_aaContainer)
        _aaLayout.setContentsMargins(2, 1, 2, 1)
        _aaLayout.setSpacing(1)
        _aaBtn = QtWidgets.QToolButton()
        _aaBtn.setDefaultAction(autoAdvance)
        _aaBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _aaBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        _aaRow = QtWidgets.QHBoxLayout()
        _aaRow.setContentsMargins(0, 0, 0, 0)
        _aaRow.setSpacing(2)
        _aaSecLabel = QtWidgets.QLabel(self.tr("sec:"))
        _aaSecFont = _aaSecLabel.font()
        _aaSecFont.setPointSize(_OP_SUB_PT)
        _aaSecLabel.setFont(_aaSecFont)
        _aaSecLabel.setFixedHeight(_OP_SUB_H)
        self.autoAdvanceSpin = QtWidgets.QDoubleSpinBox()
        self.autoAdvanceSpin.setFont(_aaSecFont)
        self.autoAdvanceSpin.setFixedHeight(_OP_SUB_H)
        self.autoAdvanceSpin.setRange(0.1, 999.0)
        self.autoAdvanceSpin.setSingleStep(0.1)
        self.autoAdvanceSpin.setDecimals(1)
        self.autoAdvanceSpin.setValue(self._config.get("auto_advance_interval", 3.0))
        self.autoAdvanceSpin.valueChanged.connect(self._onAutoAdvanceIntervalChanged)
        _aaRow.addWidget(_aaSecLabel)
        _aaRow.addWidget(self.autoAdvanceSpin)
        _aaLayout.addWidget(_aaBtn)
        _aaLayout.addLayout(_aaRow)
        autoAdvanceWidget.setDefaultWidget(_aaContainer)

        self._auto_advance_timer = QtCore.QTimer(self)
        self._auto_advance_timer.timeout.connect(self.openNextImg)
        #END

        # Generate Mask / Generate Overlay: one-shot folder buttons
        def _makeOneShotWidget(text, tip, slot, withThickness=False):
            widget = QtWidgets.QWidgetAction(self)
            container = QtWidgets.QWidget()
            container.setFixedWidth(_OP_BTN_W)
            lay = QtWidgets.QVBoxLayout(container)
            lay.setContentsMargins(2, 1, 2, 1)
            lay.setSpacing(1)
            btn = QtWidgets.QPushButton(text)
            btn.setToolTip(tip)
            btn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
            btn.clicked.connect(slot)
            lay.addWidget(btn)
            spin = None
            if withThickness:
                row = QtWidgets.QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(2)
                lbl = QtWidgets.QLabel(self.tr("thickness:"))
                f = lbl.font()
                f.setPointSize(_OP_SUB_PT)
                lbl.setFont(f)
                lbl.setFixedHeight(_OP_SUB_H)
                spin = QtWidgets.QDoubleSpinBox()
                spin.setFont(f)
                spin.setFixedHeight(_OP_SUB_H)
                spin.setRange(0.25, 10.0)
                spin.setSingleStep(0.25)
                spin.setDecimals(2)
                spin.setValue(1.0)
                spin.setToolTip(self.tr("Outline thickness in pixels (fractions allowed, e.g. 0.5, 1.5)"))
                row.addWidget(lbl)
                row.addWidget(spin)
                lay.addLayout(row)
                self.overlayHuCheck = QtWidgets.QCheckBox(self.tr("Use HU window"))
                self.overlayHuCheck.setFont(f)
                self.overlayHuCheck.setFixedHeight(_OP_SUB_H)
                self.overlayHuCheck.setToolTip(self.tr(
                    "Draw the overlay on the DICOM re-windowed to your HU window (HU window dialog)\n"
                    "instead of the PNG. If no custom HU window / DICOM folder is set, or an image has\n"
                    "no matching DICOM, the normal image is used."))
                lay.addWidget(self.overlayHuCheck)
            else:
                lay.addSpacing(_OP_SUB_H)
            widget.setDefaultWidget(container)
            return widget, spin

        generateMaskWidget, _ = _makeOneShotWidget(
            self.tr("Generate Mask"),
            self.tr("Create a masks/ folder in the opened folder with a mask for every image"),
            self.generateMasksOp,
        )
        generateOverlayWidget, self.overlayThicknessSpin = _makeOneShotWidget(
            self.tr("Generate Overlay"),
            self.tr("Regenerate masks, then create an overlays/ folder with mask outlines drawn on every image"),
            self.generateOverlayOp,
            withThickness=True,
        )

        # Output path button + label showing where masks/overlays go
        outputPathWidget = QtWidgets.QWidgetAction(self)
        _opContainer = QtWidgets.QWidget()
        _opContainer.setFixedWidth(_OP_BTN_W)
        _opLayout = QtWidgets.QVBoxLayout(_opContainer)
        _opLayout.setContentsMargins(2, 1, 2, 1)
        _opLayout.setSpacing(1)
        _opBtn = QtWidgets.QPushButton(self.tr("Output Path..."))
        _opBtn.setToolTip(self.tr("Choose where masks/ and overlays/ are written"))
        _opBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        _opBtn.clicked.connect(self.chooseMaskOutputPath)
        self.maskOutputLabel = QtWidgets.QLabel()
        _opFont = self.maskOutputLabel.font()
        _opFont.setPointSize(_OP_SUB_PT)
        self.maskOutputLabel.setFont(_opFont)
        self.maskOutputLabel.setFixedHeight(_OP_SUB_H)
        _opLayout.addWidget(_opBtn)
        _opLayout.addWidget(self.maskOutputLabel)
        outputPathWidget.setDefaultWidget(_opContainer)
        self._mask_output_dir = ""

        cleanFolderWidget, _ = _makeOneShotWidget(
            self.tr("Clean Folder"),
            self.tr("Delete the masks/, overlays/ and fixed/ folders labelme made for the open images "
                    "(you pick which ones first)"),
            self.cleanFolderOp,
        )

        # Compare view toggles: Show Mask / Show Overlay beside the main image
        showViewsWidget = QtWidgets.QWidgetAction(self)
        _svContainer = QtWidgets.QWidget()
        _svContainer.setFixedWidth(_OP_BTN_W)
        _svLayout = QtWidgets.QVBoxLayout(_svContainer)
        _svLayout.setContentsMargins(2, 1, 2, 1)
        _svLayout.setSpacing(1)
        self.showMaskBtn = QtWidgets.QPushButton(self.tr("Show Mask"))
        self.showOverlayBtn = QtWidgets.QPushButton(self.tr("Show Overlay"))
        for _b, _tip in (
            (self.showMaskBtn, self.tr("Show masks/<image>_mask.png beside the image, synced")),
            (self.showOverlayBtn, self.tr("Show overlays/<image>.png beside the image, synced")),
        ):
            _b.setCheckable(True)
            _b.setToolTip(_tip)
            _b.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
            _b.toggled.connect(self._updateReferenceViews)
            _svLayout.addWidget(_b)
        showViewsWidget.setDefaultWidget(_svContainer)

        # HU window: Show HU toggle + a small button that opens the HU window dialog
        huWidget = QtWidgets.QWidgetAction(self)
        _huContainer = QtWidgets.QWidget()
        _huContainer.setFixedWidth(_OP_BTN_W)
        _huLayout = QtWidgets.QVBoxLayout(_huContainer)
        _huLayout.setContentsMargins(2, 1, 2, 1)
        _huLayout.setSpacing(1)
        self.showHuBtn = QtWidgets.QPushButton(self.tr("Show HU"))
        self.showHuBtn.setCheckable(True)
        self.showHuBtn.setToolTip(self.tr(
            "Show the image re-windowed to your low / high HU (read from the DICOMs) beside the\n"
            "main view. Polygons are shown and editable there too."))
        self.showHuBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        self.showHuBtn.toggled.connect(self._onShowHuToggled)
        _huFont = QtGui.QFont()
        _huFont.setPointSize(_OP_SUB_PT)
        self.huWindowBtn = QtWidgets.QPushButton()
        self.huWindowBtn.setFont(_huFont)
        self.huWindowBtn.setFixedHeight(_OP_SUB_H)
        self.huWindowBtn.setToolTip(self.tr("Set the HU window, choose or save presets, set the DICOM folder"))
        self.huWindowBtn.clicked.connect(self.openHuWindowDialog)
        _huLayout.addWidget(self.showHuBtn)
        _huLayout.addWidget(self.huWindowBtn)
        _huLayout.addSpacing(_OP_SUB_H)
        self._hu_low, self._hu_high = -500, 1300
        self._hu_offset = 0
        self._hu_presets = []
        self._hu_dialog = None
        self._refreshHuButton()
        huWidget.setDefaultWidget(_huContainer)
        self._hu_dicom_root = ""
        self._hu_timer = QtCore.QTimer(self)
        self._hu_timer.setSingleShot(True)
        self._hu_timer.setInterval(40)
        self._hu_timer.timeout.connect(self._updateHuImage)
        # Fixed JSON pane follows the overlay settings
        self.overlayThicknessSpin.valueChanged.connect(self._refreshFixedView)
        self.overlayHuCheck.toggled.connect(self._refreshFixedView)
        self._fixed_timer = QtCore.QTimer(self)
        self._fixed_timer.setSingleShot(True)
        self._fixed_timer.setInterval(40)
        self._fixed_timer.timeout.connect(self._refreshFixedView)

        # Mirror Snap: run button + small/big label boxes, then Confirm / Reject / Show Fixed
        mirrorSnapWidget = QtWidgets.QWidgetAction(self)
        _msContainer = QtWidgets.QWidget()
        _msContainer.setFixedWidth(_OP_BTN_W)
        _msLayout = QtWidgets.QVBoxLayout(_msContainer)
        _msLayout.setContentsMargins(2, 1, 2, 1)
        _msLayout.setSpacing(1)
        _msBtn = QtWidgets.QPushButton(self.tr("Mirror Snap"))
        _msBtn.setToolTip(self.tr(
            "Opens a window to pick the smaller / bigger label and tolerance.\n"
            "Changed JSONs go to a fixed/ folder for review (Confirm / Reject)."))
        _msBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        _msBtn.clicked.connect(self.mirrorSnapOp)
        _msLayout.addWidget(_msBtn)
        _shBtn = QtWidgets.QPushButton(self.tr("Shrink Polygons"))
        _shBtn.setToolTip(self.tr(
            "Opens a window to set distance, labels and overlap options.\n"
            "Runs on the open files; changed JSONs go to fixed/ for review (Confirm / Reject)."))
        _shBtn.setFixedSize(_OP_BTN_W - 4, _OP_BTN_H)
        _shBtn.clicked.connect(self.shrinkPolygonsOp)
        _msLayout.addWidget(_shBtn)
        mirrorSnapWidget.setDefaultWidget(_msContainer)

        mirrorReviewWidget = QtWidgets.QWidgetAction(self)
        _mrContainer = QtWidgets.QWidget()
        _mrContainer.setFixedWidth(_OP_BTN_W)
        _mrLayout = QtWidgets.QVBoxLayout(_mrContainer)
        _mrLayout.setContentsMargins(2, 1, 2, 1)
        _mrLayout.setSpacing(1)
        _mrRow = QtWidgets.QHBoxLayout()
        _mrRow.setContentsMargins(0, 0, 0, 0)
        _mrRow.setSpacing(2)
        self.mirrorConfirmBtn = QtWidgets.QPushButton(self.tr("Confirm"))
        self.mirrorConfirmBtn.setToolTip(self.tr("Replace the original JSONs with the fixed ones and delete fixed/"))
        self.mirrorRejectBtn = QtWidgets.QPushButton(self.tr("Reject"))
        self.mirrorRejectBtn.setToolTip(self.tr("Delete the fixed/ folder and keep the original JSONs"))
        for _b in (self.mirrorConfirmBtn, self.mirrorRejectBtn):
            _b.setFixedHeight(_OP_BTN_H)
            _b.setEnabled(False)
            _mrRow.addWidget(_b)
        self.mirrorConfirmBtn.clicked.connect(self.mirrorConfirmOp)
        self.mirrorRejectBtn.clicked.connect(self.mirrorRejectOp)
        self.showFixedBtn = QtWidgets.QPushButton(self.tr("Show Fixed"))
        self.showFixedBtn.setCheckable(True)
        self.showFixedBtn.setToolTip(self.tr("Show the fixed JSON polygons beside the image, synced"))
        self.showFixedBtn.setFixedHeight(_OP_BTN_H)
        self.showFixedBtn.setEnabled(False)
        self.showFixedBtn.toggled.connect(self._updateReferenceViews)
        _mrLayout.addLayout(_mrRow)
        _mrLayout.addWidget(self.showFixedBtn)
        mirrorReviewWidget.setDefaultWidget(_mrContainer)
        self._mirror_pending = {}
        self._mirror_fixed_dirs = set()

        # Group zoom controls into a list for easier toggling.
        zoomActions = (
            self.zoomWidget,
            zoomIn,
            zoomOut,
            zoomOrg,
            fitWindow,
            fitWidth,
        )
        self.zoomMode = self.FIT_WINDOW
        fitWindow.setChecked(Qt.Checked)  # type: ignore[attr-defined]
        self.scalers = {
            self.FIT_WINDOW: self.scaleFitWindow,
            self.FIT_WIDTH: self.scaleFitWidth,
            # Set to one to scale to 100% when loading files.
            self.MANUAL_ZOOM: lambda: 1,
        }

        edit = action(
            self.tr("&Edit Label"),
            self._edit_label,
            shortcuts["edit_label"],
            "edit",
            self.tr("Modify the label of the selected polygon"),
            enabled=False,
        )

        fill_drawing = action(
            self.tr("Fill Drawing Polygon"),
            self.canvas.setFillDrawing,
            None,
            "color",
            self.tr("Fill polygon while drawing"),
            checkable=True,
            enabled=True,
        )

        #EDITED FLIPPING
        flip_polygon_horizontal = action(
            self.tr("&Flip Polygon Horizontally"),
            self.flipPolygonHorizontal,
            "Ctrl+Shift+H",   # you can also add to shortcuts[] if you prefer
            "flip_horizontal",
            self.tr("Flip the selected polygon horizontally across the image"),
        )

        flip_polygon_vertical = action(
            self.tr("&Flip Polygon Vertically"),
            self.flipPolygonVertical,
            "Ctrl+Shift+V",
            "flip_vertical",
            self.tr("Flip the selected polygon vertically across the image"),
        )
        #END

        if self._config["canvas"]["fill_drawing"]:
            fill_drawing.trigger()

        # Label list context menu.
        labelMenu = QtWidgets.QMenu()
        utils.addActions(labelMenu, (edit, delete))
        self.labelList.setContextMenuPolicy(Qt.CustomContextMenu)  # type: ignore[attr-defined]
        self.labelList.customContextMenuRequested.connect(self.popLabelListMenu)

        # Store actions for further handling.
        self.actions = utils.struct(  # type: ignore[assignment,method-assign]
            saveAuto=saveAuto,
            saveWithImageData=saveWithImageData,
            changeOutputDir=changeOutputDir,
            save=save,
            saveAs=saveAs,
            open=open_,
            close=close,
            deleteFile=deleteFile,
            toggleKeepPrevMode=toggle_keep_prev_mode,
            delete=delete,
            edit=edit,
            duplicate=duplicate,
            copy=copy,
            paste=paste,
            undoLastPoint=undoLastPoint,
            undo=undo,
            redoLastPoint=redoLastPoint,
            redoShape=redoShape,
            removePoint=removePoint,
            createMode=createMode,
            editMode=editMode,
            createRectangleMode=createRectangleMode,
            createCircleMode=createCircleMode,
            createLineMode=createLineMode,
            createPointMode=createPointMode,
            createLineStripMode=createLineStripMode,
            createAiPolygonMode=createAiPolygonMode,
            createAiMaskMode=createAiMaskMode,
            createPixelPaintMode=createPixelPaintMode,
            zoom=zoom,
            zoomIn=zoomIn,
            zoomOut=zoomOut,
            zoomOrg=zoomOrg,
            keepPrevScale=keepPrevScale,
            fitWindow=fitWindow,
            fitWidth=fitWidth,
            brightnessContrast=brightnessContrast,
            keepPrevBrightness=keepPrevBrightness,
            pixelGrid=pixelGrid,
            hideAnnotations=hideAnnotations,
            keepHiddenLabels=keepHiddenLabels,
            deletePolygon=deletePolygon,
            deletePolygonMulti=deletePolygonMulti,
            replaceLabel=replaceLabel,
            autoDeleteWidget=autoDeleteWidget,
            replaceLabelWidget=replaceLabelWidget,
            replacePolygonWidget=replacePolygonWidget,
            separateLRWidget=separateLRWidget,
            replacePolygon=replacePolygon,
            separateLR=separateLR,
            autoAdvance=autoAdvance,
            autoAdvanceWidget=autoAdvanceWidget,
            generateMaskWidget=generateMaskWidget,
            generateOverlayWidget=generateOverlayWidget,
            zoomActions=zoomActions,
            openNextImg=openNextImg,
            openPrevImg=openPrevImg,
            fileMenuActions=(open_, opendir, save, saveAs, close, quit),
            tool=(),
            # XXX: need to add some actions here to activate the shortcut
            editMenu=(
                edit,
                duplicate,
                copy,
                paste,
                delete,
                None,
                undo,
                undoLastPoint,
                #EDITED REDO
                None,
                redoShape,
                redoLastPoint,
                #END
                None,
                removePoint,
            ),
            # menu shown at right click
            menu=(
                createMode,
                createRectangleMode,
                createCircleMode,
                createLineMode,
                createPointMode,
                createLineStripMode,
                createAiPolygonMode,
                createAiMaskMode,
                createPixelPaintMode,
                editMode,
                edit,
                duplicate,
                copy,
                paste,
                delete,
                undo,
                undoLastPoint,
                removePoint,
            ),
            onLoadActive=(
                close,
                createMode,
                createRectangleMode,
                createCircleMode,
                createLineMode,
                createPointMode,
                createLineStripMode,
                createAiPolygonMode,
                createAiMaskMode,
                createPixelPaintMode,
                editMode,
                brightnessContrast,
            ),
            onShapesPresent=(saveAs, hideAll, showAll, toggleAll),
        )

        self.canvas.vertexSelected.connect(self.actions.removePoint.setEnabled)  # type: ignore[attr-defined]

        # Space works as Enter in every labelme window (finish polygon, Pixel Paint,
        # OK in dialogs). Text boxes, buttons/checkboxes and Remove Selected Point
        # (Space in ~/.labelmerc, Edit mode over a point) keep their own Space.
        self._spaceFilter = SpaceAsEnterFilter(self, keep=self._spaceKeepsShortcut)
        QtWidgets.QApplication.instance().installEventFilter(self._spaceFilter)

        self.menus = utils.struct(
            file=self.menu(self.tr("&File")),
            edit=self.menu(self.tr("&Edit")),
            view=self.menu(self.tr("&View")),
            help=self.menu(self.tr("&Help")),
            recentFiles=QtWidgets.QMenu(self.tr("Open &Recent")),
            labelList=labelMenu,
        )

        utils.addActions(
            self.menus.file,  # type: ignore[attr-defined]
            (
                open_,
                openNextImg,
                openPrevImg,
                opendir,
                self.menus.recentFiles,  # type: ignore[attr-defined]
                save,
                saveAs,
                saveAuto,
                changeOutputDir,
                saveWithImageData,
                close,
                deleteFile,
                None,
                quit,
            ),
        )
        utils.addActions(self.menus.help, (help,))  # type: ignore[attr-defined]
        #EDITED DARK MODE
        darkMode = action(
            self.tr("Dark Mode"),
            self.toggleDarkMode,
            None,
            None,
            self.tr("Toggle dark/light mode"),
            checkable=True,
            checked=True,
            enabled=True,
        )
        #END
        utils.addActions(
            self.menus.view,  # type: ignore[attr-defined]
            (
                darkMode,
                None,
                self.flag_dock.toggleViewAction(),
                self.label_dock.toggleViewAction(),
                self.shape_dock.toggleViewAction(),
                self.file_dock.toggleViewAction(),
                None,
                fill_drawing,
                None,
                hideAll,
                showAll,
                toggleAll,
                None,
                zoomIn,
                zoomOut,
                zoomOrg,
                keepPrevScale,
                None,
                fitWindow,
                fitWidth,
                None,
                #EDITED FLIPPING
                flip_polygon_horizontal,
                flip_polygon_vertical,
                None,
                #END
                #EDITED GHOST FLIP
                flip_horizontal,
                flip_vertical,
                None,
                showOriginal,
                None,
                #end
                #EDITED ANNOTATION FOLLOW MOUSE
                annotationFollowMouse,
                None,
                #END
                #EDITED SELECTED SHAPE PRIORITY
                selectedShapePriority,
                None,
                #END
                brightnessContrast,
                keepPrevBrightness,
                toggle_keep_prev_mode,
                None,
                #EDITED PIXEL GRID
                pixelGrid,
                #END
                #EDITED HIDE ANNOTATIONS
                hideAnnotations,
                #END
                #EDITED KEEP HIDDEN LABELS
                keepHiddenLabels,
                assignColors,
                #END
                #EDITED ANNOTATION OPS
                None,
                separateLR,
                #END
            ),
        )

        self.menus.file.aboutToShow.connect(self.updateFileMenu)  # type: ignore[attr-defined]

        # Custom context menu for the canvas widget:
        utils.addActions(self.canvas.menus[0], self.actions.menu)  # type: ignore[attr-defined]
        utils.addActions(
            self.canvas.menus[1],
            (
                action("&Copy here", self.copyShape),
                action("&Move here", self.moveShape),
            ),
        )

        selectAiModel = QtWidgets.QWidgetAction(self)
        selectAiModel.setDefaultWidget(QtWidgets.QWidget())
        selectAiModel.defaultWidget().setLayout(QtWidgets.QVBoxLayout())  # type: ignore[union-attr]
        #
        selectAiModelLabel = QtWidgets.QLabel(self.tr("AI Mask Model"))
        selectAiModelLabel.setAlignment(QtCore.Qt.AlignCenter)  # type: ignore[attr-defined]
        selectAiModel.defaultWidget().layout().addWidget(selectAiModelLabel)  # type: ignore[union-attr]
        #
        self._selectAiModelComboBox = QtWidgets.QComboBox()
        selectAiModel.defaultWidget().layout().addWidget(self._selectAiModelComboBox)  # type: ignore[union-attr]
        MODEL_NAMES: list[tuple[str, str]] = [
            ("efficientsam:10m", "EfficientSam (speed)"),
            ("efficientsam:latest", "EfficientSam (accuracy)"),
            ("sam:100m", "SegmentAnything (speed)"),
            ("sam:300m", "SegmentAnything (balanced)"),
            ("sam:latest", "SegmentAnything (accuracy)"),
            ("sam2:small", "Sam2 (speed)"),
            ("sam2:latest", "Sam2 (balanced)"),
            ("sam2:large", "Sam2 (accuracy)"),
        ]
        for model_name, model_ui_name in MODEL_NAMES:
            self._selectAiModelComboBox.addItem(model_ui_name, userData=model_name)
        model_ui_names: list[str] = [model_ui_name for _, model_ui_name in MODEL_NAMES]
        if self._config["ai"]["default"] in model_ui_names:
            model_index = model_ui_names.index(self._config["ai"]["default"])
        else:
            logger.warning(
                "Default AI model is not found: %r",
                self._config["ai"]["default"],
            )
            model_index = 0
        self._selectAiModelComboBox.currentIndexChanged.connect(
            lambda index: self.canvas.set_ai_model_name(
                model_name=self._selectAiModelComboBox.itemData(index)
            )
        )
        self._selectAiModelComboBox.setCurrentIndex(model_index)

        self._ai_prompt_widget: AiPromptWidget = AiPromptWidget(
            on_submit=self._submit_ai_prompt, parent=self
        )
        ai_prompt_action = QtWidgets.QWidgetAction(self)
        ai_prompt_action.setDefaultWidget(self._ai_prompt_widget)

        # Keep Scale / Keep Annotation — single-button widgets matching the
        # annotation-op style (same fixed width, ToolButtonTextOnly, full height).
        _keep_btn_h = _OP_BTN_H + _OP_SUB_H + 1  # matches combined-widget total height

        keepScaleWidget = QtWidgets.QWidgetAction(self)
        _ksContainer = QtWidgets.QWidget()
        _ksContainer.setFixedWidth(_OP_BTN_W)
        _ksLayout = QtWidgets.QVBoxLayout(_ksContainer)
        _ksLayout.setContentsMargins(2, 1, 2, 1)
        _ksBtn = QtWidgets.QToolButton()
        _ksBtn.setDefaultAction(keepPrevScale)
        _ksBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _ksBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _ksLayout.addWidget(_ksBtn)
        keepScaleWidget.setDefaultWidget(_ksContainer)

        keepAnnotationWidget = QtWidgets.QWidgetAction(self)
        _kaContainer = QtWidgets.QWidget()
        _kaContainer.setFixedWidth(_OP_BTN_W)
        _kaLayout = QtWidgets.QVBoxLayout(_kaContainer)
        _kaLayout.setContentsMargins(2, 1, 2, 1)
        _kaBtn = QtWidgets.QToolButton()
        _kaBtn.setDefaultAction(toggle_keep_prev_mode)
        _kaBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _kaBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _kaLayout.addWidget(_kaBtn)
        keepAnnotationWidget.setDefaultWidget(_kaContainer)

        keepBrightnessWidget = QtWidgets.QWidgetAction(self)
        _kbContainer = QtWidgets.QWidget()
        _kbContainer.setFixedWidth(_OP_BTN_W)
        _kbLayout = QtWidgets.QVBoxLayout(_kbContainer)
        _kbLayout.setContentsMargins(2, 1, 2, 1)
        _kbBtn = QtWidgets.QToolButton()
        _kbBtn.setDefaultAction(keepPrevBrightness)
        _kbBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _kbBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _kbLayout.addWidget(_kbBtn)
        keepBrightnessWidget.setDefaultWidget(_kbContainer)

        #EDITED ANNOTATION FOLLOW MOUSE
        followMouseWidget = QtWidgets.QWidgetAction(self)
        _fmContainer = QtWidgets.QWidget()
        _fmContainer.setFixedWidth(_OP_BTN_W)
        _fmLayout = QtWidgets.QVBoxLayout(_fmContainer)
        _fmLayout.setContentsMargins(2, 1, 2, 1)
        _fmBtn = QtWidgets.QToolButton()
        _fmBtn.setDefaultAction(annotationFollowMouse)
        _fmBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _fmBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _fmLayout.addWidget(_fmBtn)
        followMouseWidget.setDefaultWidget(_fmContainer)
        #END

        #EDITED KEEP HIDDEN LABELS
        keepHiddenWidget = QtWidgets.QWidgetAction(self)
        _khContainer = QtWidgets.QWidget()
        _khContainer.setFixedWidth(_OP_BTN_W)
        _khLayout = QtWidgets.QVBoxLayout(_khContainer)
        _khLayout.setContentsMargins(2, 1, 2, 1)
        _khBtn = QtWidgets.QToolButton()
        _khBtn.setDefaultAction(keepHiddenLabels)
        _khBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _khBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _khLayout.addWidget(_khBtn)
        keepHiddenWidget.setDefaultWidget(_khContainer)
        #END

        # Label Colours: opens the Assign label colours window (main toolbar, next to Keep Hidden)
        assignColorsWidget = QtWidgets.QWidgetAction(self)
        _acContainer = QtWidgets.QWidget()
        _acContainer.setFixedWidth(_OP_BTN_W)
        _acLayout = QtWidgets.QVBoxLayout(_acContainer)
        _acLayout.setContentsMargins(2, 1, 2, 1)
        _acBtn = QtWidgets.QToolButton()
        _acBtn.setDefaultAction(assignColors)
        _acBtn.setText(self.tr("Label\nColours"))
        _acBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _acBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _acLayout.addWidget(_acBtn)
        assignColorsWidget.setDefaultWidget(_acContainer)

        #EDITED SELECTED SHAPE PRIORITY
        selectedShapePriorityWidget = QtWidgets.QWidgetAction(self)
        _spContainer = QtWidgets.QWidget()
        _spContainer.setFixedWidth(_OP_BTN_W)
        _spLayout = QtWidgets.QVBoxLayout(_spContainer)
        _spLayout.setContentsMargins(2, 1, 2, 1)
        _spBtn = QtWidgets.QToolButton()
        _spBtn.setDefaultAction(selectedShapePriority)
        _spBtn.setToolButtonStyle(Qt.ToolButtonTextOnly)  # type: ignore[attr-defined]
        _spBtn.setFixedSize(_OP_BTN_W - 4, _keep_btn_h)
        _spLayout.addWidget(_spBtn)
        selectedShapePriorityWidget.setDefaultWidget(_spContainer)
        #END

        self.tools = self.toolbar("Tools")
        # Second toolbar row: annotation ops + Generate Mask / Generate Overlay (row 1 overflows)
        self.maskTools = self.toolbar("Mask Tools", [
            autoDeleteWidget,
            replaceLabelWidget,
            replacePolygonWidget,
            separateLRWidget,
            None,
            generateMaskWidget,
            generateOverlayWidget,
            outputPathWidget,
            cleanFolderWidget,
            None,
            showViewsWidget,
            huWidget,
            None,
            mirrorSnapWidget,
            mirrorReviewWidget,
        ])
        self.actions.tool = (  # type: ignore[attr-defined]
            open_,
            opendir,
            deleteFile,
            None,
            createMode,
            editMode,
            createPixelPaintMode,
            delete,
            brightnessContrast,
            None,
            lasso,
            None,
            keepScaleWidget,
            keepAnnotationWidget,
            keepBrightnessWidget,
            followMouseWidget,
            keepHiddenWidget,
            assignColorsWidget,
            None,
            autoAdvanceWidget,
            None,
            zoom,
        )

        self.statusBar().showMessage(str(self.tr("%s started.")) % __appname__)  # type: ignore[union-attr]
        self.statusBar().show()  # type: ignore[union-attr]

        if output_file is not None and self._config["auto_save"]:
            logger.warning(
                "If `auto_save` argument is True, `output_file` argument "
                "is ignored and output filename is automatically "
                "set as IMAGE_BASENAME.json."
            )
        self.output_file = output_file
        self.output_dir = output_dir

        # Application state.
        self.image = QtGui.QImage()
        self.imagePath = None
        self.recentFiles = []  # type: ignore[var-annotated]
        self.maxRecent = 7
        self.otherData = None
        self.zoom_level = 100
        self.fit_window = False
        self.zoom_values = {}  # key=filename, value=(zoom_mode, zoom_value)
        self.brightnessContrast_values = {}
        self.scroll_values = {  # type: ignore[var-annotated]
            Qt.Horizontal: {},  # type: ignore[attr-defined]
            Qt.Vertical: {},  # type: ignore[attr-defined]
        }  # key=filename, value=scroll_value

        if filename is not None and osp.isdir(filename):
            self.importDirImages(filename, load=False)
        else:
            self.filename = filename

        if config["file_search"]:
            self.fileSearch.setText(config["file_search"])
            self.fileSearchChanged()

        # XXX: Could be completely declarative.
        # Restore application settings.
        self.settings = QtCore.QSettings("labelme", "labelme")
        # output path is per-session: always start from the default, drop any value saved by older builds
        self.settings.remove("mask/output_dir")
        self._mask_output_dir = ""
        self._refreshMaskOutputLabel()
        # DICOM folder, HU window and slice offset are per-session: always start from the
        # defaults and drop values saved by older builds. Presets are kept.
        for _key in ("hu/dicom_root", "hu/low", "hu/high", "hu/offset"):
            self.settings.remove(_key)
        self._hu_dicom_root = ""
        self._hu_low, self._hu_high, self._hu_offset = -500, 1300, 0
        try:  # user-assigned label colours persist between sessions
            self._label_colors = {
                str(k): tuple(int(x) for x in v)
                for k, v in json.loads(self.settings.value("labels/colors", "{}") or "{}").items()
            }
        except (ValueError, TypeError):
            self._label_colors = {}
        label_colors.set_overrides(self._label_colors)
        try:
            self._hu_presets = [
                {"name": str(p["name"]), "low": int(p["low"]), "high": int(p["high"])}
                for p in json.loads(self.settings.value("hu/presets", "[]") or "[]")
            ]
        except (ValueError, TypeError, KeyError):
            self._hu_presets = []
        self._refreshHuButton()
        try:  # pane order (Image / HU / Mask / Overlay / Fixed JSON) persists between sessions
            self.viewSplitter.setOrder(json.loads(self.settings.value("view/pane_order", "[]") or "[]"))
        except (ValueError, TypeError):
            pass
        self.recentFiles = self.settings.value("recentFiles", []) or []
        size = self.settings.value("window/size", QtCore.QSize(600, 500))
        position = self.settings.value("window/position", QtCore.QPoint(0, 0))
        state = self.settings.value("window/state", QtCore.QByteArray())
        self.resize(size)
        self.move(position)
        # or simply:
        # self.restoreGeometry(settings['window/geometry']
        self.restoreState(state)
        # saved window state predates the Mask Tools toolbar: force it onto its own row
        self.addToolBar(Qt.TopToolBarArea, self.maskTools)  # type: ignore[attr-defined]
        if not self.toolBarBreak(self.maskTools):
            self.insertToolBarBreak(self.maskTools)
        self.maskTools.show()

        # Populate the File menu dynamically.
        self.updateFileMenu()
        # Since loading the file may take some time,
        # make sure it runs in the background.
        if self.filename is not None:
            self.queueEvent(functools.partial(self.loadFile, self.filename))

        # Callbacks:
        self.zoomWidget.valueChanged.connect(self.paintCanvas)

        self.populateModeActions()

        # self.firstStart = True
        # if self.firstStart:
        #    QWhatsThis.enterWhatsThisMode()

    def menu(self, title, actions=None):
        menu = self.menuBar().addMenu(title)  # type: ignore[union-attr]
        if actions:
            utils.addActions(menu, actions)
        return menu

    def toolbar(self, title, actions=None):
        toolbar = ToolBar(title)
        toolbar.setObjectName("%sToolBar" % title)
        # toolbar.setOrientation(Qt.Vertical)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)  # type: ignore[attr-defined]
        if actions:
            utils.addActions(toolbar, actions)
        self.addToolBar(Qt.TopToolBarArea, toolbar)  # type: ignore[attr-defined]
        return toolbar

    # Support Functions

    def noShapes(self):
        return not len(self.labelList)

    def populateModeActions(self):
        tool, menu = self.actions.tool, self.actions.menu  # type: ignore[attr-defined]
        self.tools.clear()
        utils.addActions(self.tools, tool)
        self.canvas.menus[0].clear()
        utils.addActions(self.canvas.menus[0], menu)
        self.menus.edit.clear()  # type: ignore[attr-defined]
        actions = (
            self.actions.createMode,  # type: ignore[attr-defined]
            self.actions.createRectangleMode,  # type: ignore[attr-defined]
            self.actions.createCircleMode,  # type: ignore[attr-defined]
            self.actions.createLineMode,  # type: ignore[attr-defined]
            self.actions.createPointMode,  # type: ignore[attr-defined]
            self.actions.createLineStripMode,  # type: ignore[attr-defined]
            self.actions.createAiPolygonMode,  # type: ignore[attr-defined]
            self.actions.createAiMaskMode,  # type: ignore[attr-defined]
            self.actions.editMode,  # type: ignore[attr-defined]
        )
        utils.addActions(self.menus.edit, actions + self.actions.editMenu)  # type: ignore[attr-defined]

    def setDirty(self):
        # Even if we autosave the file, we keep the ability to undo
        self.actions.undo.setEnabled(self.canvas.isShapeRestorable())  # type: ignore[attr-defined]

        if self._config["auto_save"] or self.actions.saveAuto.isChecked():  # type: ignore[attr-defined]
            label_file = osp.splitext(self.imagePath)[0] + ".json"  # type: ignore[arg-type]
            if self.output_dir:
                label_file_without_path = osp.basename(label_file)
                label_file = osp.join(self.output_dir, label_file_without_path)
            self.saveLabels(label_file)
            return
        self.dirty = True
        self.actions.save.setEnabled(True)  # type: ignore[attr-defined]
        title = __appname__
        if self.filename is not None:
            title = "{} - {}*".format(title, self.filename)
        self.setWindowTitle(title)

    def setClean(self):
        self.dirty = False
        self.actions.save.setEnabled(False)  # type: ignore[attr-defined]
        self.actions.createMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createRectangleMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createCircleMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createLineMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createPointMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createLineStripMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createAiPolygonMode.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.createAiMaskMode.setEnabled(True)  # type: ignore[attr-defined]
        title = __appname__
        if self.filename is not None:
            title = "{} - {}".format(title, self.filename)
        self.setWindowTitle(title)

        if self.hasLabelFile():
            self.actions.deleteFile.setEnabled(True)  # type: ignore[attr-defined]
        else:
            self.actions.deleteFile.setEnabled(False)  # type: ignore[attr-defined]

    def toggleActions(self, value=True):
        """Enable/Disable widgets which depend on an opened image."""
        for z in self.actions.zoomActions:  # type: ignore[attr-defined]
            z.setEnabled(value)
        for action in self.actions.onLoadActive:  # type: ignore[attr-defined]
            action.setEnabled(value)

    def queueEvent(self, function):
        QtCore.QTimer.singleShot(0, function)

    def status(self, message, delay=5000):
        self.statusBar().showMessage(message, delay)  # type: ignore[union-attr]

    def _submit_ai_prompt(self, _) -> None:
        texts = self._ai_prompt_widget.get_text_prompt().split(",")
        boxes, scores, labels = bbox_from_text.get_bboxes_from_texts(
            model="yoloworld",
            image=utils.img_qt_to_arr(self.image)[:, :, :3],
            texts=texts,
        )

        for shape in self.canvas.shapes:
            if shape.shape_type != "rectangle" or shape.label not in texts:
                continue
            box = np.array(
                [
                    shape.points[0].x(),
                    shape.points[0].y(),
                    shape.points[1].x(),
                    shape.points[1].y(),
                ],
                dtype=np.float32,
            )
            boxes = np.r_[boxes, [box]]
            scores = np.r_[scores, [1.01]]
            labels = np.r_[labels, [texts.index(shape.label)]]

        boxes, scores, labels = bbox_from_text.nms_bboxes(
            boxes=boxes,
            scores=scores,
            labels=labels,
            iou_threshold=self._ai_prompt_widget.get_iou_threshold(),
            score_threshold=self._ai_prompt_widget.get_score_threshold(),
            max_num_detections=100,
        )

        keep = scores != 1.01
        boxes = boxes[keep]
        scores = scores[keep]
        labels = labels[keep]

        shape_dicts: list[dict] = bbox_from_text.get_shapes_from_bboxes(
            boxes=boxes,
            scores=scores,
            labels=labels,
            texts=texts,
        )

        shapes: list[Shape] = []
        for shape_dict in shape_dicts:
            shape = Shape(
                label=shape_dict["label"],
                shape_type=shape_dict["shape_type"],
                description=shape_dict["description"],
            )
            for point in shape_dict["points"]:
                shape.addPoint(QtCore.QPointF(*point))
            shapes.append(shape)

        self.canvas.storeShapes()
        self.loadShapes(shapes, replace=False)
        self.setDirty()

    def resetState(self):
        self.labelList.clear()
        self.filename = None
        self.imagePath = None
        self.imageData = None
        self.labelFile = None
        self.otherData = None
        self.canvas.resetState()

    def currentItem(self):
        items = self.labelList.selectedItems()
        if items:
            return items[0]
        return None

    def addRecentFile(self, filename):
        if filename in self.recentFiles:
            self.recentFiles.remove(filename)
        elif len(self.recentFiles) >= self.maxRecent:
            self.recentFiles.pop()
        self.recentFiles.insert(0, filename)

    # Callbacks

    #EDITED REDO
    def undoShapeEdit(self):
        if not self.canvas.isShapeRestorable():
            return
        self.canvas.restoreShape()
        # Rebuild the label list directly — do NOT call loadShapes() here because
        # that would trigger canvas.loadShapes() → storeShapes(), which pushes the
        # restored state back onto shapesBackups and creates an infinite undo loop.
        self.labelList.clear()
        self._noSelectionSlot = True
        for shape in self.canvas.shapes:
            self.addLabel(shape)
        self.labelList.clearSelection()
        self._noSelectionSlot = False
        self.canvas.update()
        self.actions.undo.setEnabled(self.canvas.isShapeRestorable())
        self.actions.redoShape.setEnabled(bool(self.canvas.shapeRedoStack))

    def redoShapeEdit(self):
        if not self.canvas.shapeRedoStack:
            return
        next_state = self.canvas.shapeRedoStack.pop()
        # Push the redone state onto the undo stack so it can be undone again.
        self.canvas.shapesBackups.append([s.copy() for s in next_state])
        self.canvas.shapes = [s.copy() for s in next_state]
        self.canvas.selectedShapes = []
        # Rebuild label list directly — same reason as undoShapeEdit.
        self.labelList.clear()
        self._noSelectionSlot = True
        for shape in self.canvas.shapes:
            self.addLabel(shape)
        self.labelList.clearSelection()
        self._noSelectionSlot = False
        self.canvas.update()
        self.actions.undo.setEnabled(self.canvas.isShapeRestorable())
        self.actions.redoShape.setEnabled(bool(self.canvas.shapeRedoStack))
    #END

    # def undoShapeEdit(self):
    #     self.canvas.restoreShape()
    #     self.labelList.clear()
    #     if self.canvas.shapes is None:
    #         self.canvas.shapes = ""
    #     self.loadShapes(self.canvas.shapes)
    #     self.actions.undo.setEnabled(self.canvas.isShapeRestorable())
    #     self.actions.redo.setEnabled(bool(self.canvas.shapeRedoStack))

    # def redoShapeEdit(self):
    #     self.canvas.redoShape()
    #     self.labelList.clear()
    #     if self.canvas.shapes is None:
    #         self.canvas.shapes = ""
    #     self.loadShapes(self.canvas.shapes)
    #     self.actions.undo.setEnabled(self.canvas.isShapeRestorable())
    #     self.actions.redo.setEnabled(bool(self.canvas.shapeRedoStack))

    #EDITED FLIPPING
    def flipPolygonHorizontal(self):
        if not self.canvas.selectedShapes:
            return

        #EDITED REDO
        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        #END

        for shape in self.canvas.selectedShapes:
            xs = [p.x() for p in shape.points]
            cx = (min(xs) + max(xs)) / 2.0
            shape.points = [QtCore.QPointF(2 * cx - p.x(), p.y()) for p in shape.points]

        self.canvas.update()
        self.setDirty()


    def flipPolygonVertical(self):
        if not self.canvas.selectedShapes:
            return

        #EDITED REDO
        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        #END

        for shape in self.canvas.selectedShapes:
            ys = [p.y() for p in shape.points]
            cy = (min(ys) + max(ys)) / 2.0
            shape.points = [QtCore.QPointF(p.x(), 2 * cy - p.y()) for p in shape.points]

        self.canvas.update()
        self.setDirty()
    #END

    #EDITED GHSOT FLIP
    def toggleFlipHorizontal(self, checked=None):
        if checked is None:
            checked = not getattr(self.canvas, "flip_horizontal", False)
        self.canvas.flip_horizontal = checked
        self._syncReferenceViews()
        h_bar = self.scrollBars[Qt.Horizontal]  # type: ignore[attr-defined]
        self.setScroll(Qt.Horizontal, h_bar.maximum() - h_bar.value())  # type: ignore[attr-defined]
        self.canvas.update()

    def toggleFlipVertical(self, checked=None):
        if checked is None:
            checked = not getattr(self.canvas, "flip_vertical", False)
        self.canvas.flip_vertical = checked
        self._syncReferenceViews()
        v_bar = self.scrollBars[Qt.Vertical]  # type: ignore[attr-defined]
        self.setScroll(Qt.Vertical, v_bar.maximum() - v_bar.value())  # type: ignore[attr-defined]
        self.canvas.update()
    #END

    #EDITED ANNOTATION FOLLOW MOUSE
    def toggleAnnotationFollowMouse(self, checked):
        self.canvas.annotation_follow_mouse = checked
        if not checked:
            self.canvas.storeShapes()
    #END

    #EDITED SELECTED SHAPE PRIORITY
    def toggleSelectedShapePriority(self, checked):
        self.canvas.selected_shape_priority = checked
    #END

    #EDITED SHOW OG
    def toggleShowOriginal(self, checked):
        self.canvas.show_original = checked
        if getattr(self.canvas, "flip_horizontal", False):
            h_bar = self.scrollBars[Qt.Horizontal]  # type: ignore[attr-defined]
            self.setScroll(Qt.Horizontal, h_bar.maximum() - h_bar.value())  # type: ignore[attr-defined]
        if getattr(self.canvas, "flip_vertical", False):
            v_bar = self.scrollBars[Qt.Vertical]  # type: ignore[attr-defined]
            self.setScroll(Qt.Vertical, v_bar.maximum() - v_bar.value())  # type: ignore[attr-defined]
        self.canvas.update()
    #END

    #EDITED AUTO ADVANCE
    def toggleAutoAdvance(self, checked):
        if checked:
            interval_ms = int(self.autoAdvanceSpin.value() * 1000)
            self._auto_advance_timer.start(interval_ms)
        else:
            self._auto_advance_timer.stop()

    def _onAutoAdvanceIntervalChanged(self, value):
        self._config["auto_advance_interval"] = value
        if self._auto_advance_timer.isActive():
            self._auto_advance_timer.start(int(value * 1000))
    #END

    #EDITED PIXEL GRID
    def togglePixelGrid(self, checked):
        self.canvas.show_pixel_grid = checked
        self.canvas.update()
    #END

    #EDITED HIDE ANNOTATIONS
    def toggleHideAnnotations(self, checked):
        self._hide_annotations = checked
        self.togglePolygons(not checked)
        if not checked:
            self._applyHiddenLabels()
    #END

    #EDITED KEEP HIDDEN LABELS
    # self._hidden_labels = labels the user locked as hidden in the Keep Hidden window.
    # They stay hidden on every image and Show / Hide / Toggle Polygons (and G) never show
    # them; only unticking them in the window (or ticking them in Polygon Labels) does.
    def _keepHiddenLabelsOn(self):
        return bool(self._hidden_labels)

    def _setLabelChecked(self, label, checked):
        # Programmatic check-state change for every item with this label;
        # the sync flag stops labelItemChanged from recording it.
        state = Qt.Checked if checked else Qt.Unchecked  # type: ignore[attr-defined]
        self._syncing_label_visibility = True
        try:
            for item in self.labelList:
                if item.shape().label == label and item.checkState() != state:
                    item.setCheckState(state)
        finally:
            self._syncing_label_visibility = False

    def _applyHiddenLabels(self):
        if not self._keepHiddenLabelsOn() or self._hide_annotations:
            return
        for label in self._hidden_labels:
            self._setLabelChecked(label, False)

    def _togglePolygonsFromUser(self, value):
        # Hide/Show/Toggle Polygons actions. togglePolygons skips locked labels.
        self.togglePolygons(value)

    def _knownLabels(self):
        labels = {item.shape().label for item in self.labelList}
        for i in range(self.uniqLabelList.count()):
            text = self.uniqLabelList.item(i).data(Qt.UserRole)  # type: ignore[attr-defined]
            if text:
                labels.add(str(text))
        return labels

    def openKeepHiddenDialog(self, *_):
        """Modeless window: tick a label to hide it everywhere, untick to show it."""
        if getattr(self, "_keep_hidden_dialog", None) is None:
            dlg = KeepHiddenDialog(self._knownLabels(), self._hidden_labels, self)
            dlg.hiddenChanged.connect(self._setHiddenLabels)
            self._keep_hidden_dialog = dlg
        else:
            self._keep_hidden_dialog.setLabels(self._knownLabels(), self._hidden_labels)
        self._keep_hidden_dialog.show()
        self._keep_hidden_dialog.raise_()
        self._keep_hidden_dialog.activateWindow()
        self._refreshKeepHiddenButton()

    def _setHiddenLabels(self, labels):
        new = set(labels)
        old = self._hidden_labels
        self._hidden_labels = new
        for label in new - old:
            self._setLabelChecked(label, False)
        if not self._hide_annotations:
            for label in old - new:
                self._setLabelChecked(label, True)
        self._refreshKeepHiddenButton()

    def _refreshKeepHiddenButton(self):
        """Button looks pressed while any label is locked hidden."""
        act = self.actions.keepHiddenLabels  # type: ignore[attr-defined]
        act.setChecked(bool(self._hidden_labels))
        act.setText(self.tr("Keep\nHidden") + ("" if not self._hidden_labels else " (%d)" % len(self._hidden_labels)))
    #END

    #EDITED DARK MODE
    def toggleDarkMode(self, checked):
        app = QtWidgets.QApplication.instance()
        if checked:
            app.setStyle("Fusion")
            p = QtGui.QPalette()
            _window      = QtGui.QColor(45,  45,  45)
            _base        = QtGui.QColor(28,  28,  28)
            _alt_base    = QtGui.QColor(38,  38,  38)
            _button      = QtGui.QColor(55,  55,  55)
            _text        = QtGui.QColor(220, 220, 220)
            _bright_text = QtGui.QColor(255, 255, 255)
            _disabled    = QtGui.QColor(110, 110, 110)
            _highlight   = QtGui.QColor(42,  130, 218)
            _dark        = QtGui.QColor(20,  20,  20)
            _mid         = QtGui.QColor(35,  35,  35)
            _shadow      = QtGui.QColor(10,  10,  10)
            _tooltip_bg  = QtGui.QColor(60,  60,  60)
            p.setColor(QtGui.QPalette.Window,          _window)
            p.setColor(QtGui.QPalette.WindowText,      _text)
            p.setColor(QtGui.QPalette.Base,            _base)
            p.setColor(QtGui.QPalette.AlternateBase,   _alt_base)
            p.setColor(QtGui.QPalette.ToolTipBase,     _tooltip_bg)
            p.setColor(QtGui.QPalette.ToolTipText,     _text)
            p.setColor(QtGui.QPalette.Text,            _text)
            p.setColor(QtGui.QPalette.Button,          _button)
            p.setColor(QtGui.QPalette.ButtonText,      _text)
            p.setColor(QtGui.QPalette.BrightText,      _bright_text)
            p.setColor(QtGui.QPalette.Link,            _highlight)
            p.setColor(QtGui.QPalette.Highlight,       _highlight)
            p.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor(0, 0, 0))
            p.setColor(QtGui.QPalette.Dark,            _dark)
            p.setColor(QtGui.QPalette.Mid,             _mid)
            p.setColor(QtGui.QPalette.Shadow,          _shadow)
            p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.WindowText, _disabled)
            p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.Text,       _disabled)
            p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.ButtonText, _disabled)
            p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.Highlight,  QtGui.QColor(80, 80, 80))
            p.setColor(QtGui.QPalette.Disabled, QtGui.QPalette.HighlightedText, _disabled)
            app.setPalette(p)
        else:
            app.setStyle("Fusion")
            app.setPalette(QtGui.QPalette())
    #END

    #EDITED FREEHAND DISTANCE
    def updateLassoStep(self, value):
        if hasattr(self, "canvas"):
            self.canvas.lasso_step = value
    #END

    def tutorial(self):
        url = "https://github.com/labelmeai/labelme/tree/main/examples/tutorial"  # NOQA
        webbrowser.open(url)

    def toggleDrawingSensitive(self, drawing=True):
        """Toggle drawing sensitive.

        In the middle of drawing, toggling between modes should be disabled.
        """
        self.actions.editMode.setEnabled(not drawing)  # type: ignore[attr-defined]
        self.actions.undoLastPoint.setEnabled(drawing)  # type: ignore[attr-defined]
        self.actions.redoLastPoint.setEnabled(drawing)  # type: ignore[attr-defined]
        self.actions.undo.setEnabled(not drawing)  # type: ignore[attr-defined]
        self.actions.redoShape.setEnabled(not drawing and bool(self.canvas.shapeRedoStack))  # type: ignore[attr-defined]
        self.actions.delete.setEnabled(not drawing)  # type: ignore[attr-defined]

    def toggleDrawMode(self, edit=True, createMode="polygon"):
        draw_actions = {
            "polygon": self.actions.createMode,  # type: ignore[attr-defined]
            "rectangle": self.actions.createRectangleMode,  # type: ignore[attr-defined]
            "circle": self.actions.createCircleMode,  # type: ignore[attr-defined]
            "point": self.actions.createPointMode,  # type: ignore[attr-defined]
            "line": self.actions.createLineMode,  # type: ignore[attr-defined]
            "linestrip": self.actions.createLineStripMode,  # type: ignore[attr-defined]
            "ai_polygon": self.actions.createAiPolygonMode,  # type: ignore[attr-defined]
            "ai_mask": self.actions.createAiMaskMode,  # type: ignore[attr-defined]
            "pixelpaint": self.actions.createPixelPaintMode,  # type: ignore[attr-defined]
        }

        #EDITED PIXEL PAINT — auto-manage pixel grid
        entering_pixelpaint = (not edit and createMode == "pixelpaint")
        leaving_pixelpaint = (not entering_pixelpaint and getattr(self, "_in_pixelpaint_mode", False))
        if entering_pixelpaint and not getattr(self, "_in_pixelpaint_mode", False):
            self._in_pixelpaint_mode = True
            self._pixelgrid_before_paint = self.actions.pixelGrid.isChecked()  # type: ignore[attr-defined]
            self.actions.pixelGrid.setChecked(True)  # type: ignore[attr-defined]
            self.togglePixelGrid(True)
        elif leaving_pixelpaint:
            self._in_pixelpaint_mode = False
            prev = getattr(self, "_pixelgrid_before_paint", False)
            if hasattr(self, "_pixelgrid_before_paint"):
                del self._pixelgrid_before_paint
            self.actions.pixelGrid.setChecked(prev)  # type: ignore[attr-defined]
            self.togglePixelGrid(prev)
        #END

        self.canvas.setEditing(edit)
        self.canvas.createMode = createMode
        if edit:
            for draw_action in draw_actions.values():
                draw_action.setEnabled(True)
        else:
            for draw_mode, draw_action in draw_actions.items():
                draw_action.setEnabled(createMode != draw_mode)
        self.actions.editMode.setEnabled(not edit)  # type: ignore[attr-defined]

    def setEditMode(self):
        self.toggleDrawMode(True)

    def updateFileMenu(self):
        current = self.filename

        def exists(filename):
            return osp.exists(str(filename))

        menu = self.menus.recentFiles  # type: ignore[attr-defined]
        menu.clear()
        files = [f for f in self.recentFiles if f != current and exists(f)]
        for i, f in enumerate(files):
            icon = utils.newIcon("labels")
            action = QtWidgets.QAction(
                icon, "&%d %s" % (i + 1, QtCore.QFileInfo(f).fileName()), self
            )
            action.triggered.connect(functools.partial(self.loadRecent, f))
            menu.addAction(action)

    def popLabelListMenu(self, point):
        self.menus.labelList.exec_(self.labelList.mapToGlobal(point))  # type: ignore[attr-defined]

    def validateLabel(self, label):
        # no validation
        if self._config["validate_label"] is None:
            return True

        for i in range(self.uniqLabelList.count()):
            label_i = self.uniqLabelList.item(i).data(Qt.UserRole)  # type: ignore[attr-defined,union-attr]
            if self._config["validate_label"] in ["exact"]:
                if label_i == label:
                    return True
        return False

    def _edit_label(self, value=None):
        if not self.canvas.editing():
            return

        items = self.labelList.selectedItems()
        if not items:
            logger.warning("No label is selected, so cannot edit label.")
            return

        shape = items[0].shape()

        if len(items) == 1:
            edit_text = True
            edit_flags = True
            edit_group_id = True
            edit_description = True
        else:
            edit_text = all(item.shape().label == shape.label for item in items[1:])
            edit_flags = all(item.shape().flags == shape.flags for item in items[1:])
            edit_group_id = all(
                item.shape().group_id == shape.group_id for item in items[1:]
            )
            edit_description = all(
                item.shape().description == shape.description for item in items[1:]
            )

        if not edit_text:
            self.labelDialog.edit.setDisabled(True)
            self.labelDialog.labelList.setDisabled(True)
        if not edit_group_id:
            self.labelDialog.edit_group_id.setDisabled(True)
        if not edit_description:
            self.labelDialog.editDescription.setDisabled(True)

        text, flags, group_id, description = self.labelDialog.popUp(
            text=shape.label if edit_text else "",
            flags=shape.flags if edit_flags else None,
            group_id=shape.group_id if edit_group_id else None,
            description=shape.description if edit_description else None,
            flags_disabled=not edit_flags,
        )

        if not edit_text:
            self.labelDialog.edit.setDisabled(False)
            self.labelDialog.labelList.setDisabled(False)
        if not edit_group_id:
            self.labelDialog.edit_group_id.setDisabled(False)
        if not edit_description:
            self.labelDialog.editDescription.setDisabled(False)

        if text is None:
            assert flags is None
            assert group_id is None
            assert description is None
            return

        if not self.validateLabel(text):
            self.errorMessage(
                self.tr("Invalid label"),
                self.tr("Invalid label '{}' with validation type '{}'").format(
                    text, self._config["validate_label"]
                ),
            )
            return

        self.canvas.storeShapes()
        for item in items:
            shape: Shape = item.shape()  # type: ignore[no-redef]

            if edit_text:
                shape.label = text
            if edit_flags:
                shape.flags = flags
            if edit_group_id:
                shape.group_id = group_id
            if edit_description:
                shape.description = description

            self._update_shape_color(shape)
            if shape.group_id is None:
                item.setText(
                    '{} <font color="#{:02x}{:02x}{:02x}">●</font>'.format(
                        html.escape(shape.label), *shape.fill_color.getRgb()[:3]
                    )
                )
            else:
                item.setText("{} ({})".format(shape.label, shape.group_id))
            self.setDirty()
            if self.uniqLabelList.findItemByLabel(shape.label) is None:
                item = self.uniqLabelList.createItemFromLabel(shape.label)
                self.uniqLabelList.addItem(item)
                rgb = self._get_rgb_by_label(shape.label)
                self.uniqLabelList.setItemLabel(item, shape.label, rgb)

    def fileSearchChanged(self):
        self.importDirImages(
            self.lastOpenDir,
            pattern=self.fileSearch.text(),
            load=False,
        )

    def fileSelectionChanged(self):
        items = self.fileListWidget.selectedItems()
        if not items:
            return
        item = items[0]

        if not self.mayContinue():
            return

        currIndex = self.imageList.index(str(item.text()))
        if currIndex < len(self.imageList):
            filename = self.imageList[currIndex]
            if filename:
                self.loadFile(filename)

    # React to canvas signals.
    def shapeSelectionChanged(self, selected_shapes):
        self._noSelectionSlot = True
        for shape in self.canvas.selectedShapes:
            shape.selected = False
        self.labelList.clearSelection()
        self.canvas.selectedShapes = selected_shapes
        for shape in self.canvas.selectedShapes:
            shape.selected = True
            item = self.labelList.findItemByShape(shape)
            self.labelList.selectItem(item)
            self.labelList.scrollToItem(item)
        self._noSelectionSlot = False
        n_selected = len(selected_shapes)
        self.actions.delete.setEnabled(n_selected)  # type: ignore[attr-defined]
        self.actions.duplicate.setEnabled(n_selected)  # type: ignore[attr-defined]
        self.actions.copy.setEnabled(n_selected)  # type: ignore[attr-defined]
        self.actions.edit.setEnabled(n_selected)  # type: ignore[attr-defined]

    def addLabel(self, shape, apply_hidden=True):
        if shape.group_id is None:
            text = shape.label
        else:
            text = "{} ({})".format(shape.label, shape.group_id)
        label_list_item = LabelListWidgetItem(text, shape)
        self.labelList.addItem(label_list_item)
        if self.uniqLabelList.findItemByLabel(shape.label) is None:
            item = self.uniqLabelList.createItemFromLabel(shape.label)
            self.uniqLabelList.addItem(item)
            rgb = self._get_rgb_by_label(shape.label)
            self.uniqLabelList.setItemLabel(item, shape.label, rgb)
        self.labelDialog.addLabelHistory(shape.label)
        for action in self.actions.onShapesPresent:  # type: ignore[attr-defined]
            action.setEnabled(True)

        self._update_shape_color(shape)
        label_list_item.setText(
            '{} <font color="#{:02x}{:02x}{:02x}">●</font>'.format(
                html.escape(text), *shape.fill_color.getRgb()[:3]
            )
        )
        #EDITED KEEP HIDDEN LABELS
        if (
            apply_hidden
            and self._keepHiddenLabelsOn()
            and not self._hide_annotations
            and shape.label in self._hidden_labels
        ):
            self._syncing_label_visibility = True
            try:
                label_list_item.setCheckState(Qt.Unchecked)  # type: ignore[attr-defined]
            finally:
                self._syncing_label_visibility = False
        #END

    def _knownLabelsOrdered(self):
        labels = []
        for i in range(self.uniqLabelList.count()):
            text = self.uniqLabelList.item(i).data(Qt.UserRole)  # type: ignore[attr-defined]
            if text and str(text) not in labels:
                labels.append(str(text))
        for item in self.labelList:
            if item.shape().label not in labels:
                labels.append(item.shape().label)
        for label in self._label_colors:
            if label not in labels:
                labels.append(label)
        return labels

    def openLabelColorsDialog(self, *_):
        """Modeless window: pick or rearrange label colours; shapes recolour live."""
        labels = self._knownLabelsOrdered()
        current = {l: self._get_rgb_by_label(l) for l in labels}
        defaults = {l: self._get_rgb_by_label(l, use_custom=False) for l in labels}
        if getattr(self, "_label_colors_dialog", None) is None:
            dlg = LabelColorsDialog(labels, current, defaults, self)
            dlg.colorsChanged.connect(self._setLabelColors)
            self._label_colors_dialog = dlg
        else:
            self._label_colors_dialog.setLabels(labels, current, defaults)
        self._label_colors_dialog.show()
        self._label_colors_dialog.raise_()
        self._label_colors_dialog.activateWindow()

    def _setLabelColors(self, overrides):
        self._label_colors = {k: tuple(int(x) for x in v) for k, v in overrides.items()}
        self.settings.setValue(
            "labels/colors", json.dumps({k: list(v) for k, v in self._label_colors.items()}))
        label_colors.set_overrides(self._label_colors)
        self._refreshLabelColors()

    def _refreshLabelColors(self):
        """Recolour every shape, the label lists and the overlay / review panes."""
        self._syncing_label_visibility = True  # setText below must not look like a user edit
        try:
            for item in self.labelList:
                shape = item.shape()
                self._update_shape_color(shape)
                text = shape.label if shape.group_id is None else "{} ({})".format(shape.label, shape.group_id)
                item.setText('{} <font color="#{:02x}{:02x}{:02x}">●</font>'.format(
                    html.escape(text), *shape.fill_color.getRgb()[:3]))
            for i in range(self.uniqLabelList.count()):
                uitem = self.uniqLabelList.item(i)
                label = uitem.data(Qt.UserRole)  # type: ignore[attr-defined]
                if label:
                    self.uniqLabelList.setItemLabel(uitem, str(label), self._get_rgb_by_label(str(label)))
        finally:
            self._syncing_label_visibility = False
        self.canvas.update()
        self._updateReferenceViews()  # Fixed JSON pane uses the same colours

    def _update_shape_color(self, shape):
        r, g, b = self._get_rgb_by_label(shape.label)
        shape.line_color = QtGui.QColor(r, g, b)
        shape.vertex_fill_color = QtGui.QColor(r, g, b)
        shape.hvertex_fill_color = QtGui.QColor(255, 255, 255)
        shape.fill_color = QtGui.QColor(r, g, b, 128)
        shape.select_line_color = QtGui.QColor(255, 255, 255)
        shape.select_fill_color = QtGui.QColor(r, g, b, 155)

    def _get_rgb_by_label(self, label, use_custom=True):
        if use_custom and label in self._label_colors:
            return tuple(self._label_colors[label])
        if self._config["shape_color"] == "auto":
            item = self.uniqLabelList.findItemByLabel(label)
            if item is None:
                item = self.uniqLabelList.createItemFromLabel(label)
                self.uniqLabelList.addItem(item)
                rgb = self._get_rgb_by_label(label)
                self.uniqLabelList.setItemLabel(item, label, rgb)
            label_id = self.uniqLabelList.indexFromItem(item).row() + 1
            label_id += self._config["shift_auto_shape_color"]
            return LABEL_COLORMAP[label_id % len(LABEL_COLORMAP)]
        elif (
            self._config["shape_color"] == "manual"
            and self._config["label_colors"]
            and label in self._config["label_colors"]
        ):
            return self._config["label_colors"][label]
        elif self._config["default_shape_color"]:
            return self._config["default_shape_color"]
        return (0, 255, 0)

    def remLabels(self, shapes):
        for shape in shapes:
            item = self.labelList.findItemByShape(shape)
            self.labelList.removeItem(item)

    def loadShapes(self, shapes, replace=True):
        self._noSelectionSlot = True
        for shape in shapes:
            self.addLabel(shape)
        self.labelList.clearSelection()
        self._noSelectionSlot = False
        self.canvas.loadShapes(shapes, replace=replace)

    def loadLabels(self, shapes):
        s = []
        for shape in shapes:
            label = shape["label"]
            points = shape["points"]
            shape_type = shape["shape_type"]
            flags: dict = shape["flags"] or {}
            description = shape.get("description", "")
            group_id = shape["group_id"]
            other_data = shape["other_data"]

            if not points:
                # skip point-empty shape
                continue

            shape = Shape(
                label=label,
                shape_type=shape_type,
                group_id=group_id,
                description=description,
                mask=shape["mask"],
            )
            for x, y in points:
                shape.addPoint(QtCore.QPointF(x, y))
            shape.close()

            default_flags = {}
            if self._config["label_flags"]:
                for pattern, keys in self._config["label_flags"].items():
                    if re.match(pattern, label):
                        for key in keys:
                            default_flags[key] = False
            shape.flags = default_flags
            shape.flags.update(flags)
            shape.other_data = other_data

            s.append(shape)
        self.loadShapes(s)

    def loadFlags(self, flags):
        self.flag_widget.clear()  # type: ignore[union-attr]
        for key, flag in flags.items():
            item = QtWidgets.QListWidgetItem(key)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)  # type: ignore[attr-defined]
            item.setCheckState(Qt.Checked if flag else Qt.Unchecked)  # type: ignore[attr-defined]
            self.flag_widget.addItem(item)  # type: ignore[union-attr]

    def saveLabels(self, filename):
        lf = LabelFile()

        def format_shape(s):
            data = s.other_data.copy()
            data.update(
                dict(
                    label=s.label,
                    points=[(p.x(), p.y()) for p in s.points],
                    group_id=s.group_id,
                    description=s.description,
                    shape_type=s.shape_type,
                    flags=s.flags,
                    mask=None
                    if s.mask is None
                    else utils.img_arr_to_b64(s.mask.astype(np.uint8)),
                )
            )
            return data

        shapes = [format_shape(item.shape()) for item in self.labelList]
        flags = {}
        for i in range(self.flag_widget.count()):  # type: ignore[union-attr]
            item = self.flag_widget.item(i)  # type: ignore[union-attr]
            key = item.text()  # type: ignore[union-attr]
            flag = item.checkState() == Qt.Checked  # type: ignore[attr-defined,union-attr]
            flags[key] = flag
        try:
            imagePath = osp.relpath(self.imagePath, osp.dirname(filename))  # type: ignore[arg-type]
            imageData = self.imageData if self._config["store_data"] else None
            if osp.dirname(filename) and not osp.exists(osp.dirname(filename)):
                os.makedirs(osp.dirname(filename))
            lf.save(
                filename=filename,
                shapes=shapes,
                imagePath=imagePath,
                imageData=imageData,
                imageHeight=self.image.height(),
                imageWidth=self.image.width(),
                otherData=self.otherData,
                flags=flags,
            )
            self.labelFile = lf
            items = self.fileListWidget.findItems(self.imagePath, Qt.MatchExactly)  # type: ignore[arg-type,attr-defined]
            if len(items) > 0:
                if len(items) != 1:
                    raise RuntimeError("There are duplicate files.")
                items[0].setCheckState(Qt.Checked)  # type: ignore[attr-defined]
            # disable allows next and previous image to proceed
            # self.filename = filename
            return True
        except LabelFileError as e:
            self.errorMessage(
                self.tr("Error saving label data"), self.tr("<b>%s</b>") % e
            )
            return False

    def duplicateSelectedShape(self):
        self.copySelectedShape()
        self.pasteSelectedShape()

    def pasteSelectedShape(self):
        self.loadShapes(self._copied_shapes, replace=False)
        self.setDirty()

    def copySelectedShape(self):
        self._copied_shapes = [s.copy() for s in self.canvas.selectedShapes]
        self.actions.paste.setEnabled(len(self._copied_shapes) > 0)  # type: ignore[attr-defined]

    def labelSelectionChanged(self):
        if self._noSelectionSlot:
            return
        if self.canvas.editing():
            selected_shapes = []
            for item in self.labelList.selectedItems():
                selected_shapes.append(item.shape())
            if selected_shapes:
                self.canvas.selectShapes(selected_shapes)
            else:
                self.canvas.deSelectShape()

    def labelItemChanged(self, item):
        shape = item.shape()
        visible = item.checkState() == Qt.Checked  # type: ignore[attr-defined]
        #EDITED KEEP HIDDEN LABELS
        # itemChanged also fires on addItem/setText; only a real check-state
        # flip counts as the user hiding/showing a label.
        changed = self.canvas.isVisible(shape) != visible
        self.canvas.setShapeVisible(shape, visible)
        # Hide/show one shape -> hide/show every shape with that label, and
        # remember it so the next image loads with the same labels hidden.
        if not changed or self._syncing_label_visibility or not self._keepHiddenLabelsOn():
            return
        if visible and shape.label in self._hidden_labels:
            # the user ticked a locked label in Polygon Labels: that unlocks it
            self._hidden_labels.discard(shape.label)
            self._setLabelChecked(shape.label, True)
            if getattr(self, "_keep_hidden_dialog", None) is not None:
                self._keep_hidden_dialog.setLabels(self._knownLabels(), self._hidden_labels)
            self._refreshKeepHiddenButton()
        #END

    def labelOrderChanged(self):
        self.setDirty()
        self.canvas.loadShapes([item.shape() for item in self.labelList])

    # Callback functions:

    def newShape(self):
        """Pop-up and give focus to the label editor.

        position MUST be in global coordinates.
        """
        items = self.uniqLabelList.selectedItems()
        text = None
        if items:
            text = items[0].data(Qt.UserRole)  # type: ignore[attr-defined]
        flags = {}
        group_id = None
        description = ""
        if self._config["display_label_popup"] or not text:
            previous_text = self.labelDialog.edit.text()
            text, flags, group_id, description = self.labelDialog.popUp(text)
            if not text:
                self.labelDialog.edit.setText(previous_text)

        if text and not self.validateLabel(text):
            self.errorMessage(
                self.tr("Invalid label"),
                self.tr("Invalid label '{}' with validation type '{}'").format(
                    text, self._config["validate_label"]
                ),
            )
            text = ""
        if text:
            self.labelList.clearSelection()
            shape = self.canvas.setLastLabel(text, flags)
            shape.group_id = group_id
            shape.description = description
            self.addLabel(shape, apply_hidden=False)
            self.actions.editMode.setEnabled(True)  # type: ignore[attr-defined]
            self.actions.undoLastPoint.setEnabled(False)  # type: ignore[attr-defined]
            self.actions.redoLastPoint.setEnabled(False)  # type: ignore[attr-defined]
            self.actions.undo.setEnabled(True)  # type: ignore[attr-defined]
            self.canvas.shapeRedoStack.clear()
            self.canvas.pointRedoStack.clear()
            self.setDirty()
        else:
            self.canvas.undoLastLine()
            self.canvas.shapesBackups.pop()

    def scrollRequest(self, delta, orientation):
        units = -delta * 0.1  # natural scroll
        bar = self.scrollBars[orientation]
        value = bar.value() + bar.singleStep() * units  # type: ignore[union-attr]
        self.setScroll(orientation, value)

    def setScroll(self, orientation, value):
        self.scrollBars[orientation].setValue(int(value))  # type: ignore[union-attr]
        self.scroll_values[orientation][self.filename] = value
        #EDITED ZOOM
        bar = self.scrollBars[orientation]  # type: ignore[union-attr]
        if bar.maximum() > 0:
            if orientation == Qt.Horizontal:  # type: ignore[attr-defined]
                self._last_scroll_h_ratio = bar.value() / bar.maximum()
            else:
                self._last_scroll_v_ratio = bar.value() / bar.maximum()
        #END

    def _visible_image_rect(self):
        """Return (x_min, y_min, x_max, y_max) in image coords for the current viewport."""
        if self.canvas.pixmap is None:
            return (0, 0, float("inf"), float("inf"))
        h_val = self.scrollBars[Qt.Horizontal].value()  # type: ignore[attr-defined]
        v_val = self.scrollBars[Qt.Vertical].value()  # type: ignore[attr-defined]
        vp = self.scrollArea.viewport()
        vp_w = vp.width()
        vp_h = vp.height()
        s = self.canvas.scale
        off = self.canvas.offsetToCenter()
        return (
            h_val / s - off.x(),
            v_val / s - off.y(),
            (h_val + vp_w) / s - off.x(),
            (v_val + vp_h) / s - off.y(),
        )

    def setZoom(self, value):
        self.actions.fitWidth.setChecked(False)  # type: ignore[attr-defined]
        self.actions.fitWindow.setChecked(False)  # type: ignore[attr-defined]
        self.zoomMode = self.MANUAL_ZOOM
        self.zoomWidget.setValue(value)
        self.zoom_values[self.filename] = (self.zoomMode, value)

        #EDITED ZOOM
        if self._config.get("keep_prev_scale"):
            # 🟡 Store this zoom globally, not per image
            self._last_global_zoom = value
            self._last_global_zoom_mode = self.zoomMode
        #END

    def addZoom(self, increment=1.1):
        zoom_value = self.zoomWidget.value() * increment
        if increment > 1:
            zoom_value = math.ceil(zoom_value)
        else:
            zoom_value = math.floor(zoom_value)
        self.setZoom(zoom_value)

    def zoomRequest(self, delta, pos):
        canvas_width_old = self.canvas.width()
        units = 1.1
        if delta < 0:
            units = 0.9
        self.addZoom(units)

        canvas_width_new = self.canvas.width()
        if canvas_width_old != canvas_width_new:
            canvas_scale_factor = canvas_width_new / canvas_width_old

            x_shift = round(pos.x() * canvas_scale_factor) - pos.x()
            y_shift = round(pos.y() * canvas_scale_factor) - pos.y()

            self.setScroll(
                Qt.Horizontal,  # type: ignore[attr-defined]
                self.scrollBars[Qt.Horizontal].value() + x_shift,  # type: ignore[attr-defined,union-attr]
            )
            self.setScroll(
                Qt.Vertical,  # type: ignore[attr-defined]
                self.scrollBars[Qt.Vertical].value() + y_shift,  # type: ignore[attr-defined,union-attr]
            )

    def setFitWindow(self, value=True):
        if value:
            self.actions.fitWidth.setChecked(False)  # type: ignore[attr-defined]
        self.zoomMode = self.FIT_WINDOW if value else self.MANUAL_ZOOM
        self.adjustScale()

        #EDITED ZOOM
        # ✅ Update global zoom memory when "Keep Previous Zoom" is active
        if getattr(self, "_config", None) and self._config.get("keep_prev_scale"):
            self._last_global_zoom = self.zoomWidget.value()
            self._last_global_zoom_mode = self.zoomMode
        #END

    def setFitWidth(self, value=True):
        if value:
            self.actions.fitWindow.setChecked(False)  # type: ignore[attr-defined]
        self.zoomMode = self.FIT_WIDTH if value else self.MANUAL_ZOOM
        self.adjustScale()

        #EDITED ZOOM
        # ✅ Update global zoom memory when "Keep Previous Zoom" is active
        if getattr(self, "_config", None) and self._config.get("keep_prev_scale"):
            self._last_global_zoom = self.zoomWidget.value()
            self._last_global_zoom_mode = self.zoomMode
        #END

    def enableKeepPrevScale(self, enabled):
        self._config["keep_prev_scale"] = enabled
        self.actions.keepPrevScale.setChecked(enabled)  # type: ignore[attr-defined]

    def enableKeepPrevBrightness(self, enabled):
        self._config["keep_prev_brightness"] = enabled
        self._config["keep_prev_contrast"] = enabled
        self.actions.keepPrevBrightness.setChecked(enabled)  # type: ignore[attr-defined]
        if hasattr(self, "brightnessContrastDialog") and self.brightnessContrastDialog is not None:
            btn = self.brightnessContrastDialog.keep_brightness_btn
            if btn.isChecked() != enabled:
                btn.setChecked(enabled)

    def onNewBrightnessContrast(self, qimage):
        #EDITED BRIGHTNESS
        if qimage is None or qimage.isNull():
                return  # Prevent crash if brightness dialog returns invalid image
        pixmap = QtGui.QPixmap.fromImage(qimage)
        if pixmap.isNull():
            return
        self.canvas.loadPixmap(pixmap, clear_shapes=False)
        #END

        # self.canvas.loadPixmap(QtGui.QPixmap.fromImage(qimage), clear_shapes=False)

    def brightnessContrast(self, value):
        #EDITED BRIGHTNESS
        if self.imageData is None:
            return
        if not hasattr(self, "brightnessContrastDialog") or self.brightnessContrastDialog is None:
            self.brightnessContrastDialog = BrightnessContrastDialog(
                utils.img_data_to_pil(self.imageData),
                self.onNewBrightnessContrast,
                parent=self,
                keep_setter=self.enableKeepPrevBrightness,
            )
        self.brightnessContrastDialog.keep_brightness_btn.setChecked(
            self._config.get("keep_prev_brightness", False)
        )
        self.brightnessContrastDialog.exec_()
        brightness = self.brightnessContrastDialog.slider_brightness.value()
        contrast = self.brightnessContrastDialog.slider_contrast.value()
        self.brightnessContrast_values[self.filename] = (brightness, contrast)
        #END

    def togglePolygons(self, value):
        flag = value
        #EDITED KEEP HIDDEN LABELS
        # Programmatic bulk show/hide (G, image load) must not be recorded;
        # user-triggered calls go through _togglePolygonsFromUser.
        self._syncing_label_visibility = True
        try:
            for item in self.labelList:
                if item.shape().label in self._hidden_labels:
                    item.setCheckState(Qt.Unchecked)  # type: ignore[attr-defined]  # locked: never shown here
                    continue
                if value is None:
                    flag = item.checkState() == Qt.Unchecked  # type: ignore[attr-defined]
                item.setCheckState(Qt.Checked if flag else Qt.Unchecked)  # type: ignore[attr-defined]
        finally:
            self._syncing_label_visibility = False
        #END

    def loadFile(self, filename=None):
        """Load the specified file, or the last opened file if None."""
        # changing fileListWidget loads file
        if filename in self.imageList and (
            self.fileListWidget.currentRow() != self.imageList.index(filename)
        ):
            self.fileListWidget.setCurrentRow(self.imageList.index(filename))
            self.fileListWidget.repaint()
            return

        #EDITED ZOOM
        # Snapshot scroll ratios before resetState() zeroes the bars.
        if self.filename is not None:
            h_bar = self.scrollBars[Qt.Horizontal]  # type: ignore[attr-defined]
            v_bar = self.scrollBars[Qt.Vertical]  # type: ignore[attr-defined]
            if h_bar.maximum() > 0:
                self._last_scroll_h_ratio = h_bar.value() / h_bar.maximum()
            if v_bar.maximum() > 0:
                self._last_scroll_v_ratio = v_bar.value() / v_bar.maximum()
        #END

        #EDITED KEEP_PREV VIEWPORT
        # Capture viewport rect and prev shapes before resetState() wipes the
        # pixmap (canvas.pixmap becomes None after resetState, breaking offsetToCenter).
        if self._config["keep_prev"]:
            _kp_vx0, _kp_vy0, _kp_vx1, _kp_vy1 = self._visible_image_rect()
            _kp_prev_shapes = []
            for _s in self.canvas.shapes:
                if not _s.points:
                    continue
                _xs = [p.x() for p in _s.points]
                _ys = [p.y() for p in _s.points]
                if max(_xs) >= _kp_vx0 and min(_xs) <= _kp_vx1 and max(_ys) >= _kp_vy0 and min(_ys) <= _kp_vy1:
                    _kp_prev_shapes.append(_s.copy())
            self._kp_pending_shapes = _kp_prev_shapes
            self._kp_pending_vp = (_kp_vx0, _kp_vy0, _kp_vx1, _kp_vy1)
        else:
            _kp_prev_shapes = []
            self._kp_pending_shapes = []
            self._kp_pending_vp = (0, 0, 0, 0)
        #END

        self.resetState()
        self.canvas.setEnabled(False)
        if filename is None:
            filename = self.settings.value("filename", "")
        filename = str(filename)
        if not QtCore.QFile.exists(filename):
            self.errorMessage(
                self.tr("Error opening file"),
                self.tr("No such file: <b>%s</b>") % filename,
            )
            return False
        # assumes same name, but json extension
        self.status(str(self.tr("Loading %s...")) % osp.basename(str(filename)))
        label_file = osp.splitext(filename)[0] + ".json"
        if self.output_dir:
            label_file_without_path = osp.basename(label_file)
            label_file = osp.join(self.output_dir, label_file_without_path)
        if QtCore.QFile.exists(label_file) and LabelFile.is_label_file(label_file):
            try:
                self.labelFile = LabelFile(label_file)
            except LabelFileError as e:
                self.errorMessage(
                    self.tr("Error opening file"),
                    self.tr(
                        "<p><b>%s</b></p>"
                        "<p>Make sure <i>%s</i> is a valid label file."
                    )
                    % (e, label_file),
                )
                self.status(self.tr("Error reading %s") % label_file)
                return False
            self.imageData = self.labelFile.imageData
            self.imagePath = osp.join(
                osp.dirname(label_file),
                self.labelFile.imagePath,  # type: ignore[arg-type]
            )
            self.otherData = self.labelFile.otherData
        else:
            self.imageData = LabelFile.load_image_file(filename)
            if self.imageData:
                self.imagePath = filename
            self.labelFile = None
        image = QtGui.QImage.fromData(self.imageData)  # type: ignore[arg-type]

        if image.isNull():
            formats = [
                "*.{}".format(fmt.data().decode())
                for fmt in QtGui.QImageReader.supportedImageFormats()
            ]
            self.errorMessage(
                self.tr("Error opening file"),
                self.tr(
                    "<p>Make sure <i>{0}</i> is a valid image file.<br/>"
                    "Supported image formats: {1}</p>"
                ).format(filename, ",".join(formats)),
            )
            self.status(self.tr("Error reading %s") % filename)
            return False
        self.image = image
        self.filename = filename
        self.canvas.loadPixmap(QtGui.QPixmap.fromImage(image))
        flags = {k: False for k in self._config["flags"] or []}
        if self.labelFile:
            self.loadLabels(self.labelFile.shapes)
            if self.labelFile.flags is not None:
                flags.update(self.labelFile.flags)
        self.loadFlags(flags)
        self.setClean()
        self.canvas.setEnabled(True)

        #EDITED HIDE ANNOTATIONS
        if self._hide_annotations:
            self.togglePolygons(False)
        #END

        #EDITED ZOOM
        # set zoom values
        is_initial_load = not self.zoom_values

        if self._config.get("keep_prev_scale") and self._last_global_zoom is not None:
            self.zoomMode = self._last_global_zoom_mode
            self.setZoom(self._last_global_zoom)
        elif self.filename in self.zoom_values:
            self.zoomMode, zoom_value = self.zoom_values[self.filename]
            self.setZoom(zoom_value)
        elif is_initial_load or not self._config.get("keep_prev_scale"):
            self.adjustScale(initial=True)

        # Force the canvas to its correct size now so scroll bar maxima are
        # accurate before we restore positions (setValue is a no-op when the
        # zoom didn't change, so paintCanvas may not have been called yet).
        self.paintCanvas()

        # set scroll values
        for orientation in self.scroll_values:
            if self._config.get("keep_prev_scale") and not is_initial_load:
                # keep_prev_scale ON: always carry the previous viewport ratio to
                # every image — new or returning — so the view follows the user.
                bar = self.scrollBars[orientation]  # type: ignore[attr-defined]
                ratio = (
                    self._last_scroll_h_ratio
                    if orientation == Qt.Horizontal  # type: ignore[attr-defined]
                    else self._last_scroll_v_ratio
                )
                self.setScroll(orientation, int(ratio * bar.maximum()))
            elif not self._config.get("keep_prev_scale") and self.filename in self.scroll_values[orientation]:
                # keep_prev_scale OFF: restore each image's own saved position.
                self.setScroll(
                    orientation, self.scroll_values[orientation][self.filename]
                )
        #END

        #EDITED BRIGHTNESS
        _base = BrightnessContrastDialog._base_value
        if not hasattr(self, "brightnessContrastDialog") or self.brightnessContrastDialog is None:
            self.brightnessContrastDialog = BrightnessContrastDialog(
                utils.img_data_to_pil(self.imageData),
                self.onNewBrightnessContrast,
                parent=self,
                keep_setter=self.enableKeepPrevBrightness,
            )
            prev_b, prev_c = _base, _base
        else:
            prev_b = self.brightnessContrastDialog.slider_brightness.value()
            prev_c = self.brightnessContrastDialog.slider_contrast.value()
            self.brightnessContrastDialog.img = utils.img_data_to_pil(self.imageData)

        brightness, contrast = self.brightnessContrast_values.get(self.filename, (None, None))

        if brightness is not None:
            b_val = brightness
            c_val = contrast if contrast is not None else _base
        elif self._config.get("keep_prev_brightness"):
            b_val, c_val = prev_b, prev_c
        else:
            b_val, c_val = _base, _base

        self.brightnessContrastDialog.slider_brightness.setValue(b_val)
        self.brightnessContrastDialog.slider_contrast.setValue(c_val)
        self.brightnessContrastDialog.onNewValue()
        #END

        self.paintCanvas()
        self._updateReferenceViews()
        self._refreshMaskOutputLabel()
        self.addRecentFile(self.filename)
        self.toggleActions(True)
        self.canvas.setFocus()
        self.status(str(self.tr("Loaded %s")) % osp.basename(str(filename)))
        if self.actions.deletePolygon.isChecked():  # type: ignore[attr-defined]
            QTimer.singleShot(0, self._applyDeletePolygonMode)
        if self._config["keep_prev"]:
            QTimer.singleShot(0, self._applyKeepPrevMode)
        if self.actions.replaceLabel.isChecked():  # type: ignore[attr-defined]
            QTimer.singleShot(0, self._applyReplaceLabelMode)
        if self.actions.replacePolygon.isChecked():  # type: ignore[attr-defined]
            QTimer.singleShot(0, self._applyReplacePolygonMode)
        if self.actions.separateLR.isChecked():  # type: ignore[attr-defined]
            QTimer.singleShot(0, self._applySeparateLRMode)
        return True

    def resizeEvent(self, event):
        if (
            self.canvas
            and not self.image.isNull()
            and self.zoomMode != self.MANUAL_ZOOM
        ):
            self.adjustScale()
        super(MainWindow, self).resizeEvent(event)

    def paintCanvas(self):
        assert not self.image.isNull(), "cannot paint null image"
        self.canvas.scale = 0.01 * self.zoomWidget.value()
        self.canvas.adjustSize()
        self.canvas.update()
        self._syncReferenceViews()

    def adjustScale(self, initial=False):
        value = self.scalers[self.FIT_WINDOW if initial else self.zoomMode]()
        value = int(100 * value)
        self.zoomWidget.setValue(value)
        self.zoom_values[self.filename] = (self.zoomMode, value)

    def scaleFitWindow(self):
        """Figure out the size of the pixmap to fit the main widget."""
        e = 2.0  # So that no scrollbars are generated.
        w1 = self.scrollArea.width() - e  # type: ignore[union-attr]
        h1 = self.scrollArea.height() - e  # type: ignore[union-attr]
        a1 = w1 / h1
        # Calculate a new scale value based on the pixmap's aspect ratio.
        w2 = self.canvas.pixmap.width() - 0.0
        h2 = self.canvas.pixmap.height() - 0.0
        a2 = w2 / h2
        return w1 / w2 if a2 >= a1 else h1 / h2

    def scaleFitWidth(self):
        # The epsilon does not seem to work too well here.
        w = self.scrollArea.width() - 2.0  # type: ignore[union-attr]
        return w / self.canvas.pixmap.width()

    def enableSaveImageWithData(self, enabled):
        self._config["store_data"] = enabled
        self.actions.saveWithImageData.setChecked(enabled)  # type: ignore[attr-defined]

    def closeEvent(self, event):
        if not self.mayContinue():
            event.ignore()
        self.settings.setValue("filename", self.filename if self.filename else "")
        self.settings.setValue("window/size", self.size())
        self.settings.setValue("window/position", self.pos())
        self.settings.setValue("window/state", self.saveState())
        self.settings.setValue("recentFiles", self.recentFiles)
        # ask the use for where to save the labels
        # self.settings.setValue('window/geometry', self.saveGeometry())

    def dragEnterEvent(self, event):
        extensions = [
            ".%s" % fmt.data().decode().lower()
            for fmt in QtGui.QImageReader.supportedImageFormats()
        ]
        if event.mimeData().hasUrls():
            items = [i.toLocalFile() for i in event.mimeData().urls()]
            if any([i.lower().endswith(tuple(extensions)) for i in items]):
                event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        if not self.mayContinue():
            event.ignore()
            return
        items = [i.toLocalFile() for i in event.mimeData().urls()]
        self.importDroppedImageFiles(items)

    # User Dialogs #

    def loadRecent(self, filename):
        if self.mayContinue():
            self.loadFile(filename)

    def openPrevImg(self, _value=False):
        keep_prev = self._config["keep_prev"]
        if QtWidgets.QApplication.keyboardModifiers() == (
            Qt.ControlModifier | Qt.ShiftModifier  # type: ignore[attr-defined]
        ):
            self._config["keep_prev"] = True

        if not self.mayContinue():
            return

        if len(self.imageList) <= 0:
            return

        if self.filename is None:
            return

        currIndex = self.imageList.index(self.filename)
        if currIndex - 1 >= 0:
            filename = self.imageList[currIndex - 1]
            if filename:
                self.loadFile(filename)

        self._config["keep_prev"] = keep_prev

    def openNextImg(self, _value=False, load=True):
        keep_prev = self._config["keep_prev"]
        if QtWidgets.QApplication.keyboardModifiers() == (
            Qt.ControlModifier | Qt.ShiftModifier  # type: ignore[attr-defined]
        ):
            self._config["keep_prev"] = True

        if not self.mayContinue():
            return

        if len(self.imageList) <= 0:
            return

        filename = None
        if self.filename is None:
            filename = self.imageList[0]
        else:
            currIndex = self.imageList.index(self.filename)
            if currIndex + 1 < len(self.imageList):
                filename = self.imageList[currIndex + 1]
            else:
                filename = self.imageList[-1]
        self.filename = filename

        if self.filename and load:
            self.loadFile(self.filename)

        self._config["keep_prev"] = keep_prev

    def openFile(self, _value=False):
        if not self.mayContinue():
            return
        path = osp.dirname(str(self.filename)) if self.filename else "."
        formats = [
            "*.{}".format(fmt.data().decode())
            for fmt in QtGui.QImageReader.supportedImageFormats()
        ]
        filters = self.tr("Image & Label files (%s)") % " ".join(
            formats + ["*%s" % LabelFile.suffix]
        )
        fileDialog = FileDialogPreview(self)
        slim_file_dialog(fileDialog, self.currentPath())
        fileDialog.setFileMode(FileDialogPreview.ExistingFile)
        fileDialog.setNameFilter(filters)
        fileDialog.setWindowTitle(
            self.tr("%s - Choose Image or Label file") % __appname__,
        )
        fileDialog.setWindowFilePath(path)
        fileDialog.setViewMode(FileDialogPreview.Detail)
        if fileDialog.exec_():
            fileName = fileDialog.selectedFiles()[0]
            if fileName:
                self.loadFile(fileName)

    def changeOutputDirDialog(self, _value=False):
        default_output_dir = self.output_dir
        if default_output_dir is None and self.filename:
            default_output_dir = osp.dirname(self.filename)
        if default_output_dir is None:
            default_output_dir = self.currentPath()

        output_dir = get_existing_directory(
            self,
            self.tr("%s - Save/Load Annotations in Directory") % __appname__,
            default_output_dir,
        )
        output_dir = str(output_dir)

        if not output_dir:
            return

        self.output_dir = output_dir

        self.statusBar().showMessage(  # type: ignore[union-attr]
            self.tr("%s . Annotations will be saved/loaded in %s")
            % ("Change Annotations Dir", self.output_dir)
        )
        self.statusBar().show()  # type: ignore[union-attr]

        current_filename = self.filename
        self.importDirImages(self.lastOpenDir, load=False)

        if current_filename in self.imageList:
            # retain currently selected file
            self.fileListWidget.setCurrentRow(self.imageList.index(current_filename))
            self.fileListWidget.repaint()

    def saveFile(self, _value=False):
        assert not self.image.isNull(), "cannot save empty image"
        if self.labelFile:
            # DL20180323 - overwrite when in directory
            self._saveFile(self.labelFile.filename)
        elif self.output_file:
            self._saveFile(self.output_file)
            self.close()
        else:
            self._saveFile(self.saveFileDialog())

    def saveFileAs(self, _value=False):
        assert not self.image.isNull(), "cannot save empty image"
        self._saveFile(self.saveFileDialog())

    def saveFileDialog(self):
        caption = self.tr("%s - Choose File") % __appname__
        filters = self.tr("Label files (*%s)") % LabelFile.suffix
        if self.output_dir:
            dlg = QtWidgets.QFileDialog(self, caption, self.output_dir, filters)
        else:
            dlg = QtWidgets.QFileDialog(self, caption, self.currentPath(), filters)
        dlg.setDefaultSuffix(LabelFile.suffix[1:])
        dlg.setAcceptMode(QtWidgets.QFileDialog.AcceptSave)
        dlg.setOption(QtWidgets.QFileDialog.DontConfirmOverwrite, False)
        dlg.setOption(QtWidgets.QFileDialog.DontUseNativeDialog, False)
        basename = osp.basename(osp.splitext(self.filename)[0])
        if self.output_dir:
            default_labelfile_name = osp.join(
                self.output_dir, basename + LabelFile.suffix
            )
        else:
            default_labelfile_name = osp.join(
                self.currentPath(), basename + LabelFile.suffix
            )
        filename = dlg.getSaveFileName(
            self,
            self.tr("Choose File"),
            default_labelfile_name,
            self.tr("Label files (*%s)") % LabelFile.suffix,
        )
        if isinstance(filename, tuple):
            filename, _ = filename  # type: ignore[assignment]
        return filename

    def _saveFile(self, filename):
        if filename and self.saveLabels(filename):
            self.addRecentFile(filename)
            self.setClean()

    def closeFile(self, _value=False):
        if not self.mayContinue():
            return
        self.resetState()
        self.setClean()
        self.toggleActions(False)
        self.canvas.setEnabled(False)
        self.actions.saveAs.setEnabled(False)  # type: ignore[attr-defined]

    def getLabelFile(self):
        if self.filename.lower().endswith(".json"):
            label_file = self.filename
        else:
            label_file = osp.splitext(self.filename)[0] + ".json"

        return label_file

    def deleteFile(self):
        mb = QtWidgets.QMessageBox
        msg = self.tr(
            "You are about to permanently delete this label file, " "proceed anyway?"
        )
        answer = mb.warning(self, self.tr("Attention"), msg, mb.Yes | mb.No)
        if answer != mb.Yes:
            return

        label_file = self.getLabelFile()
        if osp.exists(label_file):
            os.remove(label_file)
            logger.info("Label file is removed: {}".format(label_file))

            item = self.fileListWidget.currentItem()
            item.setCheckState(Qt.Unchecked)  # type: ignore[attr-defined,union-attr]

            self.resetState()

    # Message Dialogs. #
    def hasLabels(self):
        if self.noShapes():
            self.errorMessage(
                "No objects labeled",
                "You must label at least one object to save the file.",
            )
            return False
        return True

    def hasLabelFile(self):
        if self.filename is None:
            return False

        label_file = self.getLabelFile()
        return osp.exists(label_file)

    def mayContinue(self):
        if not self.dirty:
            return True
        mb = QtWidgets.QMessageBox
        msg = self.tr('Save annotations to "{}" before closing?').format(self.filename)
        answer = mb.question(
            self,
            self.tr("Save annotations?"),
            msg,
            mb.Save | mb.Discard | mb.Cancel,
            mb.Save,
        )
        if answer == mb.Discard:
            return True
        elif answer == mb.Save:
            self.saveFile()
            return True
        else:  # answer == mb.Cancel
            return False

    def errorMessage(self, title, message):
        return QtWidgets.QMessageBox.critical(
            self, title, "<p><b>%s</b></p>%s" % (title, message)
        )

    def currentPath(self):
        return osp.dirname(str(self.filename)) if self.filename else "."

    def toggleKeepPrevMode(self):
        self._config["keep_prev"] = not self._config["keep_prev"]

    def removeSelectedPoint(self):
        # Nothing to do unless the mouse last hovered a vertex (otherwise the canvas
        # leaves hShape as None and the old code crashed on hShape.points).
        shape = self.canvas.prevhShape
        if shape is None or self.canvas.prevhVertex is None:
            self.status(self.tr("Hover over a point first, then press the remove key"), 5000)
            return
        self.canvas.removeSelectedPoint()
        self.canvas.update()
        if not shape.points:
            self.canvas.deleteShape(shape)
            self.remLabels([shape])
            if self.noShapes():
                for action in self.actions.onShapesPresent:  # type: ignore[attr-defined]
                    action.setEnabled(False)
        self.setDirty()

    def deleteSelectedShape(self):
        shift_held = QtWidgets.QApplication.keyboardModifiers() & Qt.ShiftModifier  # type: ignore[attr-defined]
        if not shift_held:
            yes, no = QtWidgets.QMessageBox.Yes, QtWidgets.QMessageBox.No
            msg = self.tr(
                "You are about to permanently delete {} polygons, " "proceed anyway?"
            ).format(len(self.canvas.selectedShapes))
            if yes != QtWidgets.QMessageBox.warning(
                self, self.tr("Attention"), msg, yes | no, yes
            ):
                return
        #EDITED REDO
        if self.canvas.selectedShapes:
            # ✅ Backup before any modification
            self.canvas._backupShapes(self.canvas.shapesBackups)
            self.canvas.shapeRedoStack.clear()

            # 🔸 Manually delete the shapes
            for shape in list(self.canvas.selectedShapes):
                if shape in self.canvas.shapes:
                    self.canvas.shapes.remove(shape)
                    self.remLabels([shape])

            self.canvas.selectedShapes.clear()
            self.canvas.update()
        #END

        # self.remLabels(self.canvas.deleteSelected())
        self.setDirty()
        if self.noShapes():
            for action in self.actions.onShapesPresent:  # type: ignore[attr-defined]
                action.setEnabled(False)

    def copyShape(self):
        self.canvas.endMove(copy=True)
        for shape in self.canvas.selectedShapes:
            self.addLabel(shape)
        self.labelList.clearSelection()
        self.setDirty()

    def moveShape(self):
        #EDITED REDO
        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        #END

        self.canvas.endMove(copy=False)
        self.setDirty()

    def openDirDialog(self, _value=False, dirpath=None):
        if not self.mayContinue():
            return

        defaultOpenDirPath = dirpath if dirpath else "."
        if self.lastOpenDir and osp.exists(self.lastOpenDir):
            defaultOpenDirPath = self.lastOpenDir
        else:
            defaultOpenDirPath = osp.dirname(self.filename) if self.filename else "."

        targetDirPath = str(
            get_existing_directory(
                self,
                self.tr("%s - Open Directory") % __appname__,
                defaultOpenDirPath,
            )
        )
        self.importDirImages(targetDirPath)

    @property
    def imageList(self):
        lst = []
        for i in range(self.fileListWidget.count()):
            item = self.fileListWidget.item(i)
            lst.append(item.text())  # type: ignore[union-attr]
        return lst

    def importDroppedImageFiles(self, imageFiles):
        extensions = [
            ".%s" % fmt.data().decode().lower()
            for fmt in QtGui.QImageReader.supportedImageFormats()
        ]

        self.filename = None
        for file in imageFiles:
            if file in self.imageList or not file.lower().endswith(tuple(extensions)):
                continue
            label_file = osp.splitext(file)[0] + ".json"
            if self.output_dir:
                label_file_without_path = osp.basename(label_file)
                label_file = osp.join(self.output_dir, label_file_without_path)
            item = QtWidgets.QListWidgetItem(file)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)  # type: ignore[attr-defined]
            if QtCore.QFile.exists(label_file) and LabelFile.is_label_file(label_file):
                item.setCheckState(Qt.Checked)  # type: ignore[attr-defined]
            else:
                item.setCheckState(Qt.Unchecked)  # type: ignore[attr-defined]
            self.fileListWidget.addItem(item)

        if len(self.imageList) > 1:
            self.actions.openNextImg.setEnabled(True)  # type: ignore[attr-defined]
            self.actions.openPrevImg.setEnabled(True)  # type: ignore[attr-defined]

        self.openNextImg()

    def importDirImages(self, dirpath, pattern=None, load=True):
        self.actions.openNextImg.setEnabled(True)  # type: ignore[attr-defined]
        self.actions.openPrevImg.setEnabled(True)  # type: ignore[attr-defined]

        if not self.mayContinue() or not dirpath:
            return

        self.lastOpenDir = dirpath
        self.filename = None
        self.fileListWidget.clear()

        filenames = self.scanAllImages(dirpath)
        if pattern:
            try:
                filenames = [f for f in filenames if re.search(pattern, f)]
            except re.error:
                pass
        for filename in filenames:
            label_file = osp.splitext(filename)[0] + ".json"
            if self.output_dir:
                label_file_without_path = osp.basename(label_file)
                label_file = osp.join(self.output_dir, label_file_without_path)
            item = QtWidgets.QListWidgetItem(filename)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)  # type: ignore[attr-defined]
            if QtCore.QFile.exists(label_file) and LabelFile.is_label_file(label_file):
                item.setCheckState(Qt.Checked)  # type: ignore[attr-defined]
            else:
                item.setCheckState(Qt.Unchecked)  # type: ignore[attr-defined]
            self.fileListWidget.addItem(item)
        self.openNextImg(load=load)

    def scanAllImages(self, folderPath):
        extensions = [
            ".%s" % fmt.data().decode().lower()
            for fmt in QtGui.QImageReader.supportedImageFormats()
        ]

        images = []
        for root, dirs, files in os.walk(folderPath):
            # generated outputs must not show up in the file list
            dirs[:] = [d for d in dirs if d not in ("masks", "overlays")]
            for file in files:
                if file.lower().endswith(tuple(extensions)):
                    relativePath = os.path.normpath(osp.join(root, file))
                    images.append(relativePath)
        images = natsort.os_sorted(images)
        return images

    # ── Annotation operation helpers ──────────────────────────────────────────

    def _shapes_in_viewport(self):
        if self.canvas.pixmap is None:
            return []
        vx0, vy0, vx1, vy1 = self._visible_image_rect()
        visible = []
        for s in self.canvas.shapes:
            if not s.points:
                continue
            xs = [p.x() for p in s.points]
            ys = [p.y() for p in s.points]
            if max(xs) >= vx0 and min(xs) <= vx1 and max(ys) >= vy0 and min(ys) <= vy1:
                visible.append(s)
        return visible

    def _current_label_file(self):
        if not self.filename:
            return None
        label_file = osp.splitext(self.filename)[0] + ".json"
        if self.output_dir:
            label_file = osp.join(self.output_dir, osp.basename(label_file))
        return label_file

    # ── Annotation operations ─────────────────────────────────────────────────

    def _applyKeepPrevMode(self):
        pending = getattr(self, "_kp_pending_shapes", [])
        if not pending:
            return
        _kp_vx0, _kp_vy0, _kp_vx1, _kp_vy1 = getattr(self, "_kp_pending_vp", (0, 0, 0, 0))
        new_vp_has_shapes = any(
            s.points
            and max(p.x() for p in s.points) >= _kp_vx0
            and min(p.x() for p in s.points) <= _kp_vx1
            and max(p.y() for p in s.points) >= _kp_vy0
            and min(p.y() for p in s.points) <= _kp_vy1
            for s in self.canvas.shapes
        )
        if not new_vp_has_shapes:
            self.canvas.shapesBackups.append([])
            self.loadShapes(pending, replace=False)
            self.setDirty()
        self._kp_pending_shapes = []

    def deletePolygonOp(self, checked):
        # Toggle mode on/off — actual deletion is handled by _applyDeletePolygonMode on image load.
        if checked:
            self.status(self.tr("Auto Delete ON — annotation(s) in view will be deleted on each image switch"))
        else:
            self.status(self.tr("Auto Delete OFF"))

    def _applyDeletePolygonMode(self):
        if not self.actions.deletePolygon.isChecked():  # type: ignore[attr-defined]
            return
        multi = self.actions.deletePolygonMulti.isChecked()  # type: ignore[attr-defined]
        # Only shapes actually shown count: Keep Hidden labels and shapes
        # unticked in Polygon Labels are left alone. Hide Annotations (G)
        # hides everything, so under G only the Keep Hidden labels are skipped.
        visible = [
            s for s in self._shapes_in_viewport()
            if s.label not in self._hidden_labels
            and (self._hide_annotations or self.canvas.isVisible(s))
        ]
        if not visible:
            return
        if not multi and len(visible) != 1:
            return

        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        visible_ids = {id(s) for s in visible}
        removed = [s for s in self.canvas.shapes if id(s) in visible_ids]
        self.canvas.shapes = [s for s in self.canvas.shapes if id(s) not in visible_ids]
        self.remLabels(removed)
        self.canvas.selectedShapes.clear()
        self.canvas.update()
        self.setDirty()
        self.status(self.tr("Auto Delete: removed %d shape(s)") % len(removed))

    def replaceLabelOp(self, checked):
        if checked:
            self.status(self.tr("Replace Label ON — annotation label in view will be replaced on each image switch"))
        else:
            self.status(self.tr("Replace Label OFF"))

    def _applyReplaceLabelMode(self):
        if not self.actions.replaceLabel.isChecked():  # type: ignore[attr-defined]
            return
        new_label = self.replaceLabelEdit.text().strip()
        if not new_label:
            return
        old_label_filter = self.replaceLabelOldEdit.text().strip()
        visible = self._shapes_in_viewport()
        if old_label_filter:
            targets = [s for s in visible if s.label == old_label_filter]
            if not targets:
                return
        else:
            if len(visible) != 1:
                return
            targets = visible
        for shape in targets:
            shape.label = new_label
            self._update_shape_color(shape)
            item = self.labelList.findItemByShape(shape)
            if item is not None:
                item.setText(
                    '{} <font color="#{:02x}{:02x}{:02x}">●</font>'.format(
                        html.escape(new_label), *shape.fill_color.getRgb()[:3]
                    )
                )
        if self.uniqLabelList.findItemByLabel(new_label) is None:
            uitem = self.uniqLabelList.createItemFromLabel(new_label)
            self.uniqLabelList.addItem(uitem)
            rgb = self._get_rgb_by_label(new_label)
            self.uniqLabelList.setItemLabel(uitem, new_label, rgb)
        self.canvas.update()
        self.setDirty()
        self.status(self.tr("Replace Label: '%s' → '%s'") % (old_label_filter or targets[0].label, new_label))

    def replacePolygonOp(self, checked):
        if checked:
            visible = self._shapes_in_viewport()
            if len(visible) != 1:
                self.status(self.tr("Replace Polygon: need exactly 1 annotation in view to store template"))
                self.actions.replacePolygon.setChecked(False)  # type: ignore[attr-defined]
                return
            src = visible[0]
            self._replace_polygon_template = {
                "label":  src.label,
                "points": [[p.x(), p.y()] for p in src.points],
            }
            self.replacePolygonTemplateLabel.setText(src.label)
            self.status(
                self.tr("Replace Polygon ON: template '%s' (%d pts) — navigate to target images") % (
                    src.label, len(src.points)
                )
            )
        else:
            self._replace_polygon_template = None
            self.replacePolygonTemplateLabel.setText(self.tr("(none)"))
            self.status(self.tr("Replace Polygon OFF"))

    def _applyReplacePolygonMode(self):
        if not self.actions.replacePolygon.isChecked():  # type: ignore[attr-defined]
            return
        if self._replace_polygon_template is None:
            return
        visible = self._shapes_in_viewport()
        if len(visible) != 1:
            return

        tmpl    = self._replace_polygon_template
        src_pts = tmpl["points"]
        src_cx  = sum(p[0] for p in src_pts) / len(src_pts)
        src_cy  = sum(p[1] for p in src_pts) / len(src_pts)

        shape = visible[0]
        tgt_pts = [[p.x(), p.y()] for p in shape.points]
        tgt_cx  = sum(p[0] for p in tgt_pts) / len(tgt_pts)
        tgt_cy  = sum(p[1] for p in tgt_pts) / len(tgt_pts)
        dx, dy  = tgt_cx - src_cx, tgt_cy - src_cy

        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        shape.points = [QtCore.QPointF(p[0] + dx, p[1] + dy) for p in src_pts]
        self.canvas.update()
        self.setDirty()
        self.status(self.tr("Replace Polygon: applied template to '%s'") % shape.label)

    def separateLROp(self, checked):
        if checked:
            self.status(self.tr("Separate L/R ON — all annotations will be prefixed on each image switch"))
        else:
            self.status(self.tr("Separate L/R OFF"))

    def _applySeparateLRMode(self):
        if not self.actions.separateLR.isChecked():  # type: ignore[attr-defined]
            return
        if not self.canvas.shapes or self.canvas.pixmap is None:
            return
        mid = self.canvas.pixmap.width() // 2
        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        changed = 0
        for shape in self.canvas.shapes:
            lbl = shape.label
            if lbl.startswith("left_") or lbl.startswith("right_"):
                continue
            pts = [[p.x(), p.y()] for p in shape.points]
            if not pts:
                continue
            mx     = sum(p[0] for p in pts) / len(pts)
            prefix = "right_" if mx <= mid else "left_"
            shape.label = prefix + lbl
            self._update_shape_color(shape)
            item = self.labelList.findItemByShape(shape)
            if item is not None:
                item.setText(
                    '{} <font color="#{:02x}{:02x}{:02x}">●</font>'.format(
                        html.escape(shape.label), *shape.fill_color.getRgb()[:3]
                    )
                )
            if self.uniqLabelList.findItemByLabel(shape.label) is None:
                uitem = self.uniqLabelList.createItemFromLabel(shape.label)
                self.uniqLabelList.addItem(uitem)
                rgb = self._get_rgb_by_label(shape.label)
                self.uniqLabelList.setItemLabel(uitem, shape.label, rgb)
            changed += 1
        if changed:
            self.canvas.update()
            self.setDirty()
        self.status(self.tr("Separate L/R: %d shape(s) renamed") % changed)

    # ── Compare view (mask / overlay panes) ───────────────────────────────────

    def _updateReferenceViews(self, *_):
        """Show/hide panes, load their images for the current file, equalise widths."""
        showMask = self.showMaskBtn.isChecked()
        showOverlay = self.showOverlayBtn.isChecked()
        showFixed = self.showFixedBtn.isChecked() and bool(self._mirror_pending)
        showHu = self.showHuBtn.isChecked()
        self.huView.setVisible(showHu)
        self.maskView.setVisible(showMask)
        self.overlayView.setVisible(showOverlay)
        self.fixedView.setVisible(showFixed)
        if self.filename:
            from labelme import mask_tools
            stem = osp.splitext(osp.basename(self.filename))[0]
            root, base = self._mask_output_dir, self.lastOpenDir
            self.maskView.setImagePath(osp.join(
                mask_tools.output_dir_for(self.filename, "masks", root, base), stem + "_mask.png"))
            self.overlayView.setImagePath(osp.join(
                mask_tools.output_dir_for(self.filename, "overlays", root, base), stem + ".png"))
            if showFixed:
                self._updateFixedView()
            if showHu:
                self._updateHuImage()
        state = (showHu, showMask, showOverlay, showFixed)
        changed = state != getattr(self, "_refPaneState", (False, False, False, False))
        self._refPaneState = state
        # only equalise when panes are toggled; keep user-dragged widths on image changes
        # title bars only matter when there is more than one pane to arrange
        for _f in self.viewSplitter.frames():
            _f.setTitleBarVisible(any(state))
        if any(state) and changed:
            n = 1 + sum(state)
            total = max(self.viewSplitter.width(), n)
            self.viewSplitter.setSizes(
                [0 if f.isHidden() else total // n for f in self.viewSplitter.frames()])
        if not self.image.isNull() and self.zoomMode != self.MANUAL_ZOOM:
            QTimer.singleShot(0, self.adjustScale)
        QTimer.singleShot(0, self._syncReferenceViews)

    def _savePaneOrder(self):
        self.settings.setValue("view/pane_order", json.dumps(self.viewSplitter.order()))

    def _syncReferenceViews(self):
        views = (self.huView, self.maskView, self.overlayView, self.fixedView)
        if all(v.isHidden() for v in views):
            return
        # image-space point at the middle of the main viewport; panes keep it centred
        center_x = center_y = 0.0
        if self.canvas.pixmap is not None:
            sc = self.canvas.scale
            off = self.canvas.offsetToCenter()
            vp = self.scrollArea.viewport()
            center_x = (self.scrollBars[Qt.Horizontal].value() + vp.width() / 2) / sc - off.x()  # type: ignore[attr-defined]
            center_y = (self.scrollBars[Qt.Vertical].value() + vp.height() / 2) / sc - off.y()  # type: ignore[attr-defined]
        args = (
            self.canvas.scale,
            getattr(self.canvas, "flip_horizontal", False),
            getattr(self.canvas, "flip_vertical", False),
            center_x,
            center_y,
        )
        for view in views:
            if not view.isHidden():
                view.syncView(*args)

    # ── HU window pane ────────────────────────────────────────────────────────

    def _refreshHuButton(self):
        self.huWindowBtn.setText(self.tr("HU: %d .. %d") % (self._hu_low, self._hu_high))

    def openHuWindowDialog(self):
        """Modeless window: the HU pane updates live while it is open."""
        if self._hu_dialog is None:
            dlg = HuWindowDialog(self._hu_low, self._hu_high, self._hu_presets, self._hu_dicom_root, self,
                                 offset=self._hu_offset)
            dlg.windowChanged.connect(self._setHuWindow)
            dlg.offsetChanged.connect(self._setHuOffset)
            dlg.presetsChanged.connect(self._huPresetsChanged)
            dlg.dicomRootRequested.connect(lambda: self.chooseDicomRoot(force=True))
            self._hu_dialog = dlg
        else:
            self._hu_dialog.setValues(self._hu_low, self._hu_high)
            self._hu_dialog.setDicomRoot(self._hu_dicom_root)
        self._hu_dialog.show()
        self._hu_dialog.raise_()
        self._hu_dialog.activateWindow()

    def _setHuWindow(self, low, high):
        self._hu_low, self._hu_high = int(low), int(high)
        self._refreshHuButton()
        if self.showHuBtn.isChecked():
            self._hu_timer.start()  # coalesce rapid changes
        if self.overlayHuCheck.isChecked():
            self._fixed_timer.start()

    def _setHuOffset(self, offset):
        self._hu_offset = int(offset)
        if self.showHuBtn.isChecked():
            self._hu_timer.start()
        if self.overlayHuCheck.isChecked():
            self._fixed_timer.start()

    def _huPresetsChanged(self, presets):
        self._hu_presets = presets
        self.settings.setValue("hu/presets", json.dumps(presets))

    def chooseDicomRoot(self, force=False):
        """Ask for the folder holding <case>/ DICOM folders. Returns True if one is set."""
        if self._hu_dicom_root and not force:
            return True
        from labelme import hu_tools
        start = self._hu_dicom_root or (osp.dirname(self.filename) if self.filename else "")
        d = get_existing_directory(
            self, self.tr("Select the DICOM root folder (contains one folder per case)"), start)
        if not d:
            return bool(self._hu_dicom_root)
        self._hu_dicom_root = d
        hu_tools.clear_cache()
        if self._hu_dialog is not None:
            self._hu_dialog.setDicomRoot(d)
        if self.showHuBtn.isChecked():
            self._updateHuImage()
        if self.overlayHuCheck.isChecked():
            self._refreshFixedView()
        return True

    def _onShowHuToggled(self, checked):
        if checked and not self._hu_dicom_root:
            if not self.chooseDicomRoot():
                self.showHuBtn.blockSignals(True)
                self.showHuBtn.setChecked(False)
                self.showHuBtn.blockSignals(False)
                return
        self._updateReferenceViews()

    def _updateHuImage(self):
        """Render the current slice with the chosen window into the HU pane."""
        if not self.showHuBtn.isChecked() or not self.filename:
            return
        from labelme import hu_tools
        try:
            QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)  # type: ignore[attr-defined]
            try:  # the first lookup in a folder scans it, which can take a few seconds
                path, why, desc = hu_tools.find_dicom(self._hu_dicom_root, self.filename, self._hu_offset)
                hu = hu_tools.load_hu(path) if path else None
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            if path is None:
                self.huView.setHuPixmap(None, self.tr("No HU image: %s") % why)
                return
        except ImportError:
            self.huView.setHuPixmap(None, self.tr("pydicom is not installed (pip install pydicom)"))
            return
        except Exception as e:
            logger.exception("HU load failed")
            self.huView.setHuPixmap(None, self.tr("Cannot read DICOM: %s") % e)
            return
        if not self.image.isNull() and (hu.shape[1], hu.shape[0]) != (self.image.width(), self.image.height()):
            self.huView.setHuPixmap(None, self.tr("DICOM size %dx%d differs from the image %dx%d") % (
                hu.shape[1], hu.shape[0], self.image.width(), self.image.height()))
            return
        arr = np.ascontiguousarray(hu_tools.window_to_uint8(hu, self._hu_low, self._hu_high))
        qimg = QtGui.QImage(arr.data, arr.shape[1], arr.shape[0], arr.shape[1], QtGui.QImage.Format_Grayscale8).copy()
        self.huView.setHuPixmap(QtGui.QPixmap.fromImage(qimg))
        self.huView.setToolTip(self.tr("HU from %s") % desc)
        self.status(self.tr("HU window %d .. %d from %s") % (self._hu_low, self._hu_high, desc), 6000)
        self._syncReferenceViews()

    def _huZoomRequest(self, delta, pos):
        """Ctrl+wheel over the HU pane: zoom keeping the image point under the cursor in place."""
        hv, c = self.huView, self.huView.canvas
        if c.pixmap.isNull():
            return
        s0 = c.scale
        off = c.offsetToCenter()
        px, py = pos.x() / s0 - off.x(), pos.y() / s0 - off.y()  # image point under the cursor
        vp = hv.viewport()
        dx = pos.x() - (hv.horizontalScrollBar().value() + vp.width() / 2)  # cursor offset from pane centre
        dy = pos.y() - (hv.verticalScrollBar().value() + vp.height() / 2)
        self.addZoom(1.1 if delta > 0 else 0.9)
        s1 = self.canvas.scale
        # the HU pane is centred on the main view's centre, so move the main view
        self._pending_main_center = (px - dx / s1, py - dy / s1)
        QTimer.singleShot(0, self._applyPendingMainCenter)
        QTimer.singleShot(60, lambda: self._applyPendingMainCenter(final=True))

    def _applyPendingMainCenter(self, final=False):
        pending = getattr(self, "_pending_main_center", None)
        if pending is None:
            return
        sc = self.canvas.scale
        off = self.canvas.offsetToCenter()
        vp = self.scrollArea.viewport()
        self.setScroll(Qt.Horizontal, (pending[0] + off.x()) * sc - vp.width() / 2)  # type: ignore[attr-defined]
        self.setScroll(Qt.Vertical, (pending[1] + off.y()) * sc - vp.height() / 2)  # type: ignore[attr-defined]
        if final:
            self._pending_main_center = None

    # ── Mirror Snap (fixed JSON review) ───────────────────────────────────────

    def _renderFixedPixmap(self):
        """Current image with its fixed JSON (or the original when unchanged) drawn the
        same way Generate Overlay draws it: polygons -> mask -> mask outlines, with the
        same label values, colours, outline thickness and "Use HU window" background.
        Done in memory; nothing is written."""
        from labelme import mask_tools, mirror_snap
        image = mask_tools._read_image(self.filename)
        if image is None:
            return None, self.tr("Cannot read image")
        orig = mirror_snap.json_path_for(self.filename, self.output_dir or None)
        fixed = self._mirror_pending.get(orig)
        src = fixed or orig
        shapes = []
        if osp.exists(src):
            try:
                with open(src, encoding="utf-8") as fh:
                    shapes = json.load(fh).get("shapes", [])
            except (OSError, ValueError):
                shapes = []
        loader, _note = self._overlayImageLoader()
        if loader is not None:
            alt = loader(self.filename)
            if alt is not None and alt.shape[:2] == image.shape[:2]:
                image = np.ascontiguousarray(alt)
        values = self._overlayLabelValues({sh.get("label", "") for sh in shapes})
        try:
            out, _skipped = mask_tools.render_overlay(
                image, shapes, values, self.overlayThicknessSpin.value(),
                label_colors.value_colors(values))
        except Exception as e:  # a malformed shape should not break the pane
            logger.exception("Fixed JSON overlay failed")
            return None, self.tr("Cannot draw fixed JSON: %s") % e
        rgb = np.ascontiguousarray(out[..., ::-1])
        h, w = rgb.shape[:2]
        pm = QtGui.QPixmap.fromImage(
            QtGui.QImage(rgb.data, w, h, 3 * w, QtGui.QImage.Format_RGB888).copy())
        if not fixed:
            painter = QtGui.QPainter(pm)
            painter.setPen(QtGui.QColor(255, 255, 255))
            painter.drawText(6, 16, str(self.tr("unchanged (no fix needed)")))
            painter.end()
        return pm, ""

    def _refreshFixedView(self, *_):
        """Redraw the Fixed JSON pane after an overlay setting changed."""
        if not self.fixedView.isHidden():
            self._updateFixedView()

    def _updateFixedView(self):
        if not self.filename:
            return
        pm, msg = self._renderFixedPixmap()
        self.fixedView.setPixmap(pm, msg)

    def _setMirrorPending(self, pending, fixed_dirs):
        self._mirror_pending = dict(pending)
        self._mirror_fixed_dirs = set(fixed_dirs)
        has = bool(self._mirror_pending)
        self.mirrorConfirmBtn.setEnabled(has)
        self.mirrorRejectBtn.setEnabled(has)
        self.showFixedBtn.setEnabled(has)
        self.showFixedBtn.blockSignals(True)
        self.showFixedBtn.setChecked(has)
        self.showFixedBtn.blockSignals(False)
        self._updateReferenceViews()

    def _clearStaleFixed(self, images, json_dir, title):
        """Delete leftover fixed/ folders (after asking). Returns False if the user declines."""
        from labelme import mirror_snap
        candidates = {
            osp.join(osp.dirname(mirror_snap.json_path_for(p, json_dir)), mirror_snap.FIXED_DIRNAME)
            for p in images
        }
        stale = sorted(d for d in candidates if osp.isdir(d))
        if stale:
            ans = QtWidgets.QMessageBox.question(
                self, title,
                self.tr("%d existing fixed/ folder(s) will be deleted and regenerated. Continue?") % len(stale))
            if ans != QtWidgets.QMessageBox.Yes:
                return False
            for d in stale:
                shutil.rmtree(d, ignore_errors=True)
        return True

    def _reviewPendingBlocked(self, title):
        if self._mirror_pending:
            QtWidgets.QMessageBox.information(
                self, title,
                self.tr("A fixed/ folder (%s) is waiting for review. Confirm or Reject it first.")
                % getattr(self, "_review_title", ""))
            return True
        return False

    def mirrorSnapOp(self):
        from labelme import mirror_snap
        if self._reviewPendingBlocked(self.tr("Mirror Snap")):
            return
        images = self._maskToolImages()
        if not images:
            return
        json_dir = self.output_dir or None
        from labelme import mask_tools
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)  # type: ignore[attr-defined]
        try:
            labels = mask_tools.collect_labels(images, json_dir)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        last_small, last_big, last_tol = getattr(self, "_mirror_last", ("", "", 2.5))
        dlg = MirrorSnapDialog(list(labels), last_small, last_big, last_tol, self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        small, big, tol = dlg.smallLabel(), dlg.bigLabel(), dlg.tolerance()
        self._mirror_last = (small, big, tol)
        if not self._clearStaleFixed(images, json_dir, self.tr("Mirror Snap")):
            return
        try:
            res = self._runWithProgress(
                self.tr("Mirror Snap"), mirror_snap.make_fixed_folder, images, big, small, json_dir=json_dir,
                tol=tol,
            )
        except Exception as e:
            logger.exception("Mirror snap failed")
            QtWidgets.QMessageBox.critical(self, self.tr("Mirror Snap"), str(e))
            return
        if res["cancelled"]:
            mirror_snap.reject_fixed(res["fixed_dirs"])
            self.status(self.tr("Mirror Snap cancelled, fixed/ removed"), 8000)
            return
        msg = self.tr("Mirror Snap: %d of %d JSON(s) changed (%d run(s) moved); %d without JSON") % (
            len(res["pending"]), res["scanned"], res["runs"], res["no_json"])
        if res["failed"]:
            msg += self.tr("; %d failed: %s") % (res["failed"], "; ".join(res["errors"][:3]))
        if not res["pending"]:
            msg += self.tr("  Nothing to fix.")
        self._review_title = "Mirror Snap"
        self._setMirrorPending(res["pending"], res["fixed_dirs"])
        self._reportResult(self.tr("Mirror Snap"), msg, bool(res["failed"]))

    def splitPolygon(self, shape, i, j):
        """Cut one polygon into two along the line between its vertices i and j."""
        if shape not in self.canvas.shapes or shape.shape_type != "polygon":
            return
        a, b = sorted((i, j))
        n = len(shape.points)
        if a == b or b - a < 2 or n - (b - a) < 2:
            self.status(self.tr("Split: those points are next to each other, pick two that are further apart"), 8000)
            return
        idx_a = list(range(a, b + 1))                      # a .. b
        idx_b = list(range(b, n)) + list(range(0, a + 1))  # b .. end, start .. a
        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        parts = []
        for idxs in (idx_a, idx_b):
            part = shape.copy()
            part.points = [QtCore.QPointF(shape.points[k]) for k in idxs]
            if len(shape.point_labels) == n:
                part.point_labels = [shape.point_labels[k] for k in idxs]
            else:
                part.point_labels = [1] * len(idxs)
            part.selected = False
            part.highlightClear()
            parts.append(part)
        pos = self.canvas.shapes.index(shape)
        self.canvas.shapes.remove(shape)
        self.remLabels([shape])
        if shape in self.canvas.selectedShapes:
            self.canvas.selectedShapes.remove(shape)
        for k, part in enumerate(parts):
            self.canvas.shapes.insert(pos + k, part)
            self.addLabel(part)
        self.canvas.hShape = self.canvas.hVertex = self.canvas.hEdge = None
        self.canvas.update()
        self.setDirty()
        self.status(self.tr("Split '%s' into two polygons (%d and %d points)") % (
            shape.label, len(parts[0].points), len(parts[1].points)), 8000)

    def _shrinkSelectedShapes(self, dlg):
        """Shrink only the selected polygon(s) of the current image, live, with undo."""
        from labelme import shrink_polygons
        selected = [sh for sh in self.canvas.selectedShapes if sh.shape_type == "polygon" and len(sh.points) >= 3]
        if not selected:
            self.status(self.tr("Shrink Polygons: no polygon selected"), 8000)
            return
        shapes = self.canvas.shapes
        # same overlap rule as the script, judged against every shape in this image
        as_dicts = [
            {"shape_type": sh.shape_type, "label": sh.label,
             "points": [[p.x(), p.y()] for p in sh.points]}
            for sh in shapes
        ]
        protected = (
            shrink_polygons.find_overlapping_points(as_dicts, dlg.ignoreLabels())
            if dlg.overlap() else {}
        )
        self.canvas._backupShapes(self.canvas.shapesBackups)
        self.canvas.shapeRedoStack.clear()
        moved = exempted = 0
        for sh in selected:
            idx = next(i for i, other in enumerate(shapes) if other is sh)
            skip = protected.get(idx, set())
            pts = shrink_polygons.shrink_points(as_dicts[idx]["points"], dlg.pixels(), skip)
            sh.points = [QtCore.QPointF(x, y) for x, y in pts]
            moved += 1
            exempted += len(skip)
        self.canvas.update()
        self.setDirty()
        msg = self.tr("Shrink Polygons: %d selected polygon(s) moved %s px") % (moved, dlg.pixels())
        if dlg.overlap():
            msg += self.tr("; %d vertex/vertices left untouched (overlap)") % exempted
        self.status(msg, 10000)

    def shrinkPolygonsOp(self):
        from labelme import mask_tools, shrink_polygons
        title = self.tr("Shrink Polygons")
        if self._reviewPendingBlocked(title):
            return
        images = self._maskToolImages()
        if not images:
            return
        json_dir = self.output_dir or None
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)  # type: ignore[attr-defined]
        try:
            labels = mask_tools.collect_labels(images, json_dir)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        n_selected = len(self.canvas.selectedShapes)
        dlg = ShrinkPolygonsDialog(list(labels), getattr(self, "_shrink_last", None), self,
                                   n_selected=n_selected)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        self._shrink_last = dlg.values()
        if dlg.selectedOnly():
            self._shrinkSelectedShapes(dlg)
            return
        if not self._clearStaleFixed(images, json_dir, title):
            return
        try:
            res = self._runWithProgress(
                title, shrink_polygons.make_fixed_folder, images, dlg.pixels(),
                labels=dlg.labels(), overlap=dlg.overlap(), ignore_labels=dlg.ignoreLabels(),
                slice_start=dlg.sliceStart(), slice_end=dlg.sliceEnd(), json_dir=json_dir,
            )
        except Exception as e:
            logger.exception("Shrink polygons failed")
            QtWidgets.QMessageBox.critical(self, title, str(e))
            return
        if res["cancelled"]:
            from labelme import mirror_snap
            mirror_snap.reject_fixed(res["fixed_dirs"])
            self.status(self.tr("Shrink Polygons cancelled, fixed/ removed"), 8000)
            return
        msg = self.tr("Shrink Polygons: %d polygon(s) moved in %d of %d JSON(s); %d without JSON") % (
            res["runs"], len(res["pending"]), res["scanned"], res["no_json"])
        if dlg.overlap():
            msg += self.tr("; %d vertex/vertices left untouched (overlap)") % res["exempted"]
        if res["skipped_range"]:
            msg += self.tr("; %d outside slice range") % res["skipped_range"]
        if res["failed"]:
            msg += self.tr("; %d failed: %s") % (res["failed"], "; ".join(res["errors"][:3]))
        if not res["pending"]:
            msg += self.tr("  Nothing to change.")
        self._review_title = "Shrink Polygons"
        self._setMirrorPending(res["pending"], res["fixed_dirs"])
        self._reportResult(title, msg, bool(res["failed"]))

    def mirrorConfirmOp(self):
        from labelme import mirror_snap
        if not self._mirror_pending:
            return
        cur = mirror_snap.json_path_for(self.filename, self.output_dir or None) if self.filename else None
        if self.dirty and cur in self._mirror_pending:
            ans = QtWidgets.QMessageBox.question(
                self, self.tr("Confirm"),
                self.tr("The current file has unsaved changes that will be lost. Continue?"))
            if ans != QtWidgets.QMessageBox.Yes:
                return
            self.setClean()
        n = mirror_snap.confirm_fixed(self._mirror_pending, self._mirror_fixed_dirs)
        self._setMirrorPending({}, set())
        if self.filename:
            self.loadFile(self.filename)
        self.status(self.tr("%s confirmed: %d JSON(s) replaced, fixed/ removed") % (getattr(self, "_review_title", ""), n), 10000)

    def mirrorRejectOp(self):
        from labelme import mirror_snap
        if not self._mirror_pending:
            return
        mirror_snap.reject_fixed(self._mirror_fixed_dirs)
        self._setMirrorPending({}, set())
        self.status(self.tr("%s rejected: fixed/ removed, originals untouched") % getattr(self, "_review_title", ""), 10000)

    def _spaceKeepsShortcut(self, widget):
        """True when Space should run Remove Selected Point instead of acting as Enter."""
        act = self.actions.removePoint  # type: ignore[attr-defined]
        space = QtGui.QKeySequence(Qt.Key_Space)  # type: ignore[attr-defined]
        return (act.isEnabled() and self.canvas.editing() and widget.window() is self
                and any(seq == space for seq in act.shortcuts()))

    def _reportResult(self, title, msg, problem):
        """Summary always goes to the status bar; a popup only when something needs
        attention (missing / unreadable / skipped files, HU fallback, errors)."""
        self.status(msg.replace("\n", "  |  "), 15000)
        if problem:
            QtWidgets.QMessageBox.warning(self, title, msg)

    def _maskToolImages(self):
        """Images the app has loaded (recursive folder scan), or the single open file."""
        if self.dirty:
            self.saveFile()
        images = list(self.imageList)
        if not images and self.filename:
            images = [self.filename]
        images = [p for p in images if osp.isfile(p)]
        if not images:
            QtWidgets.QMessageBox.information(
                self, self.tr("No images"), self.tr("Open a folder of images first."))
        return images

    def _runWithProgress(self, title, func, *args, **kwargs):
        dlg = QtWidgets.QProgressDialog(title, self.tr("Cancel"), 0, 100, self)
        dlg.setWindowTitle(title)
        dlg.setWindowModality(Qt.WindowModal)  # type: ignore[attr-defined]
        dlg.setMinimumDuration(0)
        dlg.setValue(0)

        def progress(i, total, name):
            dlg.setMaximum(max(total, 1))
            dlg.setValue(i)
            dlg.setLabelText("%s\n%d / %d  %s" % (title, i, total, name))
            QtWidgets.QApplication.processEvents()
            return not dlg.wasCanceled()

        try:
            return func(*args, progress=progress, **kwargs)
        finally:
            dlg.close()

    def _defaultMaskOutputText(self):
        """Default output location, shown for the current image (or generically)."""
        if self.filename:
            folder = osp.dirname(osp.abspath(self.filename))
            return "%s/{masks,overlays}" % folder
        return self.tr("<image folder>/{masks,overlays}")

    def _refreshMaskOutputLabel(self):
        if not hasattr(self, "maskOutputLabel"):
            return
        if self._mask_output_dir:
            text, tip = osp.basename(self._mask_output_dir.rstrip("/")) or self._mask_output_dir, self._mask_output_dir
        else:
            text, tip = self.tr("default: next to images"), self._defaultMaskOutputText()
        self.maskOutputLabel.setText(text)
        self.maskOutputLabel.setToolTip(tip)

    def _cleanableFolders(self, images):
        """Existing masks/, overlays/ and fixed/ folders for these images:
        [(path, kind)]. Checks both the default place next to the images and the
        current Output Path, so nothing is missed after changing it."""
        from labelme import mask_tools, mirror_snap
        json_dir = self.output_dir or None
        roots = {""}
        if self._mask_output_dir:
            roots.add(self._mask_output_dir)
        found = {}
        for p in images:
            for root in roots:
                for kind in (mask_tools.MASKS_DIRNAME, mask_tools.OVERLAYS_DIRNAME):
                    found.setdefault(osp.normpath(
                        mask_tools.output_dir_for(p, kind, root, self.lastOpenDir)), kind)
            found.setdefault(osp.normpath(osp.join(
                osp.dirname(mirror_snap.json_path_for(p, json_dir)), mirror_snap.FIXED_DIRNAME)),
                mirror_snap.FIXED_DIRNAME)
        return [(d, k) for d, k in sorted(found.items()) if osp.isdir(d)]

    def cleanFolderOp(self):
        """Pick and delete the extra folders labelme made (masks/, overlays/, fixed/)."""
        title = self.tr("Clean Folder")
        images = list(self.imageList) or ([self.filename] if self.filename else [])
        if not images:
            QtWidgets.QMessageBox.information(
                self, self.tr("No images"), self.tr("Open a folder of images first."))
            return
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)  # type: ignore[attr-defined]
        try:
            pending_dirs = {osp.normpath(d) for d in self._mirror_fixed_dirs} if self._mirror_pending else set()
            entries = []
            for d, kind in self._cleanableFolders(images):
                count = sum(len(files) for _r, _d, files in os.walk(d))
                if d in pending_dirs:
                    kind += self.tr(", review pending")
                entries.append((d, kind, count))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not entries:
            self.status(self.tr("Clean Folder: no masks/, overlays/ or fixed/ folders found"), 8000)
            return
        dlg = CleanFolderDialog(entries, self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        removed, errors = 0, []
        for d in dlg.selected():
            try:
                shutil.rmtree(d)
                removed += 1
            except OSError as e:
                errors.append("%s: %s" % (d, e))
        if self._mirror_pending:
            # drop review entries whose fixed/ file is gone
            pending = {o: f for o, f in self._mirror_pending.items() if osp.exists(f)}
            if pending != self._mirror_pending:
                self._setMirrorPending(pending, {d for d in self._mirror_fixed_dirs if osp.isdir(d)})
        self._updateReferenceViews()
        msg = self.tr("Clean Folder: %d folder(s) deleted") % removed
        if errors:
            msg += self.tr("\n%d could not be deleted:\n%s") % (len(errors), "\n".join(errors[:5]))
        self._reportResult(title, msg, bool(errors))

    def chooseMaskOutputPath(self):
        """Small dialog: shows the current/default output path, lets you browse or reset."""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(self.tr("Mask / overlay output path"))
        dlg.setMinimumWidth(560)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(QtWidgets.QLabel(self.tr("Default: next to each image, in its own masks/ and overlays/ folders.")))
        default = QtWidgets.QLineEdit(self._defaultMaskOutputText())
        default.setReadOnly(True)
        default.setEnabled(False)
        lay.addWidget(default)
        lay.addWidget(QtWidgets.QLabel(self.tr("Custom output folder (leave empty for default):")))
        row = QtWidgets.QHBoxLayout()
        edit = QtWidgets.QLineEdit(self._mask_output_dir)
        edit.setPlaceholderText(self.tr("default (next to images)"))
        browse = QtWidgets.QPushButton(self.tr("Browse..."))
        reset = QtWidgets.QPushButton(self.tr("Reset to default"))

        def _browse():
            start = edit.text() or (osp.dirname(self.filename) if self.filename else "")
            d = get_existing_directory(dlg, self.tr("Select output folder"), start)
            if d:
                edit.setText(d)

        browse.clicked.connect(_browse)
        reset.clicked.connect(edit.clear)
        row.addWidget(edit, 1)
        row.addWidget(browse)
        row.addWidget(reset)
        lay.addLayout(row)
        lay.addWidget(QtWidgets.QLabel(self.tr(
            "With a custom folder, files go directly into <folder>/masks/ and <folder>/overlays/\n"
            "(no subfolders). Images with the same file name in different folders will collide.")))
        box = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay.addWidget(box)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        self._mask_output_dir = osp.abspath(edit.text().strip()) if edit.text().strip() else ""
        self._refreshMaskOutputLabel()
        self._updateReferenceViews()

    def _askMaskLabelValues(self, images, json_dir):
        """Show the label -> mask value dialog. Returns {label: value} or None if cancelled."""
        from labelme import mask_tools
        QtWidgets.QApplication.setOverrideCursor(Qt.WaitCursor)  # type: ignore[attr-defined]
        try:
            labels = mask_tools.collect_labels(images, json_dir)
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if not labels:
            return {}  # nothing annotated: masks will be black
        defaults = mask_tools.default_label_values(labels)
        try:
            saved = json.loads(self.settings.value("mask/label_values", "{}") or "{}")
        except (ValueError, TypeError):
            saved = {}
        for label in labels:
            if defaults[label] is None and saved.get(label):
                defaults[label] = int(saved[label])
        dlg = MaskLabelDialog(labels, defaults, self)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return None
        values = dlg.values()
        # remember values the user had to supply so reruns stay consistent
        saved.update({l: v for l, v in values.items() if mask_tools.default_label_values([l])[l] is None})
        self.settings.setValue("mask/label_values", json.dumps(saved))
        return values

    def _overlayImageLoader(self):
        """(loader, note) for the "Use HU window" option of Generate Overlay; loader is
        None when the PNG itself should be used."""
        from labelme import hu_tools
        if not self.overlayHuCheck.isChecked():
            return None, ""
        if hu_tools.is_default_window(self._hu_low, self._hu_high):
            return None, self.tr("HU: no custom window set, used the normal images")
        if not self._hu_dicom_root:
            return None, self.tr("HU: no DICOM folder set (HU window dialog), used the normal images")
        return hu_tools.make_image_loader(
            self._hu_dicom_root, self._hu_low, self._hu_high, self._hu_offset), ""

    def _overlayLabelValues(self, labels):
        """{label: mask value} as Generate Mask would use them: the values of this
        session's last mask run, else label_config defaults plus values remembered from
        the mask value dialog. Labels still without a value get an unused one, so they
        show up in the Fixed JSON pane instead of silently disappearing."""
        from labelme import mask_tools
        last = getattr(self, "_last_mask_label_values", None) or {}
        values = mask_tools.default_label_values(labels)
        try:
            saved = json.loads(self.settings.value("mask/label_values", "{}") or "{}")
        except (ValueError, TypeError):
            saved = {}
        for label in labels:
            if last.get(label):
                values[label] = int(last[label])
            elif values[label] is None and saved.get(label):
                values[label] = int(saved[label])
        used = {v for v in values.values() if v}
        free = (v for v in range(1, 256) if v not in used)
        for label in sorted(l for l, v in values.items() if not v):
            values[label] = next(free, 255)
        return values

    def _runMaskGeneration(self, images, title):
        """Run mask generation with progress. Returns (result, summary) or (None, None) on error."""
        from labelme import mask_tools
        json_dir = self.output_dir if self.output_dir else None
        label_values = self._askMaskLabelValues(images, json_dir)
        if label_values is None:
            return None, None
        try:
            res = self._runWithProgress(
                self.tr("Generating masks"), mask_tools.generate_masks, images,
                json_dir=json_dir, label_values=label_values,
                out_root=self._mask_output_dir, base_dir=self.lastOpenDir,
            )
        except Exception as e:
            logger.exception("Generate mask failed")
            QtWidgets.QMessageBox.critical(self, title, str(e))
            return None, None
        res["label_values"] = label_values
        self._last_mask_label_values = dict(label_values)  # Fixed JSON pane uses the same values
        msg = self.tr("Masks: %d of %d written (%d black, no JSON) in %d masks/ folder(s)") % (
            res["written"], res["total"], res["black"], len(res["out_dirs"]))
        if res["failed"]:
            msg += self.tr("  %d image(s) unreadable") % res["failed"]
        if res["skipped_labels"]:
            msg += self.tr("  Unmapped labels skipped: %s") % ", ".join(sorted(res["skipped_labels"]))
        if res["collisions"]:
            msg += self.tr("  %d image(s) skipped: same file name already written to the flat output folder") % len(res["collisions"])
        return res, msg

    @staticmethod
    def _maskProblem(res):
        """Masks missing or labels left out (images without a JSON get a black mask: normal)."""
        return bool(res["failed"] or res["collisions"] or res["skipped_labels"])

    def generateMasksOp(self):
        images = self._maskToolImages()
        if not images:
            return
        title = self.tr("Generate Mask")
        res, msg = self._runMaskGeneration(images, title)
        if res is None:
            return
        if res["cancelled"]:
            msg = self.tr("Cancelled. ") + msg
        self._updateReferenceViews()
        self._reportResult(title, msg, self._maskProblem(res))

    def generateOverlayOp(self):
        """Always regenerate masks first, then draw overlays from those fresh masks."""
        from labelme import mask_tools
        images = self._maskToolImages()
        if not images:
            return
        title = self.tr("Generate Overlay")
        maskRes, maskMsg = self._runMaskGeneration(images, title)
        if maskRes is None:
            return
        if maskRes["cancelled"]:
            self._updateReferenceViews()
            self._reportResult(title, self.tr("Cancelled during mask generation. ") + maskMsg,
                               self._maskProblem(maskRes))
            return
        # optional: draw on the HU-windowed DICOM instead of the PNG
        image_loader, hu_note = self._overlayImageLoader()
        try:
            res = self._runWithProgress(
                self.tr("Generating overlays"), mask_tools.generate_overlays, images,
                thickness=self.overlayThicknessSpin.value(),
                out_root=self._mask_output_dir, base_dir=self.lastOpenDir,
                value_map=label_colors.value_colors(maskRes.get("label_values") or {}),
                image_loader=image_loader,
            )
        except Exception as e:
            logger.exception("Generate overlay failed")
            QtWidgets.QMessageBox.critical(self, title, str(e))
            return
        msg = self.tr("Overlays: %d of %d written, %d without a mask in %d overlays/ folder(s)") % (
            res["written"], res["total"], res["missing_masks"], len(res["out_dirs"]))
        if res["failed"]:
            msg += self.tr("  %d unreadable") % res["failed"]
        if res["collisions"]:
            msg += self.tr("  %d skipped (duplicate file name)") % len(res["collisions"])
        if image_loader is not None:
            hu_note = self.tr("HU window %d .. %d used for %d image(s)") % (self._hu_low, self._hu_high, res["hu_used"])
            if res["hu_fallback"]:
                hu_note += self.tr(", %d fell back to the normal image (no matching DICOM)") % res["hu_fallback"]
        # asked for the HU window but (some) images could not use it
        hu_problem = bool(hu_note) if image_loader is None else bool(res["hu_fallback"])
        if hu_note:
            msg += "\n" + hu_note
        if res["cancelled"]:
            msg = self.tr("Cancelled. ") + msg
        msg = maskMsg + "\n" + msg
        self._updateReferenceViews()
        problem = (self._maskProblem(maskRes) or hu_problem
                   or res["missing_masks"] or res["failed"] or res["collisions"])
        self._reportResult(title, msg, bool(problem))

    def separateLRFolderOp(self):
        if self.dirty:
            self.saveFile()
        label_file = self._current_label_file()
        if not label_file:
            self.status(self.tr("Separate L/R folder: no file loaded"))
            return
        ann_dir = osp.dirname(label_file)
        total = 0
        files = sorted(f for f in os.listdir(ann_dir) if f.endswith(".json"))
        for fname in files:
            fpath = osp.join(ann_dir, fname)
            with open(fpath, encoding="utf-8") as fh:
                data = json.load(fh)
            mid     = data.get("imageWidth", 512) // 2
            changed = 0
            for shape in data.get("shapes", []):
                lbl = shape.get("label", "")
                if lbl.startswith("left_") or lbl.startswith("right_"):
                    continue
                pts = shape.get("points", [])
                if not pts:
                    continue
                mx     = sum(p[0] for p in pts) / len(pts)
                prefix = "right_" if mx <= mid else "left_"
                shape["label"] = prefix + lbl
                changed += 1
            if changed:
                with open(fpath, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
                total += changed
        self.status(
            self.tr("Separate L/R folder: %d shape(s) renamed across %d file(s)") % (total, len(files))
        )
        if self.filename:
            self.loadFile(self.filename)
