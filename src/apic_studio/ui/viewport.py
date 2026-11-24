from __future__ import annotations

import shutil
import time
from collections import OrderedDict
from functools import partial
from pathlib import Path

from PySide6.QtCore import QModelIndex, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QListView,
    QMenu,
    QWidget,
)

from apic_studio.core import Asset
from apic_studio.core.fs import open_dir
from apic_studio.core.settings import SettingsManager
from apic_studio.services import AssetLoader, BackupManager, DCCBridge, Screenshot
from apic_studio.ui.asset_view import (
    AssetDelegate,
    AssetFilterProxy,
    AssetModel,
    AssetRow,
)
from apic_studio.ui.dialogs import (
    CreateBackupDialog,
    DeleteAssetDialog,
    EditPythonScriptDialog,
    RenameAssetDialog,
    read_script,
)
from shared.logger import Logger

VIEWS = (
    "textures",
    "models",
    "apic_models",
    "materials",
    "hdris",
    "lightsets",
    "utilities",
    "nuke",
)

VIEW_STYLE = """
QListView {
    background-color: rgb(68,68,68);
    border: none;
}
"""


class AssetListView(QListView):
    """Icon-mode list with a wheel tick that moves less than a row of tiles.

    QListView re-pins the vertical single step to a full item height on every
    geometry update, so the step has to be restored after each one.
    """

    SCROLL_STEP = 40

    def updateGeometries(self) -> None:
        super().updateGeometries()
        self.verticalScrollBar().setSingleStep(self.SCROLL_STEP)


