import shutil
from enum import Enum
from pathlib import Path
from typing import override

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from apic_studio import __version__
from apic_studio.services import AssetConverter, DCCBridge, PoolManager
from apic_studio.ui.dialogs import (
    AddPythonScriptDialog,
    BackupDialog,
    CreatePoolDialog,
    DeletePoolDialog,
    ExportMaterialDialog,
    ExportModelDialog,
    ExportNukeDialog,
    ExportRenderSettingsDialog,
    HelpDialog,
    ImportModelsDialog,
    ProgressDialog,
    SettingsDialog,
    files_dialog,
    folder_dialog,
)
from apic_studio.ui.lines import VLine
from apic_studio.ui.log_viewer import LogViewer
from shared.logger import Logger
from shared.utils import sanitize_string

from .buttons import ConnectionButton, IconButton, SidebarButton
from .lines import HLine
from .searchbar import Searchbar
from .tag_filter import TagFilterButton

SIDEBAR_STYLE = """
QWidget{
    background-color: rgb(38,38,38);
    color: rgb(255,255,255);
}

QPushButton{
    background-color: none;
    border-radius: 5px;
}

QPushButton::hover{
    background-color: rgb(235, 177, 52);
}

QPushButton::checked{
    background-color: rgb(235, 177, 52);
}
"""

TOOLBAR_STYLE = """
QWidget{
    background-color: rgb(50,50,50);
}

QComboBox{
    combobox-popup: 0;
}

"""

STATUSBAR_STYLE = """
QWidget{
    background-color: rgb(50,50,50);
}


QLabel{
    font-size: 8pt;
    color: white;
}
"""


class ToolbarDirection(Enum):
    Horizontal = 0
    Vertical = 1


