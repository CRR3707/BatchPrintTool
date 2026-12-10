"""Main window for the portable batch print tool."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pymupdf
from PyQt6.QtCore import (
    Qt,
    QEventLoop,
    QItemSelectionModel,
    QSize,
    QThread,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from models import DocumentItem, STATUS_TEXT
import context_menu
import i18n
from i18n import tr, translate_ui
from office_convert import (
    SUPPORTED_SUFFIXES,
    ConversionError,
    convert_document,
    document_kind,
)
from preview import PdfPreviewSource, SheetPreview
from print_engine import PrintCancelled, PrintError, default_printer_name, print_document
from print_options import PrintOptions, build_sheets, page_is_portrait
from profile_store import ProfileError, ProfileStore
from settings_dialog import SettingsDialog
from ui_theme import file_icon, gear_icon, make_app_icon, trash_icon
from version import __version__


class ConvertThread(QThread):
    converted = pyqtSignal(str, str)
    failed = pyqtSignal(str, str)

    def __init__(self, source: str, out_dir: str) -> None:
        super().__init__()
        self.source = source
        self.out_dir = out_dir

    def run(self) -> None:
        try:
            pdf_path = convert_document(self.source, self.out_dir)
        except Exception as exc:
            self.failed.emit(self.source, str(exc))
        else:
            self.converted.emit(self.source, pdf_path)


class BatchPrintWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(tr("批量打印工具-By CRR"))
        self.setWindowIcon(make_app_icon())
        self.setMinimumSize(1040, 600)
        available = self.screen().availableGeometry()
        self.resize(min(1360, available.width() - 40), min(780, available.height() - 60))
        self.items: list[DocumentItem] = []
        self.default_options = PrintOptions(printer_name=default_printer_name(), paper=None)
        self.profile_store = ProfileStore()
        self.printed_files = 0
        self._printing = False
        self._syncing_table = False
        self._status_labels: dict[str, QLabel] = {}
        self._profile_combos: dict[str, QComboBox] = {}
        self._preview_item: DocumentItem | None = None
        self._preview_source: PdfPreviewSource | None = None
        self._tempdir = tempfile.mkdtemp(prefix="BatchPrintTool-")
        self._range_timer = QTimer(self)
        self._range_timer.setSingleShot(True)
        self._range_timer.setInterval(250)
        self._range_timer.timeout.connect(self._commit_ranges)
        # Ctrl+click group captured just before a row widget steals the selection.
        self._pending_group: list[DocumentItem] = []
        self._pending_timer = QTimer(self)
        self._pending_timer.setSingleShot(True)
        self._pending_timer.setInterval(1500)
        self._pending_timer.timeout.connect(self._drop_pending_group)
        self._file_icon_cache = {}

        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 14, 18, 14)
        root.setSpacing(12)
        root.addWidget(self._build_header())
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_queue(), 1)
        body.addWidget(self._build_preview_pane(), 0)
        root.addLayout(body, 1)
        root.addLayout(self._build_footer())
        self.statusBar().showMessage(tr("就绪"))
        self._build_menu()
        self._update_summary()
        translate_ui(self)
        self.setAcceptDrops(True)

    # ------------------------------------------------------------------ UI
    def _build_header(self) -> QWidget:
        card = QFrame()
        card.setObjectName("card")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)
        icon = QLabel()
        icon.setPixmap(make_app_icon().pixmap(34, 34))
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("批量打印")
        title.setObjectName("title")
        subtitle = QLabel("一次添加多个 PDF、Word、Excel，逐份设置页码范围与份数。")
        subtitle.setObjectName("subtitle")
        subtitle.setWordWrap(True)
        hint = QLabel("Word / Excel 会先转换为 PDF 再预览和打印，最终效果以转换后的版式为准。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        titles.addWidget(title)
        titles.addWidget(subtitle)
        titles.addWidget(hint)
        layout.addLayout(titles, 1)
        self.printer_label = QLabel()
        self.printer_label.setObjectName("hint")
        self.printer_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.printer_label, 0, Qt.AlignmentFlag.AlignTop)
        return card

    def _build_queue(self) -> QWidget:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(8)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.btn_add = QPushButton("添加文件…")
        self.btn_add.clicked.connect(self.add_files)
        self.btn_add_folder = QPushButton("添加文件夹…")
        self.btn_add_folder.clicked.connect(self.add_folder)
        self.check_all = QCheckBox("全选")
        self.check_all.setTristate(True)
        self.check_all.stateChanged.connect(self._on_select_all)
        self.btn_remove = QPushButton("移除选中")
        self.btn_remove.clicked.connect(self.remove_selected)
        self.btn_clear = QPushButton("清空")
        self.btn_clear.clicked.connect(self.clear_queue)
        self.btn_batch_edit = QPushButton("批量修改选中…")
        self.btn_batch_edit.setToolTip("按住 Ctrl 点击多选文件后，一次性修改这些文件的打印配置")
        self.btn_batch_edit.clicked.connect(self.batch_edit_selected)
        actions.addWidget(self.btn_add)
        actions.addWidget(self.btn_add_folder)
        actions.addSpacing(8)
        actions.addWidget(self.check_all)
        actions.addWidget(self.btn_remove)
        actions.addWidget(self.btn_clear)
        actions.addStretch(1)
        actions.addWidget(self.btn_batch_edit)
        layout.addLayout(actions)

        self.table = QTableWidget(0, 7)
        self.table.setObjectName("batchTable")
        self.table.setHorizontalHeaderLabels([
            "文件名", "文档页数", "打印页面范围", "份数", "状态", "操作", "打印配置",
        ])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(20, 20))
        self.table.setAcceptDrops(False)
        self.table.viewport().setAcceptDrops(False)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 82), (2, 156), (3, 82), (4, 112), (5, 84), (6, 150)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, width)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(self._on_cell_double_clicked)
        self.table.currentCellChanged.connect(self._on_current_cell_changed)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        layout.addWidget(self.table, 1)
        return card

    def _build_preview_pane(self) -> QWidget:
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(400)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        title = QLabel("打印预览")
        title.setObjectName("section")
        layout.addWidget(title)
        self.preview_name = QLabel("未选择文件")
        self.preview_name.setObjectName("hint")
        self.preview_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout.addWidget(self.preview_name)
        nav = QHBoxLayout()
        nav.setSpacing(6)
        self.btn_preview_prev = QToolButton()
        self.btn_preview_prev.setText("‹")
        self.btn_preview_prev.setToolTip("上一张纸")
        self.btn_preview_prev.clicked.connect(lambda: self.preview.previous_sheet())
        self.btn_preview_next = QToolButton()
        self.btn_preview_next.setText("›")
        self.btn_preview_next.setToolTip("下一张纸")
        self.btn_preview_next.clicked.connect(lambda: self.preview.next_sheet())
        self.preview_label = QLabel("第 0 / 0 张纸")
        self.preview_label.setObjectName("hint")
        nav.addWidget(self.btn_preview_prev)
        nav.addWidget(self.preview_label)
        nav.addWidget(self.btn_preview_next)
        nav.addStretch(1)
        layout.addLayout(nav)
        self.preview = SheetPreview()
        self.preview.sheet_changed.connect(self._update_preview_navigation)
        layout.addWidget(self.preview, 1)
        self.preview_info = QLabel("选择左侧文件查看打印预览")
        self.preview_info.setObjectName("hint")
        self.preview_info.setWordWrap(True)
        layout.addWidget(self.preview_info)
        self.btn_preview_prev.setEnabled(False)
        self.btn_preview_next.setEnabled(False)
        return card

    def _build_footer(self) -> QHBoxLayout:
        footer = QHBoxLayout()
        footer.setSpacing(12)
        info = QVBoxLayout()
        info.setSpacing(2)
        self.summary = QLabel()
        self.summary.setObjectName("summary")
        self.summary.setWordWrap(True)
        self.summary.setMinimumWidth(380)
        self.action_hint = QLabel()
        self.action_hint.setObjectName("hint")
        self.action_hint.setWordWrap(True)
        self.action_hint.setMinimumWidth(380)
        info.addWidget(self.summary)
        info.addWidget(self.action_hint)
        footer.addLayout(info, 1)
        self.btn_settings = QPushButton("批量打印设置…")
        self.btn_settings.clicked.connect(lambda: self.open_settings())
        self.btn_start = QPushButton("开始打印")
        self.btn_start.setProperty("primary", True)
        self.btn_start.setMinimumWidth(120)
        self.btn_start.setMinimumHeight(34)
        self.btn_start.clicked.connect(self.start_print)
        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.close)
        footer.addWidget(self.btn_close)
        footer.addWidget(self.btn_settings)
        footer.addWidget(self.btn_start)
        return footer

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu(tr("文件"))
        add = QAction(tr("添加文件…"), self)
        add.setShortcut("Ctrl+O")
        add.triggered.connect(self.add_files)
        folder = QAction(tr("添加文件夹…"), self)
        folder.setShortcut("Ctrl+Shift+O")
        folder.triggered.connect(self.add_folder)
        self.action_context_menu = QAction(tr("注册 PDF 右键菜单"), self)
        self.action_context_menu.setCheckable(True)
        self.action_context_menu.setChecked(context_menu.is_registered())
        self.action_context_menu.triggered.connect(self._toggle_context_menu)
        quit_action = QAction(tr("退出"), self)
        quit_action.setShortcut("Ctrl+Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(add)
        file_menu.addAction(folder)
        file_menu.addSeparator()
        file_menu.addAction(self.action_context_menu)
        file_menu.addSeparator()
        file_menu.addAction(quit_action)
        help_menu = self.menuBar().addMenu(tr("帮助"))
        about = QAction(tr("关于"), self)
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)
        language_menu = self.menuBar().addMenu(tr("语言"))
        language_group = QActionGroup(self)
        language_group.setExclusive(True)
        for code, label in i18n.LANGUAGES.items():
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(i18n.current_language() == code)
            action.triggered.connect(lambda checked=False, value=code: self._change_language(value))
            language_group.addAction(action)
            language_menu.addAction(action)

    # --------------------------------------------------------------- adding
    def add_files(self) -> None:
        if self._printing:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self, tr("添加打印文件"), "",
            "PDF / Word / Excel (*.pdf *.doc *.docx *.docm *.rtf *.odt *.xls *.xlsx *.xlsm *.xltx *.xltm)",
        )
        if paths:
            self.add_paths(paths)

    def add_folder(self) -> None:
        if self._printing:
            return
        folder = QFileDialog.getExistingDirectory(self, tr("添加文件夹"))
        if folder:
            self.add_paths([folder])

    def add_paths(self, paths) -> None:
        if self._printing:
            return
        candidates = self._expand_paths(paths)
        existing = {os.path.normcase(os.path.abspath(item.path)) for item in self.items}
        pending = []
        for path in candidates:
            key = os.path.normcase(os.path.abspath(path))
            if key not in existing:
                existing.add(key)
                pending.append(path)
        if not pending:
            if paths:
                QMessageBox.information(self, tr("添加文件"), tr("没有找到可打印的 PDF、Word 或 Excel 文件。"))
            return

        failures: list[tuple[str, str]] = []
        for path in pending:
            kind = document_kind(path)
            try:
                if kind == "pdf":
                    info = self._load_pdf_info(path)
                    if info is None:
                        continue
                    sizes, password, restriction = info
                    pdf_path = path
                    converted = False
                else:
                    pdf_path = self._convert_file(path)
                    info = self._load_pdf_info(pdf_path)
                    if info is None:
                        continue
                    sizes, password, restriction = info
                    converted = True
                item = self._new_item(path, kind, pdf_path, sizes, password, restriction, converted)
                self.items.append(item)
            except Exception as exc:
                failures.append((os.path.basename(path), str(exc)))
        self._rebuild_table()
        self._update_summary()
        self._update_printer_hint()
        if failures:
            details = "\n".join(f"{name}: {reason}" for name, reason in failures[:5])
            if len(failures) > 5:
                details += "\n" + tr("另有 {p0} 个文件未能添加。", p0=len(failures) - 5)
            QMessageBox.warning(self, tr("部分文件未添加"), details)

    def _expand_paths(self, paths) -> list[str]:
        result = []
        for raw in paths or ():
            try:
                path = os.path.abspath(str(raw))
                if os.path.isdir(path):
                    with os.scandir(path) as entries:
                        for entry in sorted(entries, key=lambda value: value.name.casefold()):
                            if entry.is_file() and Path(entry.name).suffix.lower() in SUPPORTED_SUFFIXES:
                                result.append(entry.path)
                elif os.path.isfile(path) and Path(path).suffix.lower() in SUPPORTED_SUFFIXES:
                    result.append(path)
            except OSError:
                continue
        return result

    def _load_pdf_info(self, path: str):
        password = ""
        while True:
            try:
                doc = pymupdf.open(path)
            except Exception as exc:
                raise ConversionError(tr("无法打开 PDF：{p0}", p0=exc)) from exc
            try:
                if doc.needs_pass:
                    text, ok = QInputDialog.getText(
                        self, tr("加密 PDF"), tr("{p0} 需要密码", p0=os.path.basename(path)),
                        QLineEdit.EchoMode.Password,
                    )
                    if not ok:
                        return None
                    if not doc.authenticate(text):
                        QMessageBox.warning(self, tr("无法打开"), tr("密码不正确，请重试。"))
                        continue
                    password = text
                if doc.page_count < 1:
                    raise ConversionError(tr("文档没有页面。"))
                sizes = []
                for index in range(doc.page_count):
                    rect = doc.load_page(index).rect
                    sizes.append((rect.width, rect.height))
                restriction = ""
                if doc.is_encrypted and not (doc.permissions & pymupdf.PDF_PERM_PRINT):
                    restriction = tr("当前密码不允许打印。")
                return sizes, password, restriction
            finally:
                doc.close()

    def _convert_file(self, path: str) -> str:
        dialog = QProgressDialog(tr("正在将 {p0} 转换为 PDF…", p0=os.path.basename(path)), None, 0, 0, self)
        dialog.setWindowTitle(tr("转换文件"))
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.setCancelButton(None)
        dialog.setMinimumDuration(0)
        dialog.show()
        QApplication.processEvents()
        loop = QEventLoop()
        result = {"pdf": "", "error": ""}
        thread = ConvertThread(path, self._tempdir)

        def converted(source: str, pdf_path: str) -> None:
            result["pdf"] = pdf_path
            loop.quit()

        def failed(source: str, error: str) -> None:
            result["error"] = error
            loop.quit()

        thread.converted.connect(converted)
        thread.failed.connect(failed)
        thread.finished.connect(loop.quit)
        thread.start()
        try:
            loop.exec()
            thread.wait()
        finally:
            dialog.close()
            dialog.deleteLater()
        if result["error"] or not result["pdf"]:
            raise ConversionError(result["error"] or tr("转换失败。"))
        return result["pdf"]

    def _new_item(self, path: str, kind: str, pdf_path: str, sizes, password: str,
                  restriction: str, converted: bool) -> DocumentItem:
        count = len(sizes)
        options = replace(self.default_options, page_indices=list(range(count)), copies=1)
        item = DocumentItem(
            path=path, kind=kind, pdf_path=pdf_path, page_count=count,
            page_sizes=list(sizes), range_text=f"1-{count}", options=options,
            password=password, restriction=restriction, converted=converted,
        )
        if restriction:
            item.restriction = restriction
            item.selected = False
            item.state = "restricted"
        return item

    # --------------------------------------------------------------- table
    def _rebuild_table(self) -> None:
        highlighted = self._selected_rows() if self.items else []
        self._syncing_table = True
        self.table.setRowCount(0)
        self._status_labels = {}
        self._profile_combos = {}
        valid_profiles = set(self.profile_store.names())
        for item in self.items:
            if item.profile_name and item.profile_name not in valid_profiles:
                item.profile_name = ""
        self.table.setRowCount(len(self.items))
        for row, item in enumerate(self.items):
            name_item = QTableWidgetItem(item.name)
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if not item.restriction:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
            name_item.setFlags(flags)
            name_item.setCheckState(Qt.CheckState.Checked if item.selected else Qt.CheckState.Unchecked)
            name_item.setData(Qt.ItemDataRole.UserRole, item.path)
            name_item.setIcon(self._file_icon(item.kind))
            name_item.setToolTip(item.restriction or item.path)
            self.table.setItem(row, 0, name_item)

            pages = QTableWidgetItem(str(item.page_count))
            pages.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            pages.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.table.setItem(row, 1, pages)

            edit = QLineEdit(item.range_text)
            edit.setPlaceholderText(tr("例如 1-3, 5"))
            edit.textChanged.connect(lambda *_: self._range_timer.start())
            edit.editingFinished.connect(self._commit_ranges)
            self._style_range(edit, bool(item.range_error))
            self.table.setCellWidget(row, 2, edit)

            copies = QSpinBox()
            copies.setRange(1, 999)
            copies.setValue(max(1, item.copies))
            copies.setAlignment(Qt.AlignmentFlag.AlignCenter)
            copies.valueChanged.connect(lambda value, record=item: self._set_copies(record, value))
            self.table.setCellWidget(row, 3, copies)

            status = QLabel(tr(STATUS_TEXT.get(item.state, "待打印")))
            status.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._style_status(status, item.state)
            self.table.setCellWidget(row, 4, status)
            self._status_labels[item.path] = status

            operations = QWidget()
            ops = QHBoxLayout(operations)
            ops.setContentsMargins(2, 0, 2, 0)
            ops.setSpacing(2)
            gear = QToolButton()
            gear.setIcon(gear_icon(18))
            gear.setIconSize(QSize(18, 18))
            gear.setToolTip(tr("设置此文件；按住 Ctrl 多选时同步到所有选中文件"))
            gear.clicked.connect(lambda checked=False, record=item: self.open_settings(record))
            trash = QToolButton()
            trash.setIcon(trash_icon(18))
            trash.setIconSize(QSize(18, 18))
            trash.setToolTip(tr("移除此文件"))
            trash.clicked.connect(lambda checked=False, record=item: self.remove_item(record))
            ops.addStretch(1)
            ops.addWidget(gear)
            ops.addWidget(trash)
            self.table.setCellWidget(row, 5, operations)

            profile = QComboBox()
            profile.setToolTip(tr("选择已保存的打印配置；按住 Ctrl 多选时同步应用到所有选中文件"))
            self._populate_profile_combo(profile, item.profile_name)
            profile.currentIndexChanged.connect(
                lambda *_, record=item, widget=profile: self._on_profile_changed(record, widget)
            )
            self.table.setCellWidget(row, 6, profile)
            self._profile_combos[item.path] = profile
        self._syncing_table = False
        self._sync_select_all()
        if self.items:
            self.table.setCurrentCell(0, 0)
        if highlighted:
            self._syncing_table = True
            self.table.clearSelection()
            for row in highlighted:
                if row < self.table.rowCount():
                    self._select_row_additive(row)
            self._syncing_table = False
        self._update_selection_hint()
        self._update_preview_for_current()

    def _select_row_additive(self, row: int) -> None:
        """Add a row to the highlight without dropping the others (Ctrl+click)."""
        model = self.table.model()
        if model is None or not (0 <= row < model.rowCount()):
            return
        # Plain Select|Rows only — adding Current would clear the other rows.
        self.table.selectionModel().select(
            model.index(row, 0),
            QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
        )

    def _file_icon(self, kind: str):
        if kind not in self._file_icon_cache:
            self._file_icon_cache[kind] = file_icon(kind)
        return self._file_icon_cache[kind]

    def _populate_profile_combo(self, combo: QComboBox, selected: str = "") -> None:
        combo.blockSignals(True)
        try:
            combo.clear()
            combo.addItem(tr("手动设置"), "")
            for name in self.profile_store.names():
                combo.addItem(name, name)
            index = combo.findData(selected) if selected else 0
            combo.setCurrentIndex(max(0, index))
        finally:
            combo.blockSignals(False)

    def _on_profile_changed(self, item: DocumentItem, combo: QComboBox) -> None:
        if self._printing:
            self._populate_profile_combo(combo, item.profile_name)
            return
        self._commit_ranges()
        name = combo.currentData() or ""
        group = self._sync_group(item)
        if not name:
            for record in group:
                record.profile_name = ""
            self._refresh_profile_combos(group)
            if len(group) > 1:
                self.statusBar().showMessage(
                    tr("已同步清除 {p0} 个选中文件的打印配置。", p0=len(group)), 5000)
            return
        options = self.profile_store.options(name)
        if options is None:
            QMessageBox.warning(self, tr("打印配置"), tr("找不到配置“{p0}”。", p0=name))
            self._populate_profile_combo(combo, item.profile_name)
            return
        for record in group:
            record.options = replace(options, page_indices=list(record.indices), copies=record.copies)
            record.profile_name = name
            record.reset_for_retry()
            if record.state not in ("restricted", "invalid"):
                record.state = "pending"
            self._set_state(record, record.state)
        self._refresh_profile_combos(group)
        self._update_summary()
        self._update_preview_for_current()
        self._update_printer_hint()
        if len(group) > 1:
            self.statusBar().showMessage(
                tr("已为选中的 {p0} 个文件同步应用打印配置：{p1}", p0=len(group), p1=name), 5000)
        else:
            self.statusBar().showMessage(
                tr("已为 {p0} 应用打印配置：{p1}", p0=item.name, p1=name), 5000)

    def _refresh_profile_combos(self, group: list[DocumentItem]) -> None:
        """Re-sync the profile dropdowns so a batch change is visible on every row."""
        for record in group:
            combo = self._profile_combos.get(record.path)
            if combo is not None:
                self._populate_profile_combo(combo, record.profile_name)

    def _style_status(self, label: QLabel, state: str) -> None:
        color = {
            "done": "#0F766E", "printing": "#0F766E", "failed": "#DC2626",
            "cancelled": "#92400E", "restricted": "#92400E", "invalid": "#DC2626",
        }.get(state, "#64748B")
        weight = "font-weight:600;" if state in ("done", "printing") else ""
        label.setStyleSheet(f"color:{color};font-size:12px;{weight}")

    def _style_range(self, edit: QLineEdit, invalid: bool) -> None:
        if edit.property("invalid") == invalid:
            return
        edit.setProperty("invalid", invalid)
        edit.style().unpolish(edit)
        edit.style().polish(edit)

    def _on_item_changed(self, changed: QTableWidgetItem) -> None:
        if self._syncing_table or changed.column() != 0:
            return
        path = changed.data(Qt.ItemDataRole.UserRole)
        item = next((record for record in self.items if record.path == path), None)
        if item is not None:
            item.selected = changed.checkState() == Qt.CheckState.Checked
            self._update_summary()

    def _on_cell_double_clicked(self, row: int, column: int) -> None:
        if 0 <= row < len(self.items):
            self.open_settings(self.items[row])

    def _on_current_cell_changed(self, current_row: int, current_column: int,
                                 previous_row: int, previous_column: int) -> None:
        self._update_printer_hint()
        self._update_preview_for_current()

    # ----------------------------------------------------------- multi-select
    def _selected_rows(self) -> list[int]:
        """Rows highlighted in the table (Ctrl/Shift+click), in queue order."""
        rows = {index.row() for index in self.table.selectedIndexes()}
        return sorted(row for row in rows if 0 <= row < len(self.items))

    def _highlighted_items(self) -> list[DocumentItem]:
        return [self.items[row] for row in self._selected_rows()]

    def _sync_group(self, item: DocumentItem) -> list[DocumentItem]:
        """Files that should follow a change made on `item`.

        When the user Ctrl+clicks several rows and then edits one of them, the
        whole highlighted group follows the change.

        Clicking a widget inside a row makes Qt collapse the selection to that
        single row, so the group captured before the click (`_pending_group`)
        wins over whatever the table reports afterwards.
        """
        pending = self._pending_group
        if pending and any(record is item for record in pending):
            group = [record for record in self.items
                     if any(record is member for member in pending)]
            if len(group) > 1:
                return group
        group = self._highlighted_items()
        if len(group) > 1 and any(record is item for record in group):
            return group
        return [item]

    def _drop_pending_group(self) -> None:
        """Forget the tracked multi-selection (safety net for stale groups)."""
        self._pending_group = []

    def _on_selection_changed(self) -> None:
        if self._syncing_table:
            return
        rows = self._selected_rows()
        # Keep the last real multi-selection. Clicking a row widget collapses the
        # table selection to one row; that must not erase the user's Ctrl group.
        if len(rows) > 1:
            self._pending_group = [self.items[row] for row in rows]
            self._pending_timer.start()
        self._update_selection_hint()

    def _update_selection_hint(self) -> None:
        if not hasattr(self, "btn_batch_edit"):
            return
        count = len(self._selected_rows())
        self.btn_batch_edit.setEnabled(count > 0 and not self._printing)
        if count > 1:
            self.btn_batch_edit.setText(tr("批量修改选中（{p0}）…", p0=count))
        else:
            self.btn_batch_edit.setText(tr("批量修改选中…"))

    def batch_edit_selected(self) -> None:
        if self._printing:
            return
        group = self._highlighted_items()
        if not group:
            QMessageBox.information(
                self, tr("批量修改打印配置"),
                tr("请先在列表中点选文件；按住 Ctrl 可多选。"))
            return
        self.open_settings(group[0], selected=group)

    def _preview_options(self, item: DocumentItem) -> PrintOptions:
        return replace(item.options, page_indices=list(item.indices), copies=item.copies)

    def _clear_preview(self) -> None:
        if self._preview_source is not None:
            self._preview_source.close()
            self._preview_source = None
        self._preview_item = None
        self.preview.source = None
        self.preview.sheets = []
        self.preview.update()
        self.preview_name.setText(tr("未选择文件"))
        self.preview_info.setText(tr("选择左侧文件查看打印预览"))
        self.preview_label.setText(tr("第 0 / 0 张纸"))
        self.btn_preview_prev.setEnabled(False)
        self.btn_preview_next.setEnabled(False)

    def _update_preview_for_current(self) -> None:
        if not hasattr(self, "preview"):
            return
        row = self.table.currentRow()
        item = self.items[row] if 0 <= row < len(self.items) else None
        if item is None:
            self._clear_preview()
            return
        if item is not self._preview_item or self._preview_source is None:
            if self._preview_source is not None:
                self._preview_source.close()
                self._preview_source = None
            try:
                self._preview_source = PdfPreviewSource(item.pdf_path, item.password)
            except Exception as exc:
                self._preview_item = None
                self.preview.source = None
                self.preview.sheets = []
                self.preview.update()
                self.preview_name.setText(item.name)
                self.preview_name.setToolTip(item.path)
                self.preview_info.setText(tr("无法预览：{p0}", p0=exc))
                self.preview_label.setText(tr("第 0 / 0 张纸"))
                self.btn_preview_prev.setEnabled(False)
                self.btn_preview_next.setEnabled(False)
                return
            self._preview_item = item
            self.preview.set_document(self._preview_source, self._preview_options(item))
        else:
            self.preview.set_options(self._preview_options(item))
        self.preview_name.setText(item.name)
        self.preview_name.setToolTip(item.path)
        if item.range_error:
            self.preview_info.setText(tr("页码范围无效：{p0}", p0=item.range_error))
        else:
            layout = tr("小册子") if item.options.layout == "booklet" else (
                tr("{p0} 列 × {p1} 行", p0=item.options.columns, p1=item.options.rows))
            profile = tr(" · 配置：{p0}", p0=item.profile_name) if item.profile_name else ""
            self.preview_info.setText(tr("{p0} 页 · {p1}{p2}", p0=len(item.indices), p1=layout, p2=profile))
        self._update_preview_navigation(self.preview.sheet_index)

    def _update_preview_navigation(self, index: int) -> None:
        if not hasattr(self, "preview_label"):
            return
        total = self.preview.sheet_count
        current = index + 1 if total else 0
        self.preview_label.setText(tr("第 {p0} / {p1} 张纸", p0=current, p1=total) if total else tr("没有可打印的纸张"))
        self.btn_preview_prev.setEnabled(current > 1)
        self.btn_preview_next.setEnabled(0 < current < total)

    def _on_select_all(self) -> None:
        if self._syncing_table:
            return
        checked = self.check_all.checkState() != Qt.CheckState.Unchecked
        for item in self.items:
            item.selected = bool(checked and not item.restriction)
        self._syncing_table = True
        for row in range(self.table.rowCount()):
            widget = self.table.item(row, 0)
            if widget is not None and widget.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                widget.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self._syncing_table = False
        self._update_summary()

    def _sync_select_all(self) -> None:
        selectable = [item for item in self.items if not item.restriction]
        selected = sum(1 for item in selectable if item.selected)
        self._syncing_table = True
        if not selectable or selected == 0:
            self.check_all.setCheckState(Qt.CheckState.Unchecked)
        elif selected == len(selectable):
            self.check_all.setCheckState(Qt.CheckState.Checked)
        else:
            self.check_all.setCheckState(Qt.CheckState.PartiallyChecked)
        self._syncing_table = False
        self.btn_remove.setText(tr("移除选中（{p0}/{p1}）", p0=selected, p1=len(self.items)))
        self.btn_remove.setEnabled(selected > 0 and not self._printing)
        self.btn_clear.setEnabled(bool(self.items) and not self._printing)

    def _set_copies(self, item: DocumentItem, value: int) -> None:
        item.copies = max(1, int(value))
        item.options = replace(item.options, copies=item.copies)
        item.reset_for_retry()
        self._set_state(item, item.state)
        self._update_summary()
        self._update_preview_for_current()

    def _commit_ranges(self) -> None:
        if self._syncing_table or self._printing:
            return
        for row, item in enumerate(self.items):
            edit = self.table.cellWidget(row, 2)
            if not isinstance(edit, QLineEdit):
                continue
            item.apply_range(edit.text())
            item.options = replace(item.options, page_indices=list(item.indices))
            self._style_range(edit, bool(item.range_error))
            if item.state == "restricted":
                continue
            if item.range_error:
                item.state = "invalid"
            elif item.state in ("invalid", "done", "failed", "cancelled", "waiting"):
                item.state = "pending"
            self._set_state(item, item.state)
        self._update_summary()
        self._update_preview_for_current()

    def _set_state(self, item: DocumentItem, state: str) -> None:
        item.state = state
        label = self._status_labels.get(item.path)
        if label is not None:
            label.setText(tr(STATUS_TEXT.get(state, "待打印")))
            self._style_status(label, state)

    def _clear_state(self) -> None:
        for item in self.items:
            if item.restriction:
                item.state = "restricted"
            elif item.range_error:
                item.state = "invalid"
            else:
                item.state = "pending"

    # ------------------------------------------------------------- actions
    def remove_selected(self) -> None:
        if self._printing:
            return
        selected = [item for item in self.items if item.selected]
        if not selected:
            QMessageBox.information(self, tr("批量打印"), tr("请先勾选要移除的文件。"))
            return
        self.items = [item for item in self.items if not item.selected]
        self._rebuild_table()
        self._update_summary()

    def remove_item(self, item: DocumentItem) -> None:
        if self._printing:
            return
        self.items = [record for record in self.items if record is not item]
        self._rebuild_table()
        self._update_summary()

    def clear_queue(self) -> None:
        if self._printing or not self.items:
            return
        if QMessageBox.question(self, tr("清空批量打印"), tr("要移除全部 {p0} 个文件吗？", p0=len(self.items))) \
                != QMessageBox.StandardButton.Yes:
            return
        self.items.clear()
        self._rebuild_table()
        self._update_summary()

    # ------------------------------------------------------------- settings
    def open_settings(self, item: DocumentItem | None = None,
                      selected: list[DocumentItem] | None = None) -> None:
        if self._printing:
            return
        if not self.items:
            QMessageBox.information(self, tr("打印设置"), tr("请先添加要打印的文件。"))
            return
        current_row = self.table.currentRow()
        preview = item or (self.items[current_row] if 0 <= current_row < len(self.items) else None)
        if preview is None:
            preview = next((record for record in self.items if record.selected), self.items[0])
        if selected is None and item is not None:
            selected = self._sync_group(item)
        group = list(selected or [])
        multi = len(group) > 1
        if multi:
            scope = "selected"
        elif group:
            scope = "current"
        else:
            scope = "all"
        dialog = SettingsDialog(
            self, self.items, preview, scope, preview.options,
            profile_store=self.profile_store,
            selected_items=group if multi else [],
        )
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted:
                self._sync_profile_items()
                self._rebuild_table()
                return
            chosen = dialog.options()
            scope = dialog.scope
            profile_name = dialog.active_profile
            preview = dialog.preview_item or preview
            affected = self._affected_items(scope, preview, group)
            for record in self.items:
                record.options = replace(record.options, printer_name=chosen.printer_name)
            for record in affected:
                record.options = replace(chosen, page_indices=list(record.indices),
                                         copies=record.copies)
                record.profile_name = profile_name
                record.reset_for_retry()
                if record.state not in ("restricted", "invalid"):
                    record.state = "pending"
            self.default_options = replace(chosen, page_indices=[], copies=1)
            self._sync_profile_items()
            self._rebuild_table()
            self._update_summary()
            self._update_printer_hint()
            if len(affected) > 1 and scope == "selected":
                self.statusBar().showMessage(
                    tr("已同步修改 {p0} 个选中文件的打印配置。", p0=len(affected)), 6000)
        finally:
            dialog.deleteLater()

    def _affected_items(self, scope: str, preview: DocumentItem | None,
                        selected: list[DocumentItem] | None = None) -> list[DocumentItem]:
        if scope == "all":
            return list(self.items)
        if scope == "selected":
            return [item for item in self.items
                    if any(item is record for record in (selected or []))]
        if scope == "current":
            return [preview] if any(record is preview for record in self.items) else []
        return [item for item in self.items if item.kind == scope]

    def _sync_profile_items(self) -> None:
        for item in self.items:
            name = item.profile_name
            if not name:
                continue
            options = self.profile_store.options(name)
            if options is None:
                item.profile_name = ""
                continue
            updated = replace(options, page_indices=list(item.indices), copies=item.copies)
            if updated == item.options:
                continue
            item.options = updated
            item.reset_for_retry()
            if item.state not in ("restricted", "invalid"):
                item.state = "pending"

    def _printer_name(self) -> str:
        return self.default_options.printer_name or next(
            (item.options.printer_name for item in self.items if item.options.printer_name), "")

    def _update_printer_hint(self) -> None:
        row = self.table.currentRow()
        reference = self.items[row] if 0 <= row < len(self.items) else (
            next((item for item in self.items if item.selected), self.items[0] if self.items else None))
        name = (reference.options.printer_name if reference else "") or self._printer_name() or tr("未选择打印机")
        text = tr("打印机：{p0}", p0=name)
        if reference is not None and reference.options.paper is not None:
            from PyQt6.QtGui import QPageSize
            text += f" · {QPageSize(reference.options.paper).name()}"
        self.printer_label.setText(text)

    def _update_summary(self) -> None:
        selected = [item for item in self.items if item.selected and not item.restriction]
        pages = sum(len(item.indices) for item in selected)
        sheets = 0
        for item in selected:
            options = replace(item.options, page_indices=list(item.indices), copies=item.copies)
            try:
                sheets += len(build_sheets(item.page_count, options,
                                           lambda index, sizes=item.page_sizes: page_is_portrait(sizes[index]))) \
                    * max(1, item.copies)
            except Exception:
                continue
        self.summary.setText(
            tr("总计 {p0} 个文件 · 已选 {p1} 个 · 共 {p2} 页 · 耗纸 {p3} 张",
               p0=len(self.items), p1=len(selected), p2=pages, p3=sheets)
        )
        invalid = [item for item in selected if item.range_error or not item.indices]
        printer = self._printer_name()
        missing_printer = [item for item in selected
                           if not (item.options.printer_name or printer)]
        if not self.items:
            hint = tr("点击“添加文件”或直接拖入 PDF、Word、Excel。")
        elif not selected:
            hint = tr("请勾选要打印的文件。")
        elif invalid:
            hint = tr("有文件的页码范围无效，请检查红色输入框。")
        elif missing_printer:
            hint = tr("有文件没有设置打印机，请打开“批量打印设置”或选择带打印机的配置。")
        else:
            hint = tr("按列表顺序逐个发送到打印机；多份打印默认逐份装订。")
        self.action_hint.setText(hint)
        self.btn_start.setEnabled(
            bool(selected) and not invalid and not missing_printer and not self._printing)
        self.btn_settings.setEnabled(bool(self.items) and not self._printing)
        self.btn_add.setEnabled(not self._printing)
        self.btn_add_folder.setEnabled(not self._printing)
        self.check_all.setEnabled(bool(self.items) and not self._printing)
        self._update_selection_hint()
        self._sync_select_all()
        self._update_printer_hint()

    # ------------------------------------------------------------- printing
    def start_print(self) -> None:
        if self._printing:
            return
        self._commit_ranges()
        selected = [item for item in self.items if item.selected and not item.restriction]
        invalid = [item for item in selected if item.range_error or not item.indices]
        default_printer = self._printer_name()
        missing_printer = [
            item for item in selected
            if not (item.options.printer_name or default_printer)
        ]
        if not selected:
            QMessageBox.warning(self, tr("没有可打印的文件"), tr("请勾选至少一个要打印的文件。"))
            return
        if invalid:
            QMessageBox.warning(self, tr("页码范围无效"), tr("请先修正标记为红色的页码范围。"))
            return
        if missing_printer:
            QMessageBox.warning(
                self, tr("没有可用的打印机"),
                tr("有 {p0} 个文件没有设置打印机，请先在“批量打印设置”或配置中选择打印机。",
                   p0=len(missing_printer)),
            )
            return
        self._printing = True
        self.printed_files = 0
        for item in selected:
            item.state = "waiting"
            self._set_state(item, "waiting")
        self._update_summary()
        total = len(selected)
        failures: list[tuple[str, str]] = []
        cancelled = False
        progress = QProgressDialog(tr("正在准备打印…"), tr("取消"), 0, total * 1000, self)
        progress.setWindowTitle(tr("批量打印"))
        progress.setWindowModality(Qt.WindowModality.ApplicationModal)
        progress.setMinimumDuration(0)
        progress.setCancelButtonText(tr("取消"))
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.show()
        QApplication.processEvents()
        try:
            for index, item in enumerate(selected):
                if progress.wasCanceled():
                    cancelled = True
                    break
                self._set_state(item, "printing")
                item_printer = item.options.printer_name or default_printer
                if not item_printer:
                    failures.append((item.name, tr("没有可用的打印机。")))
                    self._set_state(item, "failed")
                    continue
                progress.setLabelText(tr("正在打印 {p0}（{p1}/{p2}） · {p3}", p0=item.name, p1=index + 1, p2=total, p3=item_printer))
                options = replace(item.options, page_indices=list(item.indices),
                                  copies=item.copies, printer_name=item_printer)

                def report(current: int, face_total: int, message: str,
                           base=index, record=item) -> None:
                    progress.setLabelText(f"{record.name} · {message}")
                    if face_total > 0:
                        overall = base + min(current, face_total) / face_total
                        progress.setValue(min(total * 1000 - 1, int(overall * total * 1000)))
                    QApplication.processEvents()

                try:
                    print_document(item.pdf_path, options, password=item.password,
                                   progress=report, cancel=progress.wasCanceled)
                except PrintCancelled:
                    self._set_state(item, "cancelled")
                    cancelled = True
                    break
                except Exception as exc:
                    failures.append((item.name, str(exc)))
                    self._set_state(item, "failed")
                    continue
                self.printed_files += 1
                self._set_state(item, "done")
                progress.setValue((index + 1) * 1000)
                QApplication.processEvents()
        finally:
            progress.close()
            progress.deleteLater()
            if cancelled:
                for record in selected:
                    if record.state == "waiting":
                        self._set_state(record, "cancelled")
            self._printing = False
            self._update_summary()
            if failures and not cancelled:
                details = "\n".join(f"{name}: {reason}" for name, reason in failures[:5])
                if len(failures) > 5:
                    details += "\n" + tr("另有 {p0} 个文件未完成。", p0=len(failures) - 5)
                QMessageBox.warning(
                    self, tr("部分文件未打印"),
                    tr("已发送 {p0} 个文件，{p1} 个未完成。\n\n{p2}",
                       p0=self.printed_files, p1=len(failures), p2=details),
                )
            if cancelled:
                QMessageBox.information(
                    self, tr("已取消打印"),
                    tr("已请求停止发送。已经交给打印机的页面可能仍会打印，可在系统打印队列中取消。"),
                )
            elif self.printed_files:
                self.statusBar().showMessage(tr("已发送 {p0} 个文件的打印任务", p0=self.printed_files), 8000)

    def _change_language(self, code: str) -> None:
        if code == i18n.current_language():
            return
        i18n.set_language(code)
        box = QMessageBox(self)
        box.setWindowTitle(tr("需要重启"))
        box.setText(tr("语言已更改，重启后生效。当前文件列表不会保留。"))
        restart = box.addButton(tr("立即重启"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("稍后"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is restart:
            self._restart_application()
        else:
            self.statusBar().showMessage(tr("语言已更改，重启后生效。"), 8000)

    def _restart_application(self) -> None:
        try:
            if getattr(sys, "frozen", False):
                program, arguments = sys.executable, []
            else:
                program = sys.executable
                arguments = [str(Path(__file__).with_name("main.py"))]
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            subprocess.Popen(
                [program, *arguments], cwd=str(Path(__file__).resolve().parent),
                close_fds=True, creationflags=creationflags,
            )
        except Exception as exc:
            QMessageBox.warning(self, tr("需要重启"), tr("无法自动重启：{p0}", p0=exc))
            return
        QApplication.quit()

    # ------------------------------------------------------------- lifecycle
    def _toggle_context_menu(self, checked: bool = False) -> None:
        try:
            if checked:
                context_menu.register()
                message = tr("已注册 PDF 右键菜单：选中单个 PDF 文件即可用本工具打印。")
            else:
                context_menu.unregister()
                message = tr("已取消 PDF 右键菜单注册。")
        except context_menu.ContextMenuError as exc:
            self.action_context_menu.setChecked(context_menu.is_registered())
            QMessageBox.warning(self, tr("右键菜单注册"), str(exc))
            return
        self.action_context_menu.setChecked(context_menu.is_registered())
        QMessageBox.information(self, tr("右键菜单注册"), message)

    def _show_about(self) -> None:
        QMessageBox.about(
            self, tr("关于批量打印"),
            tr("批量打印工具-By CRR\n\n支持 PDF、Word、Excel 的批量打印与预览。\n"
               "Word/Excel 需要本机安装 Microsoft Office 或 LibreOffice。\n"
               "所有文件均在本机处理，不上传网络。") + f"\n\nv{__version__}",
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt callback
        if self._printing:
            event.ignore()
            return
        if self._preview_source is not None:
            self._preview_source.close()
            self._preview_source = None
        shutil.rmtree(self._tempdir, ignore_errors=True)
        super().closeEvent(event)

    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt callback
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt callback
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.add_paths(paths)
            event.acceptProposedAction()
