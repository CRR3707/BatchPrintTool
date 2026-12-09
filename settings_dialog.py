"""The print settings dialog with a live sheet preview."""
from __future__ import annotations

from dataclasses import replace
import subprocess
import sys

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QPageSize
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from models import DocumentItem
from i18n import tr, translate_ui
from preview import PdfPreviewSource, SheetPreview
from print_engine import available_printers, supported_papers
from print_options import PAGE_ORDERS, PAPER_CHOICES, PrintOptions
from profile_store import ProfileError, ProfileStore
from ui_theme import make_app_icon, order_icon


def grid_for_pages(pages: int) -> tuple[int, int]:
    pages = max(1, min(int(pages), 36))
    fixed = {
        1: (1, 1), 2: (1, 2), 3: (1, 3), 4: (2, 2),
        5: (2, 3), 6: (2, 3), 7: (2, 4), 8: (2, 4),
        9: (3, 3), 10: (3, 4), 11: (3, 4), 12: (3, 4),
        13: (4, 4), 14: (4, 4), 15: (4, 4), 16: (4, 4),
    }
    if pages in fixed:
        return fixed[pages]
    columns = max(1, min(8, int(pages ** 0.5 + 0.999)))
    rows = max(1, min(8, (pages + columns - 1) // columns))
    if rows < columns:
        columns, rows = rows, columns
    return columns, rows


class SettingsDialog(QDialog):
    def __init__(self, parent, items: list[DocumentItem], preview_item: DocumentItem,
                 scope: str, options: PrintOptions,
                 profile_store: ProfileStore | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("打印设置")
        self.setWindowIcon(make_app_icon())
        self.setMinimumSize(1080, 680)
        available = self.screen().availableGeometry()
        self.resize(min(1200, available.width() - 40), min(780, available.height() - 60))
        self.items = list(items)
        self.preview_item = preview_item
        self.scope = scope
        self.profile_store = profile_store or ProfileStore()
        self.active_profile = ""
        self._source: PdfPreviewSource | None = None
        self._loading = True
        self._syncing_grid = False
        self._syncing_scope = False
        self._syncing_profile = False
        self._order_mode = options.page_order
        self._multi_grid = (max(1, options.columns), max(1, options.rows))
        self._order_buttons: dict[str, QToolButton] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._build_categories(), 0)
        body.addWidget(self._build_settings(), 0)
        body.addLayout(self._build_preview(), 1)
        root.addLayout(body, 1)
        root.addLayout(self._build_footer())

        self._apply_options(options)
        self._set_scope(scope, preview=False)
        if self.preview_item is not None:
            self._set_preview_item(self.preview_item)
        self._loading = False
        self._update_control_visibility()
        self._refresh_preview()
        self.preview.sheet_changed.connect(self._update_navigation)
        self._update_navigation(self.preview.sheet_index)
        translate_ui(self)

    # ------------------------------------------------------------------ UI
    def _build_categories(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("card")
        frame.setFixedWidth(176)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(6)
        title = QLabel("文档范围")
        title.setObjectName("section")
        layout.addWidget(title)
        self.category_list = QListWidget()
        self.category_list.setFixedWidth(158)
        counts = {
            "pdf": sum(1 for item in self.items if item.kind == "pdf"),
            "word": sum(1 for item in self.items if item.kind == "word"),
            "excel": sum(1 for item in self.items if item.kind == "excel"),
        }
        rows = (
            ("all", tr("全部文件 ({p0})", p0=len(self.items))),
            ("pdf", tr("PDF 文档 ({p0})", p0=counts["pdf"])),
            ("word", tr("Word 文档 ({p0})", p0=counts["word"])),
            ("excel", tr("Excel 表格 ({p0})", p0=counts["excel"])),
            ("current", tr("当前文档")),
        )
        for scope, text in rows:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, scope)
            if scope in counts and counts[scope] == 0:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.category_list.addItem(item)
        self.category_list.currentItemChanged.connect(self._on_category_changed)
        layout.addWidget(self.category_list, 1)
        hint = QLabel("左侧选择设置范围，右侧调整参数并核对预览。")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return frame

    def _build_settings(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(400)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("settingsInner")
        inner.setStyleSheet("background:#FFFFFF;")
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        scroll.setWidget(inner)
        scroll.viewport().setStyleSheet("background:#FFFFFF;")

        title = QLabel("打印设置")
        title.setObjectName("title")
        layout.addWidget(title)

        profile_row = QHBoxLayout()
        profile_row.setSpacing(6)
        self.combo_profile = QComboBox()
        self.combo_profile.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo_profile.currentIndexChanged.connect(self._on_profile_selected)
        self.btn_save_profile = QPushButton("保存配置…")
        self.btn_save_profile.setFixedWidth(116)
        self.btn_save_profile.clicked.connect(self._save_profile)
        self.btn_delete_profile = QPushButton("删除")
        self.btn_delete_profile.setFixedWidth(64)
        self.btn_delete_profile.setEnabled(False)
        self.btn_delete_profile.clicked.connect(self._delete_profile)
        profile_row.addWidget(self.combo_profile, 1)
        profile_row.addWidget(self.btn_save_profile)
        profile_row.addWidget(self.btn_delete_profile)
        layout.addWidget(self._field("打印配置", profile_row))
        self.profile_hint = QLabel("选择配置可复用版式；保存后可在文件列表最右侧逐份选择。")
        self.profile_hint.setObjectName("hint")
        self.profile_hint.setWordWrap(True)
        layout.addWidget(self.profile_hint)

        printer_row = QHBoxLayout()
        printer_row.setSpacing(6)
        self.combo_printer = QComboBox()
        self.combo_printer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo_printer.currentIndexChanged.connect(self._on_printer_changed)
        self.btn_printer_props = QPushButton("属性")
        self.btn_printer_props.setFixedWidth(96)
        self.btn_printer_props.clicked.connect(self._show_printer_properties)
        printer_row.addWidget(self.combo_printer, 1)
        printer_row.addWidget(self.btn_printer_props)
        layout.addWidget(self._field("打印机", printer_row))

        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.addTab(self._build_normal_tab(), "页面大小")
        self.tabs.addTab(self._build_multi_tab(), "一张多页")
        self.tabs.addTab(self._build_booklet_tab(), "小册子")
        layout.addWidget(self.tabs)
        self._resize_tabs()

        layout.addWidget(self._section("页面设置"))
        self.combo_paper = QComboBox()
        self.combo_paper.currentIndexChanged.connect(self._changed)
        layout.addWidget(self._field("纸张大小", self.combo_paper))
        self.combo_scale = QComboBox()
        self.combo_scale.addItem("缩小过大页面", "shrink")
        self.combo_scale.addItem("适合纸张", "fit")
        self.combo_scale.addItem("实际大小（100%）", "actual")
        self.combo_scale.currentIndexChanged.connect(self._changed)
        layout.addWidget(self._field("页面缩放", self.combo_scale))
        self.spin_margin = QDoubleSpinBox()
        self.spin_margin.setRange(0, 50)
        self.spin_margin.setDecimals(1)
        self.spin_margin.setSingleStep(1)
        self.spin_margin.setSuffix(tr(" 毫米"))
        self.spin_margin.valueChanged.connect(self._changed)
        layout.addWidget(self._field("页边距", self.spin_margin))
        orientation = QHBoxLayout()
        orientation.setSpacing(14)
        self.radio_portrait = QRadioButton("纵向")
        self.radio_landscape = QRadioButton("横向")
        self.radio_portrait.setChecked(True)
        group = QButtonGroup(self)
        group.addButton(self.radio_portrait)
        group.addButton(self.radio_landscape)
        self.radio_portrait.toggled.connect(self._changed)
        orientation.addWidget(self.radio_portrait)
        orientation.addWidget(self.radio_landscape)
        orientation.addStretch(1)
        layout.addWidget(self._field("纸张方向", orientation))
        self.check_grayscale = QCheckBox("灰度打印")
        self.check_grayscale.toggled.connect(self._changed)
        layout.addWidget(self.check_grayscale)

        layout.addWidget(self._section("双面与份数"))
        self.check_duplex = QCheckBox("使用双面打印")
        self.check_duplex.toggled.connect(self._changed)
        layout.addWidget(self.check_duplex)
        self.combo_duplex_mode = QComboBox()
        self.combo_duplex_mode.addItem("沿长边装订", "long_edge")
        self.combo_duplex_mode.addItem("沿短边装订", "short_edge")
        self.combo_duplex_mode.currentIndexChanged.connect(self._changed)
        self.duplex_field = self._field("双面装订", self.combo_duplex_mode)
        layout.addWidget(self.duplex_field)
        self.check_collate = QCheckBox("逐份打印（多份时按份装订）")
        self.check_collate.setChecked(True)
        self.check_collate.toggled.connect(self._changed)
        layout.addWidget(self.check_collate)

        layout.addWidget(self._section("内容"))
        self.combo_content = QComboBox()
        self.combo_content.addItem("文档和标注", True)
        self.combo_content.addItem("仅文档", False)
        self.combo_content.currentIndexChanged.connect(self._changed)
        layout.addWidget(self._field("打印内容", self.combo_content))
        self.check_auto_center = QCheckBox("自动居中")
        self.check_auto_center.setChecked(True)
        self.check_auto_center.toggled.connect(self._changed)
        layout.addWidget(self.check_auto_center)
        self.check_auto_rotate = QCheckBox("自动旋转")
        self.check_auto_rotate.setToolTip("页面方向与纸张方向不一致时，旋转 90° 以填满可打印区域。")
        self.check_auto_rotate.toggled.connect(self._changed)
        layout.addWidget(self.check_auto_rotate)
        self.check_reverse = QCheckBox("按相反页序打印")
        self.check_reverse.toggled.connect(self._changed)
        layout.addWidget(self.check_reverse)
        layout.addStretch(1)
        return scroll

    def _build_normal_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)
        label = QLabel("每张纸打印 1 页。纸张大小、方向和边距在下方设置。")
        label.setWordWrap(True)
        label.setObjectName("hint")
        layout.addWidget(label)
        layout.addStretch(1)
        return page

    def _build_multi_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.spin_pages = QSpinBox()
        self.spin_pages.setRange(1, 36)
        self.spin_pages.valueChanged.connect(self._on_pages_changed)
        row.addWidget(self._field("每张页数", self.spin_pages), 1)
        self.spin_columns = QSpinBox()
        self.spin_columns.setRange(1, 6)
        self.spin_columns.valueChanged.connect(self._on_grid_changed)
        row.addWidget(self._field("列", self.spin_columns), 1)
        self.spin_rows = QSpinBox()
        self.spin_rows.setRange(1, 6)
        self.spin_rows.valueChanged.connect(self._on_grid_changed)
        row.addWidget(self._field("行", self.spin_rows), 1)
        layout.addLayout(row)
        layout.addWidget(self._section("页面顺序"))
        order_row = QHBoxLayout()
        order_row.setSpacing(2)
        self.order_group = QButtonGroup(self)
        for mode, tip in PAGE_ORDERS:
            button = QToolButton()
            button.setCheckable(True)
            button.setIcon(order_icon(mode))
            button.setIconSize(QSize(34, 27))
            button.setToolTip(tr(tip))
            button.setAccessibleName(tr(tip))
            button.clicked.connect(lambda checked=False, value=mode: self._set_order(value))
            self.order_group.addButton(button)
            self._order_buttons[mode] = button
            order_row.addWidget(button)
        order_row.addStretch(1)
        layout.addLayout(order_row)
        self.check_borders = QCheckBox("打印页面边框")
        self.check_borders.toggled.connect(self._changed)
        layout.addWidget(self.check_borders)
        layout.addStretch(1)
        return page

    def _build_booklet_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 12, 10, 10)
        layout.setSpacing(8)
        note = QLabel("每面 2 页，自动编排对折后的页序；纸张横向输出。")
        note.setWordWrap(True)
        note.setObjectName("hint")
        layout.addWidget(note)
        self.combo_binding = QComboBox()
        self.combo_binding.addItem("左侧装订", "left")
        self.combo_binding.addItem("右侧装订", "right")
        self.combo_binding.currentIndexChanged.connect(self._changed)
        layout.addWidget(self._field("装订方向", self.combo_binding))
        self.combo_sides = QComboBox()
        self.combo_sides.addItem("双面（自动双面打印机）", "both")
        self.combo_sides.addItem("仅正面（手动双面第 1 步）", "front")
        self.combo_sides.addItem("仅反面（手动双面第 2 步）", "back")
        self.combo_sides.currentIndexChanged.connect(self._changed)
        layout.addWidget(self._field("本次打印", self.combo_sides))
        layout.addStretch(1)
        return page

    def _build_preview(self) -> QVBoxLayout:
        layout = QVBoxLayout()
        layout.setSpacing(6)
        file_bar = QHBoxLayout()
        file_bar.setSpacing(6)
        self.btn_prev_file = QPushButton("‹ 上一文件")
        self.btn_prev_file.setToolTip("切换到队列中的上一个文件预览")
        self.btn_prev_file.clicked.connect(self.previous_file)
        self.btn_next_file = QPushButton("下一文件 ›")
        self.btn_next_file.setToolTip("切换到队列中的下一个文件预览")
        self.btn_next_file.clicked.connect(self.next_file)
        self.label_file = QLabel("文件 0 / 0")
        self.label_file.setObjectName("hint")
        self.label_file.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        file_bar.addWidget(self.btn_prev_file)
        file_bar.addWidget(self.label_file, 1)
        file_bar.addWidget(self.btn_next_file)
        layout.addLayout(file_bar)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(6)
        self.btn_prev = QToolButton()
        self.btn_prev.setText("‹")
        self.btn_prev.setToolTip("上一张纸")
        self.btn_prev.clicked.connect(self.preview_previous)
        self.btn_next = QToolButton()
        self.btn_next.setText("›")
        self.btn_next.setToolTip("下一张纸")
        self.btn_next.clicked.connect(self.preview_next)
        self.label_sheet = QLabel("第 1 / 1 张纸")
        self.label_sheet.setObjectName("hint")
        toolbar.addWidget(self.btn_prev)
        toolbar.addWidget(self.label_sheet)
        toolbar.addWidget(self.btn_next)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)
        self.preview = SheetPreview()
        layout.addWidget(self.preview, 1)
        self.summary_label = QLabel()
        self.summary_label.setObjectName("summary")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)
        return layout

    def _build_footer(self) -> QHBoxLayout:
        footer = QHBoxLayout()
        footer.setSpacing(10)
        footer.addWidget(QLabel("应用于"))
        self.combo_scope = QComboBox()
        self.combo_scope.setMinimumWidth(150)
        for scope, text in (
            ("all", "全部文件"), ("pdf", "全部 PDF"), ("word", "全部 Word"),
            ("excel", "全部 Excel"), ("current", "当前文档"),
        ):
            self.combo_scope.addItem(text, scope)
        self.combo_scope.currentIndexChanged.connect(self._on_scope_changed)
        footer.addWidget(self.combo_scope)
        self.btn_current = QPushButton("当前文档")
        self.btn_current.clicked.connect(self._use_current_document)
        footer.addWidget(self.btn_current)
        footer.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_ok = QPushButton("确定")
        self.btn_ok.setProperty("primary", True)
        self.btn_ok.clicked.connect(self.accept)
        footer.addWidget(self.btn_cancel)
        footer.addWidget(self.btn_ok)
        return footer

    def _field(self, caption: str, control) -> QWidget:
        field = QWidget()
        layout = QVBoxLayout(field)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        label = QLabel(caption)
        label.setObjectName("section")
        layout.addWidget(label)
        if isinstance(control, QWidget):
            layout.addWidget(control)
        else:
            layout.addLayout(control)
        return field

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        return label

    # ------------------------------------------------------------- printer
    def _reload_printers(self) -> None:
        current = self.combo_printer.currentText()
        self.combo_printer.blockSignals(True)
        self.combo_printer.clear()
        names = available_printers()
        if names:
            self.combo_printer.addItems(names)
            if current in names:
                self.combo_printer.setCurrentText(current)
            else:
                self.combo_printer.setCurrentIndex(0)
        else:
            self.combo_printer.setPlaceholderText("未找到可用打印机")
            self.combo_printer.setEnabled(False)
        self.combo_printer.blockSignals(False)

    def _on_printer_changed(self) -> None:
        self._reload_papers()
        self._changed()

    def _reload_papers(self) -> None:
        wanted = self.combo_paper.currentData()
        name = self.combo_printer.currentText() if self.combo_printer.isEnabled() else ""
        ids = supported_papers(name)
        if not ids:
            ids = list(PAPER_CHOICES)
        self.combo_paper.blockSignals(True)
        self.combo_paper.clear()
        for paper in ids:
            size = QPageSize(paper)
            self.combo_paper.addItem(size.name(), paper)
        index = self.combo_paper.findData(wanted)
        if index < 0:
            index = self.combo_paper.findData(QPageSize.PageSizeId.A4)
        self.combo_paper.setCurrentIndex(max(0, index))
        self.combo_paper.blockSignals(False)

    def _show_printer_properties(self) -> None:
        name = self.combo_printer.currentText()
        if not name or sys.platform != "win32":
            return
        try:
            subprocess.Popen(
                ["rundll32.exe", "printui.dll,PrintUIEntry", "/p", "/n", name],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            pass

    # ------------------------------------------------------------- profiles
    def _reload_profiles(self, selected: str = "") -> None:
        names = self.profile_store.names()
        self._syncing_profile = True
        try:
            self.combo_profile.clear()
            self.combo_profile.addItem(tr("手动设置"), "")
            for name in names:
                self.combo_profile.addItem(name, name)
            index = self.combo_profile.findData(selected) if selected else 0
            self.combo_profile.setCurrentIndex(max(0, index))
        finally:
            self._syncing_profile = False
        self.active_profile = selected if selected in names else ""
        self.btn_delete_profile.setEnabled(bool(self.active_profile))
        if self.active_profile:
            self.profile_hint.setText(tr("当前使用配置：{p0}", p0=self.active_profile))
        elif names:
            self.profile_hint.setText(tr("选择配置可复用版式；保存后可在文件列表最右侧逐份选择。"))
        else:
            self.profile_hint.setText(tr("还没有保存的打印配置。调整好设置后点“保存配置…”。"))

    def _on_profile_selected(self) -> None:
        if self._syncing_profile:
            return
        name = self.combo_profile.currentData() or ""
        if not name:
            self.active_profile = ""
            self.btn_delete_profile.setEnabled(False)
            self._save_current_to_item()
            return
        options = self.profile_store.options(name)
        if options is None:
            QMessageBox.warning(self, tr("打印配置"), tr("找不到配置“{p0}”。", p0=name))
            self._reload_profiles("")
            return
        self._loading = True
        try:
            self._apply_options(options)
        finally:
            self._loading = False
        self.active_profile = name
        self.btn_delete_profile.setEnabled(True)
        self.profile_hint.setText(tr("当前使用配置：{p0}", p0=name))
        self._update_control_visibility()
        self._refresh_preview()
        self._save_current_to_item()

    def _save_profile(self) -> None:
        default = self.active_profile or tr("我的打印配置")
        name, ok = QInputDialog.getText(self, tr("保存打印配置"), tr("配置名称："), text=default)
        if not ok:
            return
        name = name.strip()
        if not name:
            return
        if name in self.profile_store.names():
            if QMessageBox.question(
                self, tr("覆盖打印配置"), tr("配置“{p0}”已经存在，要覆盖吗？", p0=name),
            ) != QMessageBox.StandardButton.Yes:
                return
        try:
            self.profile_store.save(name, self._collect_options())
        except ProfileError as exc:
            QMessageBox.warning(self, tr("保存打印配置"), str(exc))
            return
        self._reload_profiles(name)
        self.profile_hint.setText(tr("已保存配置：{p0}", p0=name))
        self._save_current_to_item()

    def _delete_profile(self) -> None:
        name = self.combo_profile.currentData() or ""
        if not name:
            return
        if QMessageBox.question(
            self, tr("删除打印配置"), tr("要删除配置“{p0}”吗？", p0=name),
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.profile_store.delete(name)
        except ProfileError as exc:
            QMessageBox.warning(self, tr("删除打印配置"), str(exc))
            return
        self._reload_profiles("")
        self.profile_hint.setText(tr("已删除配置：{p0}", p0=name))
        self._save_current_to_item()

    def _save_current_to_item(self) -> None:
        """Persist the visible settings to the currently previewed file."""
        item = self.preview_item
        if item is None or self._loading:
            return
        options = replace(
            self._collect_options(),
            page_indices=list(item.indices),
            copies=item.copies,
        )
        name = self.active_profile
        if options == item.options and name == item.profile_name:
            return
        item.options = options
        item.profile_name = name
        item.reset_for_retry()

    # --------------------------------------------------------------- scope
    def _scope_items(self, scope: str) -> list[DocumentItem]:
        if scope == "all":
            return list(self.items)
        if scope == "current":
            return [self.preview_item] if self.preview_item is not None else []
        return [item for item in self.items if item.kind == scope]

    def _first_for_scope(self, scope: str) -> DocumentItem | None:
        items = self._scope_items(scope)
        if scope == "all":
            selected = next((item for item in items if item.selected), None)
            return selected or (items[0] if items else None)
        if scope == "current" and self.preview_item is not None:
            return self.preview_item
        return items[0] if items else None

    def _set_scope(self, scope: str, *, preview: bool = True) -> None:
        if not self._scope_items(scope):
            scope = "all"
        self.scope = scope
        self._syncing_scope = True
        index = self.combo_scope.findData(scope)
        self.combo_scope.setCurrentIndex(max(0, index))
        row = 0
        for position in range(self.category_list.count()):
            if self.category_list.item(position).data(Qt.ItemDataRole.UserRole) == scope:
                row = position
                break
        self.category_list.setCurrentRow(row)
        self._syncing_scope = False
        if preview:
            item = self._first_for_scope(scope)
            if item is not None and item is not self.preview_item:
                self._set_preview_item(item)
            elif item is not None:
                self._refresh_preview()
        self.btn_current.setEnabled(self.preview_item is not None)

    def _on_category_changed(self, current: QListWidgetItem | None, previous=None) -> None:
        if self._syncing_scope or current is None:
            return
        self._set_scope(current.data(Qt.ItemDataRole.UserRole))

    def _on_scope_changed(self) -> None:
        if self._syncing_scope:
            return
        self._set_scope(self.combo_scope.currentData() or "all")

    def _use_current_document(self) -> None:
        if self.preview_item is not None:
            self._set_scope("current", preview=False)

    def _set_preview_item(self, item: DocumentItem) -> None:
        self._save_current_to_item()
        if self._source is not None:
            self._source.close()
            self._source = None
        self.preview_item = item
        self._load_item_settings(item)
        try:
            self._source = PdfPreviewSource(item.pdf_path, item.password)
        except Exception as exc:
            self._source = None
            self.preview.source = None
            self.preview.sheets = []
            self.preview.update()
            self.summary_label.setText(tr("无法预览：{p0}", p0=exc))
            self._update_file_navigation()
            return
        self.preview.set_document(self._source, self._collect_options())
        self._refresh_preview()

    def _load_item_settings(self, item: DocumentItem) -> None:
        """Load the file's own saved profile/options into the settings controls."""
        profile = item.profile_name if item.profile_name in self.profile_store.names() else ""
        options = self.profile_store.options(profile) if profile else item.options
        self._loading = True
        try:
            self._apply_options(options)
        finally:
            self._loading = False
        self._reload_profiles(profile)
        self._update_control_visibility()

    # ------------------------------------------------------------- options
    def _apply_options(self, options: PrintOptions) -> None:
        self._reload_printers()
        index = self.combo_printer.findText(options.printer_name)
        if index >= 0:
            self.combo_printer.setCurrentIndex(index)
        self._reload_papers()
        index = self.combo_paper.findData(options.paper)
        if index >= 0:
            self.combo_paper.setCurrentIndex(index)
        self.radio_landscape.setChecked(options.orientation == "landscape")
        self.radio_portrait.setChecked(options.orientation != "landscape")
        self.spin_margin.setValue(float(options.margin_mm))
        index = self.combo_scale.findData(options.scale_mode)
        self.combo_scale.setCurrentIndex(max(0, index))
        self.check_grayscale.setChecked(options.color_mode == "grayscale")
        self.check_duplex.setChecked(options.duplex != "none")
        index = self.combo_duplex_mode.findData(options.duplex if options.duplex != "none" else "long_edge")
        self.combo_duplex_mode.setCurrentIndex(max(0, index))
        self.check_collate.setChecked(bool(options.collate))
        index = self.combo_content.findData(bool(options.print_annotations))
        self.combo_content.setCurrentIndex(max(0, index))
        self.check_auto_center.setChecked(bool(options.auto_center))
        self.check_auto_rotate.setChecked(bool(options.auto_rotate))
        self.check_reverse.setChecked(bool(options.reverse))
        self.check_borders.setChecked(bool(options.borders))
        self.check_borders.setChecked(bool(options.borders))
        self.check_duplex.setChecked(options.duplex != "none")
        self._set_order(options.page_order)
        index = self.combo_binding.findData(options.booklet_binding)
        self.combo_binding.setCurrentIndex(max(0, index))
        index = self.combo_sides.findData(options.booklet_sides)
        self.combo_sides.setCurrentIndex(max(0, index))
        if options.layout == "booklet":
            self.tabs.setCurrentIndex(2)
            self._set_grid(2, 1)
        elif options.columns * options.rows > 1:
            self.tabs.setCurrentIndex(1)
            self._set_grid(options.columns, options.rows)
            self.spin_pages.setValue(options.columns * options.rows)
        else:
            self.tabs.setCurrentIndex(0)
            self._set_grid(1, 1)
            self.spin_pages.setValue(1)
        self._multi_grid = ((max(1, options.columns), max(1, options.rows))
                            if options.columns * options.rows > 1 else (1, 2))
        if options.layout == "booklet":
            self._multi_grid = (1, 2)
        self._resize_tabs()
        self._update_control_visibility()

    def _collect_options(self) -> PrintOptions:
        tab = self.tabs.currentIndex()
        if tab == 2:
            layout = "booklet"
            columns, rows = 2, 1
        elif tab == 1:
            layout = "normal"
            columns, rows = self.spin_columns.value(), self.spin_rows.value()
        else:
            layout = "normal"
            columns, rows = 1, 1
        duplex = "none"
        if self.check_duplex.isChecked() and tab != 2:
            duplex = self.combo_duplex_mode.currentData() or "long_edge"
        printer = self.combo_printer.currentText() if self.combo_printer.isEnabled() else ""
        return PrintOptions(
            printer_name=printer,
            paper=self.combo_paper.currentData(),
            orientation="landscape" if self.radio_landscape.isChecked() else "portrait",
            margin_mm=self.spin_margin.value(),
            scale_mode=self.combo_scale.currentData() or "shrink",
            color_mode="grayscale" if self.check_grayscale.isChecked() else "color",
            duplex=duplex,
            collate=self.check_collate.isChecked(),
            layout=layout,
            columns=columns,
            rows=rows,
            page_order=self._order_mode,
            borders=self.check_borders.isChecked(),
            reverse=self.check_reverse.isChecked(),
            print_annotations=bool(self.combo_content.currentData()),
            auto_center=self.check_auto_center.isChecked(),
            auto_rotate=self.check_auto_rotate.isChecked(),
            booklet_binding=self.combo_binding.currentData() or "left",
            booklet_sides=self.combo_sides.currentData() or "both",
            page_indices=list(self.preview_item.indices) if self.preview_item else [],
            copies=self.preview_item.copies if self.preview_item else 1,
        )

    def options(self) -> PrintOptions:
        return self._collect_options()

    # ------------------------------------------------------------ reactions
    def _set_grid(self, columns: int, rows: int) -> None:
        self._syncing_grid = True
        try:
            self.spin_columns.setValue(max(1, min(6, columns)))
            self.spin_rows.setValue(max(1, min(6, rows)))
            self.spin_pages.setValue(self.spin_columns.value() * self.spin_rows.value())
        finally:
            self._syncing_grid = False

    def _on_pages_changed(self, value: int) -> None:
        if self._loading or self._syncing_grid:
            return
        columns, rows = grid_for_pages(value)
        self._syncing_grid = True
        try:
            self.spin_columns.setValue(columns)
            self.spin_rows.setValue(rows)
        finally:
            self._syncing_grid = False
        self._multi_grid = (columns, rows)
        self._changed()

    def _on_grid_changed(self) -> None:
        if self._loading or self._syncing_grid:
            return
        columns, rows = self.spin_columns.value(), self.spin_rows.value()
        self._multi_grid = (columns, rows)
        self._syncing_grid = True
        try:
            self.spin_pages.setValue(columns * rows)
        finally:
            self._syncing_grid = False
        self._changed()

    def _on_tab_changed(self, index: int) -> None:
        if self._loading:
            return
        if index == 2:
            self._set_grid(2, 1)
        elif index == 1:
            self._set_grid(*self._multi_grid)
            self.spin_pages.setValue(self.spin_columns.value() * self.spin_rows.value())
        else:
            self._set_grid(1, 1)
        self._resize_tabs()
        self._update_control_visibility()
        self._changed()

    def _resize_tabs(self) -> None:
        page = self.tabs.currentWidget()
        if page is None:
            return
        self.tabs.setFixedHeight(max(112, min(270, page.sizeHint().height() + 38)))

    def _set_order(self, mode: str) -> None:
        self._order_mode = mode
        button = self._order_buttons.get(mode)
        if button is not None:
            button.setChecked(True)
        if not self._loading:
            self._changed()

    def _update_control_visibility(self) -> None:
        tab = self.tabs.currentIndex()
        multi = tab == 1
        booklet = tab == 2
        enabled_order = multi and max(1, self.spin_columns.value() * self.spin_rows.value()) > 1
        for button in self._order_buttons.values():
            button.setEnabled(enabled_order)
        self.check_borders.setEnabled(enabled_order)
        if booklet:
            self.check_duplex.setChecked(True)
            self.check_duplex.setEnabled(False)
            self.combo_duplex_mode.setEnabled(False)
            self.duplex_field.setEnabled(False)
        else:
            self.check_duplex.setEnabled(True)
            self.combo_duplex_mode.setEnabled(self.check_duplex.isChecked())
            self.duplex_field.setEnabled(self.check_duplex.isChecked())
        self.btn_printer_props.setEnabled(bool(self.combo_printer.currentText()) and self.combo_printer.isEnabled())
        self.btn_current.setEnabled(self.preview_item is not None)

    def _changed(self) -> None:
        if self._loading:
            return
        if self.active_profile and not self._syncing_profile:
            self._syncing_profile = True
            try:
                self.combo_profile.setCurrentIndex(0)
            finally:
                self._syncing_profile = False
            self.active_profile = ""
            self.btn_delete_profile.setEnabled(False)
            self.profile_hint.setText(tr("设置已修改；保存为新配置可复用。"))
        self._update_control_visibility()
        self._refresh_preview()

    def _refresh_preview(self) -> None:
        options = self._collect_options()
        self.preview.set_options(options)
        self._update_navigation(self.preview.sheet_index)
        if self.preview_item is None:
            self.summary_label.setText(tr("当前没有可打印的文档。"))
            return
        if self.preview_item.range_error:
            self.summary_label.setText(tr("页码范围无效：{p0}", p0=self.preview_item.range_error))
            self._update_file_navigation()
            return
        sheets = self.preview.sheet_count
        paper = QPageSize(options.paper or QPageSize.PageSizeId.A4).name()
        direction = tr("横向") if options.orientation == "landscape" or options.layout == "booklet" else tr("纵向")
        self.summary_label.setText(
            tr("{p0} 页内容 → 需要 {p1} 张纸 · {p2} {p3} · 实际页边距 {p4} 毫米",
               p0=len(self.preview_item.indices), p1=sheets, p2=direction, p3=paper,
               p4=f"{options.margin_mm:.1f}")
        )
        self._update_file_navigation()

    def _update_navigation(self, index: int) -> None:
        total = self.preview.sheet_count
        current = index + 1 if total else 0
        self.label_sheet.setText(tr("第 {p0} / {p1} 张纸", p0=current, p1=total) if total else tr("没有可打印的纸张"))
        self.btn_prev.setEnabled(current > 1)
        self.btn_next.setEnabled(0 < current < total)

    def _preview_navigation_items(self) -> list[DocumentItem]:
        if self.scope in ("pdf", "word", "excel"):
            return self._scope_items(self.scope) or list(self.items)
        return list(self.items)

    def _update_file_navigation(self) -> None:
        files = self._preview_navigation_items()
        current = -1
        if self.preview_item is not None:
            current = next((index for index, item in enumerate(files) if item is self.preview_item), -1)
        if current >= 0:
            self.label_file.setText(tr("文件 {p0} / {p1} · {p2}", p0=current + 1, p1=len(files), p2=self.preview_item.name))
            self.label_file.setToolTip(f"{current + 1} / {len(files)} · {self.preview_item.path}")
        else:
            self.label_file.setText(tr("文件 0 / 0"))
            self.label_file.setToolTip("")
        enabled = len(files) > 1 and current >= 0
        self.btn_prev_file.setEnabled(enabled)
        self.btn_next_file.setEnabled(enabled)

    def previous_file(self) -> None:
        self._switch_file(-1)

    def next_file(self) -> None:
        self._switch_file(1)

    def _switch_file(self, delta: int) -> None:
        files = self._preview_navigation_items()
        if len(files) < 2:
            return
        current = next((index for index, item in enumerate(files) if item is self.preview_item), 0)
        target = files[(current + delta) % len(files)]
        if target is not self.preview_item:
            self._set_preview_item(target)

    def preview_previous(self) -> None:
        self.preview.previous_sheet()

    def preview_next(self) -> None:
        self.preview.next_sheet()

    def done(self, result: int) -> None:  # noqa: N802 - Qt callback
        if self._source is not None:
            self._source.close()
            self._source = None
        super().done(result)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt callback
        if self._source is not None:
            self._source.close()
            self._source = None
        super().closeEvent(event)