class Toolbar(QWidget):
    def __init__(
        self,
        direction: ToolbarDirection,
        thickness: int,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.direction = direction
        self.thickness = thickness

        self.setStyleSheet(TOOLBAR_STYLE)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.init_widgets()
        self.init_layouts()
        self.init_signals()

    def init_widgets(self):
        if self.direction == ToolbarDirection.Horizontal:
            self.setFixedHeight(self.thickness)
        elif self.direction == ToolbarDirection.Vertical:
            self.setFixedWidth(self.thickness)

    def init_layouts(self) -> None:
        if self.direction == ToolbarDirection.Horizontal:
            self.main_layout: QHBoxLayout | QVBoxLayout = QHBoxLayout(self)
            self.main_layout.setContentsMargins(2, 2, 2, 2)
            return

        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(2, 2, 2, 2)

    def init_signals(self):
        pass

    def add_widgets(self, widgets: list[QWidget], stretch: bool = True):
        for widget in widgets:
            self.main_layout.addWidget(widget)

        if stretch:
            self.main_layout.addStretch()

    def add_widget(self, widget: QWidget):
        self.main_layout.addWidget(widget)


class Sidebar(Toolbar):
    def __init__(self, width: int, parent: QWidget | None = None):
        super().__init__(ToolbarDirection.Vertical, width, parent)
        self.setStyleSheet(SIDEBAR_STYLE)
        self.buttons = (
            self.textures,
            self.materials,
            self.models,
            self.apic_models,
            self.lightsets,
            self.hdris,
            self.utilities,
            self.nuke,
            self.help,
            self.about,
            self.settings_btn,
        )
        self.mode = {
            "materials": self.materials,
            "models": self.models,
            "apic_models": self.apic_models,
            "lightsets": self.lightsets,
            "hdris": self.hdris,
            "textures": self.textures,
            "utilities": self.utilities,
            "nuke": self.nuke,
        }

    @override
    def init_widgets(self):
        super().init_widgets()

        size = 30
        btn_size = (size, size)
        icon_size = btn_size

        self.materials = SidebarButton(btn_size)
        self.materials.set_icon(":icons/tabler-icon-crystal-ball.png", icon_size)
        self.materials.set_tooltip("Materials")
        self.materials.activated.connect(self.highlight_modes)

        self.models = SidebarButton(btn_size)
        self.models.set_icon(":icons/tabler-icon-box.png", icon_size)
        self.models.set_tooltip("Models")
        self.models.activated.connect(self.highlight_modes)

        self.apic_models = SidebarButton(btn_size)
        self.apic_models.set_icon(":icons/tabler-icon-box-apic.png", icon_size)
        self.apic_models.set_tooltip("Apic Models")
        self.apic_models.activated.connect(self.highlight_modes)

        self.lightsets = SidebarButton(btn_size)
        self.lightsets.set_icon(":icons/tabler-icon-lamp.png", icon_size)
        self.lightsets.set_tooltip("Lightsets")
        self.lightsets.activated.connect(self.highlight_modes)

        self.hdris = SidebarButton(btn_size)
        self.hdris.set_icon(":icons/tabler-icon-bulb.png", icon_size)
        self.hdris.set_tooltip("HDRIs")
        self.hdris.activated.connect(self.highlight_modes)

        self.textures = SidebarButton(btn_size)
        self.textures.set_icon(":icons/tabler-icon-texture.png", icon_size)
        self.textures.set_tooltip("Textures")
        self.textures.activated.connect(self.highlight_modes)

        self.utilities = SidebarButton(btn_size)
        self.utilities.set_icon(":icons/tabler-icon-script.png", icon_size)
        self.utilities.set_tooltip("Utilities")
        self.utilities.activated.connect(self.highlight_modes)

        self.nuke = SidebarButton(btn_size)
        self.nuke.set_icon(":icons/nuke-logo.png", icon_size)
        self.nuke.set_tooltip("Nuke")
        self.nuke.activated.connect(self.highlight_modes)

        self.help = SidebarButton(btn_size, checkable=False)
        self.help.set_icon(":icons/tabler-icon-help.png", icon_size)
        self.help.set_tooltip("Help")
        self.help.clicked.connect(self.open_help)

        self.about = SidebarButton(btn_size, checkable=False)
        self.about.set_icon(":icons/tabler-icon-info-circle.png", icon_size)
        self.about.set_tooltip("About Apic Studio")
        self.about.clicked.connect(self.open_about)

        self.settings_btn = SidebarButton(btn_size, checkable=False)
        self.settings_btn.set_icon(":icons/tabler-icon-settings.png", icon_size)
        self.settings_btn.set_tooltip("Settings")
        self.settings_btn.clicked.connect(self.open_settings)

        self.conn_btn = ConnectionButton()

    def open_settings(self):
        SettingsDialog(self.window()).exec()

    def open_help(self):
        HelpDialog(self.window()).exec()

    def open_about(self):
        QMessageBox.about(
            self.window(),
            "About Apic Studio",
            f"<b>Apic Studio</b> {__version__}<br>An asset browser for Cinema 4D.",
        )

    @override
    def init_layouts(self) -> None:
        super().init_layouts()
        self.main_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self.main_layout.addWidget(self.textures)
        self.main_layout.addWidget(self.materials)
        self.main_layout.addWidget(self.models)
        self.main_layout.addWidget(self.apic_models)
        self.main_layout.addWidget(self.lightsets)
        self.main_layout.addWidget(self.hdris)
        self.main_layout.addWidget(self.utilities)
        self.main_layout.addWidget(self.nuke)
        self.main_layout.addStretch()
        self.main_layout.addWidget(self.help)
        self.main_layout.addWidget(self.about)
        self.main_layout.addWidget(self.settings_btn)
        self.main_layout.addWidget(HLine())
        self.main_layout.addWidget(self.conn_btn)

    def highlight_modes(self, button: SidebarButton | str):
        for btn in self.buttons:
            btn.setChecked(False)

        if isinstance(button, SidebarButton):
            button.setChecked(True)
        else:
            self.mode[button].setChecked(True)


class Status:
    LoadingUI = "Loading UI"
    LoadingAssets = "Loading Assets"
    Idle = "Idle"


class Statusbar(Toolbar):
    # Logger callbacks fire from worker threads (connection, ping, copy tasks).
    # Emitting a signal hands the update back to the GUI thread instead of
    # touching widgets directly.
    log_received = Signal(str, str)

    # info messages clear themselves, warnings and errors stay until dismissed
    CLEAR_AFTER_MS = 6000
    STICKY_LEVELS = ("Warning", "Error", "Exception", "Critical Error")

    def __init__(
        self,
        thickness: int,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(direction, thickness, parent)
        self.thickness = thickness
        self.setStyleSheet(STATUSBAR_STYLE)
        self.logs = LogViewer()

    @override
    def init_widgets(self):
        super().init_widgets()
        self.info = QLineEdit("")
        self.info.setReadOnly(True)
        self.info.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.info.setCursorPosition(0)
        self.info.setMinimumWidth(20)

        self.logs_btn = QPushButton("Logs")
        self.logs_btn.setToolTip("Show the log viewer")

        self.clear_btn = QPushButton("×")
        self.clear_btn.setFixedWidth(20)
        self.clear_btn.setToolTip("Clear message")

        self._clear_timer = QTimer(self)
        self._clear_timer.setSingleShot(True)

    @override
    def init_layouts(self) -> None:
        super().init_layouts()
        self.main_layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.main_layout.setContentsMargins(0, 0, 10, 0)

        self.main_layout.addWidget(self.info)
        self.main_layout.addWidget(self.clear_btn)
        self.main_layout.addWidget(self.logs_btn)

    @override
    def init_signals(self) -> None:
        super().init_signals()
        self.log_received.connect(self.update_info)
        Logger.register_callback(self.log_received.emit)
        self.clear_btn.clicked.connect(lambda: self.update_info("Clear", ""))
        self._clear_timer.timeout.connect(lambda: self.update_info("Clear", ""))
        self.logs_btn.clicked.connect(self.show_logs)

    def update_info(self, level: str, text: str) -> None:
        if level != "Clear" and not text:
            return

        self.info.setText(text)
        # long messages get cut off in the bar
        self.info.setToolTip(text)

        if level == "Clear" or level in self.STICKY_LEVELS:
            self._clear_timer.stop()
        else:
            self._clear_timer.start(self.CLEAR_AFTER_MS)

        try:
            if level == "Info":
                self.info.setStyleSheet("QLineEdit {background-color: rgb(50,100,50);}")
            elif level == "Warning":
                self.info.setStyleSheet(
                    "QLineEdit {background-color: rgb(100,100,50);}"
                )
            elif level in ("Error", "Exception", "Critical Error"):
                self.info.setStyleSheet("QLineEdit {background-color: rgb(100,50,50);}")
            elif level == "Clear":
                self.info.setStyleSheet("QLineEdit {background-color: rgb(50,50,50);}")
        except Exception:
            pass

        self.info.setCursorPosition(0)

    def update_status(self, status: Status):
        pass

    def show_logs(self):
        self.logs.show()


class LabledToolbar(Toolbar):
    def __init__(
        self,
        label: str,
        thickness: int = 30,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        self.label_str = label
        super().__init__(direction, thickness, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.label = QLabel(self.label_str)
        self.label.setStyleSheet("font-size: 20px;")
        self.label.setContentsMargins(5, 0, 5, 0)

    @override
    def init_layouts(self):
        super().init_layouts()
        self.add_widget(self.label)

    @override
    def init_signals(self):
        super().init_signals()


class AssetToolbar(LabledToolbar):
    add = Signal()
    remove = Signal()
    open = Signal()
    pool_changed = Signal(Path)
    asset_changed = Signal(Path)
    force_refresh = Signal(Path)
    search_text_changed = Signal(tuple)
    tag_filter_changed = Signal(Path)

    def __init__(
        self,
        label: str,
        pool: PoolManager,
        dcc: DCCBridge,
        thickness: int = 30,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        self.pool = pool
        self.dcc = dcc
        super().__init__(label, thickness, direction, parent)

    @override
    def init_widgets(self) -> None:
        super().init_widgets()
        self.dropdown = QComboBox()
        self.dropdown.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        self.dropdown.setMaxVisibleItems(15)
        self._pools: dict[str, Path] = {}

        size = (30, 30)
        self.add_folder = IconButton(size)
        self.add_folder.set_icon(":icons/tabler-icon-folder-plus.png")
        self.add_folder.set_tooltip("Create new pool")
        self.remove_folder = IconButton(size)
        self.remove_folder.set_icon(":icons/tabler-icon-folder-minus.png")
        self.remove_folder.set_tooltip("Delete current pool")
        self.open_folder = IconButton(size)
        self.open_folder.set_icon(":icons/tabler-icon-folder-open.png")
        self.open_folder.set_tooltip("Open pool in explorer")

        # subclasses place it next to their searchbar
        self.tag_filter = TagFilterButton()

    @override
    def init_layouts(self):
        super().init_layouts()
        self.main_layout.addWidget(self.dropdown)
        self.main_layout.addWidget(self.add_folder)
        self.main_layout.addWidget(self.remove_folder)
        self.main_layout.addWidget(self.open_folder)
        self.main_layout.addWidget(VLine())

    @override
    def init_signals(self):
        super().init_signals()
        self.add_folder.clicked.connect(lambda: self.add.emit())
        self.remove_folder.clicked.connect(lambda: self.remove.emit())
        self.open_folder.clicked.connect(lambda: self.open.emit())
        self.add_folder.clicked.connect(self.open_add_dialog)
        self.remove_folder.clicked.connect(self.open_delete_dialog)
        self.open_folder.clicked.connect(lambda: self.pool.open_dir(self.current_pool))
        self.dropdown.currentTextChanged.connect(
            lambda: self.pool_changed.emit(self.current_pool)
        )
        self.tag_filter.changed.connect(
            lambda: self.tag_filter_changed.emit(self.current_pool)
        )

    def search_text(self) -> str:
        searchbar = getattr(self, "searchbar", None)
        return searchbar.searchbar.text() if searchbar else ""

    @property
    def current_pool(self) -> Path:
        text = self.dropdown.currentText()
        return self._pools.get(text, Path())

    def open_add_dialog(self):
        create_dialog = CreatePoolDialog(self.window())
        create_dialog.pool_created.connect(self.new_pool)
        create_dialog.exec()

    def new_pool(self, data: tuple[str, Path]):
        name, path = data
        name, path = self.pool.new(name, path)

        self.dropdown.addItem(name)
        self.dropdown.setCurrentText(name)
        self._pools[name] = path
        self.pool_changed.emit(self.current_pool)

    def open_delete_dialog(self):
        pool_name = self.dropdown.currentText()
        if not pool_name:
            Logger.warning("No pool selected to delete.")
            return

        dialog = DeletePoolDialog(pool_name, self.window())

        def on_delete():
            self.pool.delete(self.current_pool)
            self.load_pools()
            self.pool_changed.emit(self.current_pool)

        dialog.pool_deleted.connect(on_delete)
        dialog.exec()

    def load_pools(self):
        self.blockSignals(True)
        try:
            self.dropdown.clear()

            items = self.pool.get()
            items_list = tuple(items.keys())
            self.dropdown.addItems(items_list)
            self._pools = items

            if self.dropdown.count() == 0:
                return

            max_item_width = max(
                self.dropdown.fontMetrics().horizontalAdvance(item)
                for item in [
                    self.dropdown.itemText(i) for i in range(self.dropdown.count())
                ]
            )
            self.dropdown.setMinimumWidth(max_item_width + 50)
        finally:
            self.blockSignals(False)

    def set_current_pool(self, pool: str, blockSignals: bool = False):
        if blockSignals:
            self.blockSignals(True)
        self.dropdown.setCurrentText(pool)
        if blockSignals:
            self.blockSignals(False)


class MultiToolbar(QWidget):
    def __init__(
        self,
        direction: ToolbarDirection,
        multibars: dict[str, AssetToolbar],
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.multibars = multibars
        self.direction = direction
        self.thickness = (
            next(iter(self.multibars.values())).thickness if len(multibars) > 0 else 30
        )
        self.current: AssetToolbar

        self.init_widgets()
        self.init_layouts()
        self.init_signals()

    def init_widgets(self):
        if self.direction == ToolbarDirection.Horizontal:
            self.setFixedHeight(self.thickness)
        elif self.direction == ToolbarDirection.Vertical:
            self.setFixedWidth(self.thickness)

    def init_layouts(self):
        self.main_layout = QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

    def init_signals(self):
        pass

    def _clear_layout(self):
        while self.main_layout.count():
            widget = self.main_layout.takeAt(0).widget()
            widget.setParent(None)

    def set_current_view(self, toolbar_id: str) -> Toolbar | None:
        if toolbar_id not in self.multibars:
            return None

        self._clear_layout()
        self.current = self.multibars[toolbar_id]
        self.current.load_pools()
        self.main_layout.addWidget(self.current)

        return self.current


class ModelToolbar(AssetToolbar):
    def __init__(
        self,
        pool: PoolManager,
        dcc: DCCBridge,
        label: str = "Models",
        thickness: int = 40,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(label, pool, dcc, thickness, direction, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.export_btn = IconButton((30, 30))
        self.export_btn.set_icon(":icons/tabler-icon-package-export.png")
        self.export_btn.set_tooltip("Export model")

        self.import_btn = IconButton((30, 30))
        self.import_btn.set_icon(":icons/tabler-icon-file-import.png")
        self.import_btn.set_tooltip("Import model")

        self.backup_btn = IconButton((30, 30))
        self.backup_btn.set_icon(":icons/tabler-icon-archive.png")
        self.backup_btn.set_tooltip("Show archive")

        self.refresh_btn = IconButton((30, 30))
        self.refresh_btn.set_icon(":icons/tabler-icon-reload.png")
        self.refresh_btn.set_tooltip("Refresh pool")

        self.searchbar = Searchbar(max_width=None)

    @override
    def init_layouts(self):
        super().init_layouts()

        self.add_widgets(
            [
                self.export_btn,
                self.import_btn,
                self.backup_btn,
                VLine(),
                self.refresh_btn,
                VLine(),
                self.tag_filter,
                self.searchbar,
            ],
            stretch=False,
        )

    @override
    def init_signals(self):
        super().init_signals()
        self.export_btn.clicked.connect(self.export_dialog)
        self.import_btn.clicked.connect(self.import_dialog)
        self.refresh_btn.clicked.connect(
            lambda: self.force_refresh.emit(self.current_pool)
        )
        self.backup_btn.clicked.connect(self.backup_dialog)
        self.searchbar.text_changed.connect(self.on_search)

    def backup_dialog(self):
        dialog = BackupDialog(self.current_pool, self.window())
        dialog.imported.connect(lambda x: self.dcc.c4d.models_import(x))
        dialog.opened.connect(lambda x: self.dcc.c4d.file_open(x))
        dialog.referenced.connect(lambda x: self.dcc.c4d.models_reference(x))
        dialog.exec()

    def export_dialog(self):
        dialog = ExportModelDialog(self.window())
        dialog.finished.connect(self.on_export_dialog_finished)
        dialog.exec()

    def import_dialog(self):
        folder = folder_dialog("Select Folder to search for .c4d", self.window())
        if not folder:
            return

        assets = AssetConverter.crawl_assets(Path(folder))

        dialog = ImportModelsDialog(assets, self.window())
        dialog.finished.connect(self.on_import)
        dialog.exec()

    def on_import(self, assets: list[Path]):
        if not assets:
            return

        prog = ProgressDialog("Copying Models...", 0, len(assets), self.window())
        self.ac = AssetConverter(self.current_pool)
        self.ac.progress.connect(prog.setValue)
        self.ac.finished.connect(prog.close)
        self.ac.finished.connect(lambda: self.force_refresh.emit(self.current_pool))

        task = self.ac.create_assets_from_files(assets)
        if not task:
            return

        prog.canceled.connect(task.stop)
        prog.show()

    def on_search(self, text: str):
        self.search_text_changed.emit((self.current_pool, text))

    def on_export_dialog_finished(self, data: ExportModelDialog.Data):
        if not self.current_pool:
            Logger.error("No current pool selected for export.")
            return

        name = data.name
        ext = data.ext
        export_type = data.export_type
        copy_textures = data.copy_textures

        file_dir = self.current_pool / name
        file_dir.mkdir(parents=True, exist_ok=True)
        file_path = file_dir / f"{name}.{ext}"

        if export_type == ExportModelDialog.ExportType.SAVE:
            self.dcc.c4d.save_as(file_path, globalize_textures=data.globalize_textures)
        elif export_type == ExportModelDialog.ExportType.EXPORT:
            self.dcc.c4d.models_export_selected(
                file_path, globalize_textures=data.globalize_textures
            )

        self.force_refresh.emit(self.current_pool)

        if copy_textures:
            self.dcc.c4d.repath_textures(file_path)


class MaterialToolbar(AssetToolbar):
    render_previews = Signal()

    def __init__(
        self,
        pool: PoolManager,
        dcc: DCCBridge,
        label: str = "Materials",
        thickness: int = 40,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(label, pool, dcc, thickness, direction, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.export_btn = IconButton((30, 30))
        self.export_btn.set_icon(":icons/tabler-icon-package-export.png")
        self.export_btn.set_tooltip("Export materials")

        self.render_btn = IconButton((30, 30))
        self.render_btn.set_icon(":icons/tabler-icon-photo.png")
        self.render_btn.set_tooltip("Render previews")

        self.backup_btn = IconButton((30, 30))
        self.backup_btn.set_icon(":icons/tabler-icon-archive.png")
        self.backup_btn.set_tooltip("Show archive")

        self.refresh_btn = IconButton((30, 30))
        self.refresh_btn.set_icon(":icons/tabler-icon-reload.png")
        self.refresh_btn.set_tooltip("Refresh pool")

        self.searchbar = Searchbar(max_width=None)

    @override
    def init_layouts(self):
        super().init_layouts()

        self.add_widgets(
            [
                self.export_btn,
                self.render_btn,
                self.backup_btn,
                VLine(),
                self.refresh_btn,
                VLine(),
                self.tag_filter,
                self.searchbar,
            ],
            stretch=False,
        )

    @override
    def init_signals(self):
        super().init_signals()
        self.export_btn.clicked.connect(self.export_dialog)
        self.refresh_btn.clicked.connect(
            lambda: self.force_refresh.emit(self.current_pool)
        )
        self.render_btn.clicked.connect(self.render_previews.emit)
        self.backup_btn.clicked.connect(self.backup_dialog)
        self.searchbar.text_changed.connect(self.on_search)

    def export_dialog(self):
        res = self.dcc.c4d.materials_list()
        if self.dcc.c4d.is_err(res) or not res.data:
            Logger.error("Failed to get materials.list")
            return

        dialog = ExportMaterialDialog(res.data.get("materials", []), self.window())
        dialog.finished.connect(self.on_export_dialog_finished)
        dialog.exec()

    def backup_dialog(self):
        dialog = BackupDialog(self.current_pool, self.window(), allow_reference=False)
        dialog.imported.connect(lambda x: self.dcc.c4d.models_import(x))  # type: ignore
        dialog.opened.connect(lambda x: self.dcc.c4d.file_open(x))  # type: ignore
        dialog.exec()

    def on_export_dialog_finished(self, data: ExportMaterialDialog.Data):
        if not self.current_pool:
            Logger.error("No current pool selected for export.")
            return

        mtl_paths: list[Path] = []
        for mtl in data.materials:
            mtl = sanitize_string(mtl)
            file_dir = self.current_pool / mtl
            file_dir.mkdir(parents=True, exist_ok=True)
            file_path = file_dir / f"{mtl}.{data.ext}"
            mtl_paths.append(file_path)

        self.dcc.c4d.materials_export(
            data.materials,
            self.current_pool,
            globalize_tetxures=data.globalize_textures,
        )

        self.force_refresh.emit(self.current_pool)

        if data.copy_textures:
            self.dcc.c4d.batch_repath_textures(mtl_paths)

    def on_search(self, text: str):
        self.search_text_changed.emit((self.current_pool, text))


class HdriToolbar(AssetToolbar):
    def __init__(
        self,
        pool: PoolManager,
        dcc: DCCBridge,
        label: str = "Hdris",
        thickness: int = 40,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(label, pool, dcc, thickness, direction, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.import_btn = IconButton((30, 30))
        self.import_btn.set_icon(":icons/tabler-icon-file-import.png")
        self.import_btn.set_tooltip("Import HDRIs")

        self.refresh_btn = IconButton((30, 30))
        self.refresh_btn.set_icon(":icons/tabler-icon-reload.png")
        self.refresh_btn.set_tooltip("Refresh pool")

        self.searchbar = Searchbar(max_width=None)

    @override
    def init_layouts(self):
        super().init_layouts()
        self.add_widgets(
            [
                self.import_btn,
                VLine(),
                self.refresh_btn,
                VLine(),
                self.tag_filter,
                self.searchbar,
            ],
            stretch=False,
        )

    @override
    def init_signals(self):
        super().init_signals()
        self.import_btn.clicked.connect(self.on_import)
        self.refresh_btn.clicked.connect(
            lambda: self.force_refresh.emit(self.current_pool)
        )
        self.searchbar.text_changed.connect(self.on_search)

    def on_import(self):
        files, _ = files_dialog("Select HDRIs to import", self.window())
        if not files:
            return

        prog = ProgressDialog("Copying HDRIs...", 0, len(files), self.window())
        self.ac = AssetConverter(self.current_pool)
        self.ac.progress.connect(prog.setValue)
        self.ac.finished.connect(prog.close)
        self.ac.finished.connect(lambda: self.force_refresh.emit(self.current_pool))

        task = self.ac.create_assets_from_files(files)
        if not task:
            return

        prog.canceled.connect(task.stop)
        prog.show()

    def on_search(self, text: str):
        self.search_text_changed.emit((self.current_pool, text))


class TextureToolbar(AssetToolbar):
    def __init__(
        self,
        pool: PoolManager,
        dcc: DCCBridge,
        label: str = "Textures",
        thickness: int = 40,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(label, pool, dcc, thickness, direction, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.import_btn = IconButton((30, 30))
        self.import_btn.set_icon(":icons/tabler-icon-file-import.png")
        self.import_btn.set_tooltip("Import Textures")

        self.refresh_btn = IconButton((30, 30))
        self.refresh_btn.set_icon(":icons/tabler-icon-reload.png")
        self.refresh_btn.set_tooltip("Refresh pool")

        self.searchbar = Searchbar(max_width=None)

    @override
    def init_layouts(self):
        super().init_layouts()
        self.add_widgets(
            [
                self.import_btn,
                VLine(),
                self.refresh_btn,
                VLine(),
                self.tag_filter,
                self.searchbar,
            ],
            stretch=False,
        )

    @override
    def init_signals(self):
        super().init_signals()
        self.import_btn.clicked.connect(self.on_import)
        self.refresh_btn.clicked.connect(
            lambda: self.force_refresh.emit(self.current_pool)
        )
        self.searchbar.text_changed.connect(self.on_search)

    def on_import(self):
        files, _ = files_dialog("Select Textures to import", self.window())
        if not files:
            return

        prog = ProgressDialog("Copying Textures...", 0, len(files), self.window())
        self.ac = AssetConverter(self.current_pool)
        self.ac.progress.connect(prog.setValue)
        self.ac.finished.connect(prog.close)
        self.ac.finished.connect(lambda: self.force_refresh.emit(self.current_pool))

        task = self.ac.create_assets_from_files(files)
        if not task:
            return

        prog.canceled.connect(task.stop)
        prog.show()

    def on_search(self, text: str):
        self.search_text_changed.emit((self.current_pool, text))


class UtilityToolbar(AssetToolbar):
    def __init__(
        self,
        pool: PoolManager,
        dcc: DCCBridge,
        label: str = "Utilities",
        thickness: int = 40,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(label, pool, dcc, thickness, direction, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.export_btn = IconButton((30, 30))
        self.export_btn.set_icon(":icons/tabler-icon-file-export.png")
        self.export_btn.set_tooltip("Export settings")

        self.refresh_btn = IconButton((30, 30))
        self.refresh_btn.set_icon(":icons/tabler-icon-reload.png")
        self.refresh_btn.set_tooltip("Refresh pool")

        self.searchbar = Searchbar(max_width=None)

    @override
    def init_layouts(self):
        super().init_layouts()

        self.add_widgets(
            [
                self.export_btn,
                VLine(),
                self.refresh_btn,
                VLine(),
                self.tag_filter,
                self.searchbar,
            ],
            stretch=False,
        )

    @override
    def init_signals(self):
        super().init_signals()
        self.export_btn.clicked.connect(self.export_dialog)
        self.refresh_btn.clicked.connect(
            lambda: self.force_refresh.emit(self.current_pool)
        )
        self.searchbar.text_changed.connect(self.on_search)

    def export_dialog(self):
        dialog = ExportRenderSettingsDialog(self.window())
        dialog.finished.connect(self.on_export_dialog_finished)
        dialog.exec()

    def on_search(self, text: str):
        self.search_text_changed.emit((self.current_pool, text))

    def on_export_dialog_finished(self, data: ExportRenderSettingsDialog.Data):
        if not self.current_pool:
            Logger.error("No current pool selected for export.")
            return

        name = data.name

        file_dir = self.current_pool / name
        file_dir.mkdir(parents=True, exist_ok=True)
        file_path = file_dir / f"{name}.dat"

        if data.export_c4d and data.export_rs:
            self.dcc.c4d.settings_export_all(file_path)
        elif data.export_c4d:
            self.dcc.c4d.settings_export_c4d(file_path)
        elif data.export_rs:
            self.dcc.c4d.settings_export_redshift(file_path)

        self.force_refresh.emit(self.current_pool)


class NukeToolbar(AssetToolbar):
    def __init__(
        self,
        pool: PoolManager,
        dcc: DCCBridge,
        label: str = "Nuke",
        thickness: int = 40,
        direction: ToolbarDirection = ToolbarDirection.Horizontal,
        parent: QWidget | None = None,
    ):
        super().__init__(label, pool, dcc, thickness, direction, parent)

    @override
    def init_widgets(self):
        super().init_widgets()
        self.export_btn = IconButton((30, 30))
        self.export_btn.set_icon(":icons/tabler-icon-file-export.png")
        self.export_btn.set_tooltip("Export Nuke script")

        self.add_script_btn = IconButton((30, 30))
        self.add_script_btn.set_icon(":icons/tabler-icon-script.png")
        self.add_script_btn.set_tooltip("Add Python script")

        self.refresh_btn = IconButton((30, 30))
        self.refresh_btn.set_icon(":icons/tabler-icon-reload.png")
        self.refresh_btn.set_tooltip("Refresh pool")

        self.searchbar = Searchbar(max_width=None)

    @override
    def init_layouts(self):
        super().init_layouts()

        self.add_widgets(
            [
                self.export_btn,
                self.add_script_btn,
                VLine(),
                self.refresh_btn,
                VLine(),
                self.tag_filter,
                self.searchbar,
            ],
            stretch=False,
        )

    @override
    def init_signals(self):
        super().init_signals()
        self.export_btn.clicked.connect(self.export_dialog)
        self.add_script_btn.clicked.connect(self.add_script_dialog)
        self.refresh_btn.clicked.connect(
            lambda: self.force_refresh.emit(self.current_pool)
        )
        self.searchbar.text_changed.connect(self.on_search)

    def export_dialog(self):
        dialog = ExportNukeDialog(self.window())
        dialog.finished.connect(self.on_export_dialog_finished)
        dialog.exec()

    def on_search(self, text: str):
        self.search_text_changed.emit((self.current_pool, text))

    def on_export_dialog_finished(self, data: ExportNukeDialog.Data):
        if not self.current_pool:
            Logger.error("No current pool selected for export.")
            return

        name = data.name

        file_dir = self.current_pool / name
        file_dir.mkdir(parents=True, exist_ok=True)
        file_path = file_dir / f"{name}.nk"

        self.dcc.nuke.file_export(file_path)

        self.force_refresh.emit(self.current_pool)

    def add_script_dialog(self):
        pool = self.current_pool
        if pool == Path() or not pool.is_dir():
            Logger.error("No current pool selected to add the script to.")
            return

        dialog = AddPythonScriptDialog(pool, self.window())
        dialog.finished.connect(lambda data: self.on_add_script_finished(pool, data))
        dialog.exec()

    def on_add_script_finished(self, pool: Path, data: AddPythonScriptDialog.Data):
        file_dir = pool / data.name
        file_path = file_dir / f"{data.name}.py"

        try:
            file_dir.mkdir(parents=True, exist_ok=False)
            if data.source_file is not None:
                shutil.copyfile(data.source_file, file_path)
            else:
                file_path.write_text(data.code or "", encoding="utf-8")
        except OSError as e:
            Logger.error(f"failed to add python script {data.name}: {e}")
            return

        Logger.info(f"added python script {file_path.name} to {pool.name}")
        self.force_refresh.emit(pool)