class Viewport(QWidget):
    asset_clicked = Signal(Asset)

    # tile rows loaded on each side of the ones on screen, so scrolling meets
    # thumbnails that are already there
    PREFETCH_ROWS = 2

    # decoded tiles held by the models at once. Well past a screenful, so this
    # only bites after a long scroll; anything dropped is re-requested when it
    # comes back into view and usually still sits in the loader's own cache.
    MAX_LOADED_TILES = 400

    def __init__(
        self,
        dcc: DCCBridge,
        settings: SettingsManager,
        loader: AssetLoader,
        screenshot: Screenshot,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.loader = loader
        self.settings = settings
        self.screenshot = screenshot
        self.dcc = dcc

        # one model per view so switching views keeps each pool's contents
        self._models: dict[str, AssetModel] = {}
        self._proxies: dict[str, AssetFilterProxy] = {}
        for name in VIEWS:
            model = AssetModel(self)
            proxy = AssetFilterProxy(self)
            proxy.setSourceModel(model)
            self._models[name] = model
            self._proxies[name] = proxy

        self.curr_view = "materials"
        self.curr_pool: Path
        self.backup = BackupManager()

        self._pool_asset_index: dict[Path, list[Path]] = {}

        # pool -> asset -> tags, only read once a tag filter needs them
        self._pool_tag_index: dict[Path, dict[Path, frozenset[str]]] = {}
        self._tag_index_pending: set[Path] = set()

        # tiles holding a decoded thumbnail, least recently seen first
        self._loaded: OrderedDict[int, AssetRow] = OrderedDict()

        self._pending_pool: Path | None = None
        self._drawn_pool: Path | None = None
        self._draw_filter: str | None = None
        self._draw_force: bool = False
        self._draw_timer: float = 0.0

        self.init_widgets()
        self.init_layouts()
        self.init_signals()

    def init_widgets(self):
        self.view = AssetListView()
        self.view.setModel(self.proxy)
        self.delegate = AssetDelegate(self.view)
        self.view.setItemDelegate(self.delegate)
        self.view.setViewMode(QListView.ViewMode.IconMode)
        self.view.setFlow(QListView.Flow.LeftToRight)
        self.view.setWrapping(True)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setMovement(QListView.Movement.Static)
        # only visible tiles are ever painted, so the pool size stops mattering
        self.view.setUniformItemSizes(True)
        self.view.setLayoutMode(QListView.LayoutMode.Batched)
        self.view.setBatchSize(128)
        self.view.setSpacing(3)
        self.view.setGridSize(QSize(206, 256))
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.setStyleSheet(VIEW_STYLE)
        # Fusion does not enable hover on item views the way the native Windows
        # styles do, so ask for the hover events the delegate paints with
        self.view.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def init_layouts(self):
        self.main_layout = QHBoxLayout(self)
        self.main_layout.setContentsMargins(5, 5, 0, 0)
        self.main_layout.addWidget(self.view)

    def init_signals(self):
        self.loader.asset_loaded.connect(self.on_asset_load)
        self.loader.pool_scanned.connect(self.on_pool_scanned)
        self.loader.tags_indexed.connect(self.on_tags_indexed)
        self.delegate.rows_painted.connect(self.on_rows_painted)
        self.view.clicked.connect(self.on_item_clicked)
        self.view.customContextMenuRequested.connect(self.on_context_menu)

        def load(x: Path):
            self.loader.load_asset(x, refresh=True)

        self.screenshot.created.connect(load)

    @property
    def model(self) -> AssetModel:
        return self._models[self.curr_view]

    @property
    def proxy(self) -> AssetFilterProxy:
        return self._proxies[self.curr_view]

    def asset_files(self) -> list[Path]:
        """Every asset's model file, including tiles that have not loaded yet."""
        files: list[Path] = []
        for asset in self.model.assets():
            file = self.loader.asset_file(asset)
            if file is not None:
                files.append(file)

        return files

    def on_asset_load(self, asset: Asset):
        for model in self._models.values():
            row = model.update_asset(asset)
            if row is not None:
                self._touch(row)
                break

    def _touch(self, row: AssetRow) -> None:
        """Mark a tile as freshly seen, releasing whatever fell off the end."""
        key = id(row)
        if key in self._loaded:
            self._loaded.move_to_end(key)
            return

        self._loaded[key] = row

        while len(self._loaded) > self.MAX_LOADED_TILES:
            _, dropped = self._loaded.popitem(last=False)
            dropped.image = None
            dropped.requested = False

    def clear(self) -> None:
        self._drawn_pool = None
        self.model.set_assets([])

    def draw(self, path: Path, force: bool = False, filter: str | None = None) -> None:
        self._draw_filter = filter.lower() if filter else None
        # filtering is a proxy pass over the model, no widgets are touched
        self.proxy.set_text(self._draw_filter or "")

        if not force and path and path == self._drawn_pool:
            return

        if force:
            # tags may have been edited outside the app as well
            self._pool_tag_index.pop(path, None)

        # whatever is still queued belongs to the pool being left behind
        self.loader.cancel_pending()

        self.clear()

        if not path or not path.exists():
            self._pending_pool = None
            return

        self.curr_pool = path.parent
        self._draw_force = force
        self._pending_pool = path

        cached = self._pool_asset_index.get(path)
        if cached and not force:
            self._render_assets(cached)
            return

        self.loader.scan_pool(path)
        Logger.info(f"loading pool {self.curr_pool.stem}...")
        self._draw_timer = time.perf_counter()

    def on_pool_scanned(self, path: Path, assets: list[Path]) -> None:
        self._pool_asset_index[path] = assets
        if path != self._pending_pool:
            return
        self._render_assets(assets)

    def _render_assets(self, assets: list[Path]) -> None:
        # the tiles are empty until they are painted, at which point the
        # delegate reports them and on_rows_painted asks for the thumbnails
        self.model.set_assets(assets)
        self._drawn_pool = self._pending_pool
        self._apply_tag_index()

        if self._draw_timer:
            Logger.info(
                f"scanned pool {self.curr_pool.stem} in "
                f"{(time.perf_counter() - self._draw_timer):.2f}s, "
                f"{len(assets)} assets"
            )
            self._draw_timer = 0.0

    # --- tag filter ---

    def set_tag_filter(self, tags: list[str], match_all: bool) -> None:
        self.proxy.set_tags(tags, match_all)
        self._apply_tag_index()

    def _apply_tag_index(self) -> None:
        """Hand the drawn pool's tags to the filter, reading them if needed."""
        pool = self._drawn_pool
        if pool is None:
            return

        index = self._pool_tag_index.get(pool)
        self.proxy.set_tag_index(index)

        if index is not None or not self.proxy.filters_tags:
            return

        if pool not in self._tag_index_pending:
            self._tag_index_pending.add(pool)
            Logger.info(f"reading tags of pool {pool.parent.stem}...")
            self.loader.index_tags(pool, self.model.assets())

    def on_tags_indexed(self, pool: Path, index: dict[Path, frozenset[str]]) -> None:
        self._tag_index_pending.discard(pool)
        self._pool_tag_index[pool] = index

        if pool == self._drawn_pool:
            self.proxy.set_tag_index(index)

    def update_asset_tags(self, asset_dir: Path, tags: list[str]) -> None:
        """Keep the index in step with tags edited in the attribute editor."""
        for pool, index in self._pool_tag_index.items():
            if asset_dir in index or asset_dir.parent == pool:
                index[asset_dir] = frozenset(tags)
                if pool == self._drawn_pool:
                    self.proxy.set_tag_index(index)
                break

    def invalidate_tag_index(self) -> None:
        """Forget every pool's tags, after a tag was renamed or deleted."""
        self._pool_tag_index.clear()
        self._apply_tag_index()

    def on_rows_painted(self, first: int, last: int) -> None:
        margin = self._prefetch_margin()
        self._request_range(first - margin, last + margin + 1)

    def _prefetch_margin(self) -> int:
        """How many tiles either side of the visible ones to load ahead."""
        width = self.view.gridSize().width()
        if width <= 0:
            return self.PREFETCH_ROWS

        columns = max(1, self.view.viewport().width() // width)

        return columns * self.PREFETCH_ROWS

    def _request_range(self, start: int, end: int) -> None:
        """Load the thumbnails for a span of tiles, skipping the ones in hand."""
        proxy = self.proxy
        model = self.model
        force = self._draw_force

        for i in range(max(0, start), min(proxy.rowCount(), end)):
            row = model.row_at(proxy.mapToSource(proxy.index(i, 0)))
            if row is None:
                continue

            if row.image is not None:
                # on screen, so it should be the last thing released
                self._touch(row)
                continue

            if row.requested:
                continue

            row.requested = True

            cached = None if force else self.loader.get_asset(row.asset)
            if cached is not None:
                # already decoded, no need to go through the loader thread
                model.update_asset(cached)
                self._touch(row)
                continue

            self.loader.load_asset(row.asset, refresh=force)

    def _row_at(self, point: QPoint) -> AssetRow | None:
        index = self.view.indexAt(point)
        if not index.isValid():
            return None

        row = self.model.row_at(self.proxy.mapToSource(index))
        if row is not None and row.file == row.asset:
            # the tile is on screen but its thumbnail has not arrived, so it is
            # still holding the folder - resolve before acting on the file
            file = self.loader.asset_file(row.asset)
            if file is not None:
                row.file = file

        return row

    def on_item_clicked(self, index: QModelIndex) -> None:
        row = self.model.row_at(self.proxy.mapToSource(index))
        if not row:
            return

        # the cache is bounded, so a tile can outlive its asset on a long
        # scroll: decode the one the user actually clicked rather than skip it
        asset = self.loader.get_asset(row.asset) or self.loader.load_now(row.asset)
        if asset:
            self.asset_clicked.emit(asset)

    def set_current_view(self, view: str):
        if view not in self._models:
            return

        self.curr_view = view
        self._drawn_pool = None
        self.view.setModel(self.proxy)

    def on_context_menu(self, point: QPoint):
        row = self._row_at(point)
        if not row:
            return

        file = row.file
        is_script = self.curr_view == "nuke" and file.suffix.lower() == ".py"

        open_act = QAction("Open")
        if self.curr_view == "nuke":
            open_act.triggered.connect(lambda: self.on_open_dialog(file, type="nuke"))
        else:
            open_act.triggered.connect(lambda: self.on_open_dialog(file, type="c4d"))

        open_exp_act = QAction("Open in Explorer")
        open_exp_act.triggered.connect(lambda: open_dir(file.parent))

        import_act = QAction("Import")
        import_as_area = QAction("Import as Arealight")
        import_as_area.triggered.connect(lambda: self.dcc.c4d.hdri_import_as_area(file))

        reference_act = QAction("Reference")

        backup_act = QAction("Create Backup")
        backup_act.triggered.connect(lambda: self.on_backup(file))

        repath_act = QAction("Repath Textures")
        repath_act.triggered.connect(lambda: self.dcc.c4d.repath_textures(file))

        if self.curr_view in ("models", "apic_models", "lightsets"):
            import_act.triggered.connect(lambda: self.dcc.c4d.models_import(file))
            reference_act.triggered.connect(lambda: self.dcc.c4d.models_reference(file))
        elif self.curr_view == "materials":
            import_act.triggered.connect(lambda: self.dcc.c4d.materials_import(file))
        elif self.curr_view == "hdris":
            import_act.setText("Import as Domelight")
            import_act.triggered.connect(lambda: self.dcc.c4d.hdri_import_as_dome(file))
        elif self.curr_view == "utilities":
            import_act.triggered.connect(lambda: self.dcc.c4d.settings_import(file))
        elif self.curr_view == "nuke":
            import_act.triggered.connect(lambda: self.dcc.nuke.file_import(file))

        render_act = QAction("Render Preview")
        render_act.triggered.connect(lambda: self.on_render(file))

        delete_preview_act = QAction("Delete Preview")
        delete_preview_act.triggered.connect(lambda: self.on_del_preview(file))

        screenshot_act = QAction("Create Screenshot")
        screenshot_act.triggered.connect(lambda: self.screenshot.show_dialog(file))

        rename_act = QAction("Rename")
        rename_act.triggered.connect(lambda: self.rename_asset(file))

        delete_act = QAction("Delete")
        delete_act.triggered.connect(lambda: self.on_del_asset(file))

        menu = QMenu()

        if is_script:
            execute_act = QAction("Execute in Nuke")
            execute_act.triggered.connect(lambda: self.dcc.nuke.script_execute(file))
            menu.addAction(execute_act)
            edit_script_act = QAction("Edit Script")
            edit_script_act.triggered.connect(
                lambda: self.on_edit_script(file, row.asset)
            )
            menu.addAction(edit_script_act)
        elif self.curr_view not in ("hdris", "utilities"):
            menu.addAction(open_act)

        if self.curr_view == "nuke" and not is_script:
            open_inplace_act = QAction("Open in place")
            open_inplace_act.triggered.connect(
                lambda: self.dcc.nuke.file_open_in_place(file)
            )
            menu.addAction(open_inplace_act)

        if self.curr_view in ("models", "apic_models", "lightsets"):
            menu.addAction(reference_act)

        if self.curr_view != "textures" and not is_script:
            menu.addAction(import_act)

        if self.curr_view in ("hdris", "textures"):
            menu.addAction(import_as_area)
            menu.addAction(delete_preview_act)

        menu.addSeparator()

        if self.curr_view in (
            "models",
            "apic_models",
            "lightsets",
            "utilities",
            "nuke",
        ):
            menu.addAction(screenshot_act)
            menu.addAction(delete_preview_act)
            menu.addAction(backup_act)
            if not is_script:
                menu.addAction(repath_act)

        if self.curr_view == "materials":
            menu.addAction(render_act)
            menu.addAction(delete_preview_act)
            menu.addAction(backup_act)
            menu.addAction(repath_act)

        menu.addSeparator()
        menu.addAction(open_exp_act)
        menu.addAction(rename_act)
        menu.addAction(delete_act)

        menu.exec_(self.view.viewport().mapToGlobal(point))

    def on_edit_script(self, file: Path, asset: Path):
        code = read_script(file)
        if code is None:
            return

        dialog = EditPythonScriptDialog(file, code, self.window())
        dialog.saved.connect(lambda: self.loader.load_asset(asset, refresh=True))
        dialog.exec()

    def on_render(self, file: Path):
        self.dcc.c4d.materials_preview_create(
            file,
            callback=lambda: self.loader.load_asset(file.parent, refresh=True),
        )

    def on_backup(self, path: Path):
        self.backup.create(path)

    def on_open_dialog(self, path: Path, type: str = "c4d"):
        def on_backup_open(path: Path):
            self.backup.create(path)
            self.dcc.c4d.file_open(path)

        backup = CreateBackupDialog(self.window())
        backup.accepted.connect(lambda: on_backup_open(path))
        if type == "c4d":
            backup.declined.connect(lambda: self.dcc.c4d.file_open(path))
        else:
            backup.declined.connect(lambda: self.dcc.nuke.file_open(path))
        backup.exec()

    def on_del_preview(self, file: Path):
        file_dir = file.parent
        for f in file_dir.iterdir():
            if f.suffix.lower() not in Asset.SDR_IMG_EXT:
                continue
            if not f.stem.endswith("-thumbnail"):
                continue
            Logger.info(f"Deleting preview: {f}")
            f.unlink()
        self.loader.load_asset(file_dir, refresh=True)

    def on_del_asset(self, file: Path):
        dialog = DeleteAssetDialog(file.stem, self.window())
        dialog.accepted.connect(lambda: self.delete_asset(file))
        dialog.exec()

    def delete_asset(self, file: Path):
        asset_dir = file if file.is_dir() else file.parent

        self.model.remove(asset_dir)
        self._forget(asset_dir)
        shutil.rmtree(asset_dir, ignore_errors=True)

        Logger.info(f"deleted asset {asset_dir.name}")

    def shutdown(self):
        pass

    def rename_asset(self, file: Path):
        dialog = RenameAssetDialog(file.stem, self.window())
        dialog.asset_renamed.connect(partial(self.on_rename_asset, file))
        dialog.exec()

    def on_rename_asset(self, file: Path, name: str):
        if not name or not file.exists():
            return

        asset_dir = file.parent
        new_asset = self.loader.rename_asset(asset_dir, name)
        if not new_asset:
            return

        self.dcc.c4d.repath_textures(new_asset.file)

        self.backup.rename_from_asset(new_asset.path, name)

        self.model.rename(asset_dir, new_asset)
        self._forget(asset_dir, replacement=new_asset.path)

        self.loader.load_asset(new_asset.path)

    def _forget(self, asset_dir: Path, replacement: Path | None = None) -> None:
        """Drop a path the pool no longer holds, so a redraw cannot resurrect it."""
        self.loader.forget(asset_dir)

        for index in self._pool_tag_index.values():
            if asset_dir in index:
                tags = index.pop(asset_dir)
                if replacement:
                    index[replacement] = tags
                if self.proxy.filters_tags:
                    self._apply_tag_index()
                break

        for pool, assets in self._pool_asset_index.items():
            if asset_dir not in assets:
                continue

            if replacement:
                assets[assets.index(asset_dir)] = replacement
            else:
                assets.remove(asset_dir)

            self._pool_asset_index[pool] = assets
            break
