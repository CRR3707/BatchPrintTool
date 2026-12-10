"""Standalone batch print tool tests (PDF path; Office conversion is environment-dependent)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys

import pymupdf
import pytest
from PyQt6.QtCore import QPoint, QRectF, Qt
from PyQt6.QtGui import QPageSize
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QToolButton

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from batch_window import BatchPrintWindow
from models import DocumentItem, parse_page_range
from office_convert import ConversionError, convert_to_pdf, document_kind
from print_engine import print_document
from print_options import PrintOptions, build_sheets, content_target, face_cells
from profile_store import ProfileStore
from settings_dialog import SettingsDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _pdf(path: Path, pages: int) -> str:
    with pymupdf.open() as document:
        for number in range(pages):
            page = document.new_page(width=300, height=400)
            page.insert_text((30, 60), f"{path.stem}-{number + 1}")
        document.save(path)
    return str(path)


def test_page_range_and_sheet_imposition():
    assert parse_page_range("1-3, 5", 5) == [0, 1, 2, 4]
    options = PrintOptions(page_indices=[0, 1, 2, 3], columns=1, rows=2)
    sheets = build_sheets(4, options, lambda index: True)
    assert [(sheet.front, sheet.back) for sheet in sheets] == [((0, 1), ()), ((2, 3), ())]
    options = PrintOptions(page_indices=[0, 1, 2, 3], columns=1, rows=2, duplex="long_edge")
    sheets = build_sheets(4, options, lambda index: True)
    assert len(sheets) == 1
    assert sheets[0].front == (0, 1) and sheets[0].back == (2, 3)
    options = PrintOptions(page_indices=list(range(3)), columns=2, rows=2, page_order="row_rl")
    cells = list(face_cells(QRectF(0, 0, 200, 200), (0, 1, 2), options))
    assert [(index, round(cell.center().x()), round(cell.center().y())) for index, cell in cells] == [
        (0, 150, 50), (1, 50, 50), (2, 150, 150),
    ]


def test_content_target_center_and_rotation():
    options = PrintOptions(auto_center=True, auto_rotate=True)
    target, rotation = content_target(QRectF(0, 0, 200, 100), (300, 400), 1.0, options)
    assert rotation == 90
    assert target.width() > target.height()
    options = PrintOptions(auto_center=False)
    target, rotation = content_target(QRectF(10, 20, 200, 200), (300, 400), 1.0, options)
    assert rotation == 0
    assert target.x() == 10 and target.y() == 20


@pytest.mark.parametrize("columns,rows,expected", [(1, 2, 2), (2, 2, 1), (2, 3, 1)])
def test_print_to_pdf_n_up(qapp, tmp_path, columns, rows, expected):
    source = _pdf(tmp_path / "source.pdf", 4)
    output = tmp_path / "printed.pdf"
    options = PrintOptions(page_indices=[0, 1, 2, 3], columns=columns, rows=rows,
                           paper=QPageSize.PageSizeId.A4, printer_name="")
    print_document(source, options, output_path=str(output))
    with pymupdf.open(output) as document:
        assert len(document) == expected
        assert document[0].rect.width == pytest.approx(210 / 25.4 * 72, abs=1)


def test_print_to_pdf_omits_annotations(qapp, tmp_path):
    source = tmp_path / "annotated.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=300, height=400)
        annotation = page.add_rect_annot(pymupdf.Rect(50, 50, 250, 250))
        annotation.set_colors(stroke=(1, 0, 0), fill=(1, 0, 0))
        annotation.update()
        document.save(source)
    output = tmp_path / "without-annotations.pdf"
    print_document(str(source), PrintOptions(page_indices=[0], paper=QPageSize.PageSizeId.A4,
                                             print_annotations=False), output_path=str(output))
    with pymupdf.open(output) as document:
        image = document[0].get_pixmap(colorspace=pymupdf.csRGB, alpha=False)
        samples = image.samples
        assert not any(samples[index] > 200 and samples[index + 1] < 80
                       for index in range(0, len(samples), 3))


def test_batch_window_queue_and_summary(qapp, tmp_path):
    first = _pdf(tmp_path / "first.pdf", 2)
    second = _pdf(tmp_path / "second.pdf", 3)
    window = BatchPrintWindow()
    try:
        window.add_paths([first, second])
        assert len(window.items) == 2
        assert window.table.rowCount() == 2
        assert "2 个文件" in window.summary.text()
        assert "5 页" in window.summary.text()
        assert "5 张" in window.summary.text()
        window.table.cellWidget(0, 2).setText("2")
        window.table.cellWidget(0, 3).setValue(2)
        window._commit_ranges()
        assert window.items[0].indices == [1]
        assert window.items[0].copies == 2
        assert "4 页" in window.summary.text()
        assert "5 张" in window.summary.text()
    finally:
        window.close()


def test_batch_window_print_updates_each_status(qapp, tmp_path, monkeypatch):
    first = _pdf(tmp_path / "first.pdf", 2)
    second = _pdf(tmp_path / "second.pdf", 1)
    window = BatchPrintWindow()
    window.default_options.printer_name = "Generated test printer"
    window.add_paths([first, second])
    calls = []

    def fake(document, options, **kwargs):
        calls.append((options.page_indices, options.copies, options.printer_name))

    monkeypatch.setattr("batch_window.print_document", fake)
    try:
        window.start_print()
        assert calls == [([0, 1], 1, "Generated test printer"), ([0], 1, "Generated test printer")]
        assert window.printed_files == 2
        assert [item.state for item in window.items] == ["done", "done"]
    finally:
        window.close()


def test_settings_dialog_scope_and_options(qapp, tmp_path):
    first = _pdf(tmp_path / "first.pdf", 3)
    second = _pdf(tmp_path / "second.pdf", 2)
    window = BatchPrintWindow()
    window.add_paths([first, second])
    dialog = SettingsDialog(window, window.items, window.items[0], "all", window.items[0].options)
    try:
        assert dialog.scope == "all"
        dialog.tabs.setCurrentIndex(1)
        dialog.spin_pages.setValue(4)
        assert (dialog.spin_columns.value(), dialog.spin_rows.value()) == (2, 2)
        dialog.check_borders.setChecked(True)
        dialog.check_reverse.setChecked(True)
        options = dialog.options()
        assert options.layout == "normal" and options.columns == 2 and options.rows == 2
        assert options.borders and options.reverse
        assert options.page_indices == [0, 1, 2]
        dialog._set_scope("pdf")
        assert dialog.scope == "pdf"
        assert dialog.preview_item is window.items[0]
    finally:
        dialog.close()
        window.close()


def test_language_switch_translates_ui_and_persists(qapp, tmp_path, monkeypatch):
    import i18n
    settings_path = tmp_path / "settings.ini"
    monkeypatch.setenv("BATCH_PRINT_TOOL_SETTINGS", str(settings_path))
    i18n.initialize()
    i18n.set_language("en")
    i18n.initialize()
    assert i18n.current_language() == "en"
    first = _pdf(tmp_path / "first.pdf", 2)
    window = BatchPrintWindow()
    dialog = None
    try:
        window.add_paths([first])
        assert window.windowTitle() == "Batch Print Tool - By CRR"
        assert window.btn_add.text() == "Add files…"
        assert window.table.horizontalHeaderItem(0).text() == "File name"
        assert window.menuBar().actions()[0].text() == "File"
        assert any(action.text() == "Language" for action in window.menuBar().actions())
        assert window.statusBar().currentMessage() == "Ready"
        dialog = SettingsDialog(window, window.items, window.items[0], "all",
                                window.items[0].options,
                                profile_store=ProfileStore(tmp_path / "profiles.json"))
        assert dialog.windowTitle() == "Print settings"
        assert dialog.tabs.tabText(0) == "Page size"
        assert dialog.btn_save_profile.text() == "Save profile…"
    finally:
        if dialog is not None:
            dialog.close()
        window.close()
        i18n.set_language("zh-CN")
        i18n.initialize()
    assert i18n.current_language() == "zh-CN"


def test_settings_navigation_autosaves_current_file(qapp, tmp_path):
    first = _pdf(tmp_path / "first.pdf", 2)
    second = _pdf(tmp_path / "second.pdf", 2)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.profile_store.save("Wide", PrintOptions(columns=2, rows=1, borders=True))
    window.add_paths([first, second])
    dialog = SettingsDialog(window, window.items, window.items[0], "all",
                            window.items[0].options,
                            profile_store=window.profile_store)
    try:
        dialog.check_borders.setChecked(True)
        dialog.next_file()
        assert window.items[0].options.borders is True
        dialog.previous_file()
        assert dialog.check_borders.isChecked()

        dialog.combo_profile.setCurrentIndex(dialog.combo_profile.findData("Wide"))
        assert window.items[0].profile_name == "Wide"
        assert window.items[0].options.columns == 2
        dialog.next_file()
        dialog.previous_file()
        assert dialog.active_profile == "Wide"
        assert dialog.check_borders.isChecked()
        assert dialog.spin_columns.value() == 2
    finally:
        dialog.close()
        window.close()


def test_batch_window_preview_follows_current_row(qapp, tmp_path):
    first = _pdf(tmp_path / "first.pdf", 3)
    second = _pdf(tmp_path / "second.pdf", 1)
    window = BatchPrintWindow()
    try:
        window.add_paths([first, second])
        assert window._preview_item is window.items[0]
        assert window.preview.sheet_count == 3
        window.table.setCurrentCell(1, 0)
        assert window._preview_item is window.items[1]
        assert window.preview.sheet_count == 1
        assert window.preview_name.text() == "second.pdf"
        window.table.cellWidget(0, 2).setText("2")
        window._commit_ranges()
        window.table.setCurrentCell(0, 0)
        assert window.preview.sheet_count == 1
    finally:
        window.close()


def test_settings_dialog_previous_and_next_file(qapp, tmp_path):
    first = _pdf(tmp_path / "first.pdf", 2)
    second = _pdf(tmp_path / "second.pdf", 1)
    window = BatchPrintWindow()
    window.add_paths([first, second])
    dialog = SettingsDialog(window, window.items, window.items[0], "all",
                            window.items[0].options,
                            profile_store=ProfileStore(tmp_path / "profiles.json"))
    try:
        assert dialog.preview_item is window.items[0]
        assert "文件 1 / 2" in dialog.label_file.text()
        dialog.next_file()
        assert dialog.preview_item is window.items[1]
        assert "文件 2 / 2" in dialog.label_file.text()
        dialog.previous_file()
        assert dialog.preview_item is window.items[0]
    finally:
        dialog.close()
        window.close()


def test_settings_file_navigation_loads_each_files_profile(qapp, tmp_path):
    first = _pdf(tmp_path / "first.pdf", 2)
    second = _pdf(tmp_path / "second.pdf", 2)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.profile_store.save("单页带边框", PrintOptions(columns=1, rows=1, borders=True))
    window.profile_store.save("四页合并", PrintOptions(columns=2, rows=2, borders=False))
    window.add_paths([first, second])
    for item, name in zip(window.items, ("单页带边框", "四页合并")):
        profile = window.profile_store.options(name)
        item.profile_name = name
        item.options = replace(profile, page_indices=list(item.indices), copies=item.copies)
    window._rebuild_table()
    dialog = SettingsDialog(window, window.items, window.items[0], "all",
                            window.items[0].options,
                            profile_store=window.profile_store)
    try:
        assert dialog.active_profile == "单页带边框"
        assert (dialog.spin_columns.value(), dialog.spin_rows.value()) == (1, 1)
        assert dialog.check_borders.isChecked()
        dialog.next_file()
        assert dialog.preview_item is window.items[1]
        assert dialog.active_profile == "四页合并"
        assert (dialog.spin_columns.value(), dialog.spin_rows.value()) == (2, 2)
        assert not dialog.check_borders.isChecked()
        assert dialog.preview.sheet_count == 1
        dialog.previous_file()
        assert dialog.preview_item is window.items[0]
        assert dialog.active_profile == "单页带边框"
    finally:
        dialog.close()
        window.close()


def test_settings_scope_applies_only_to_selected_type(qapp, tmp_path, monkeypatch):
    source = _pdf(tmp_path / "source.pdf", 4)
    with pymupdf.open(source) as document:
        sizes = [(page.rect.width, page.rect.height) for page in document]
    window = BatchPrintWindow()
    items = []
    for kind in ("pdf", "word", "excel"):
        ext = {"pdf": "pdf", "word": "docx", "excel": "xlsx"}[kind]
        items.append(DocumentItem(
            path=str(tmp_path / f"{kind}.{ext}"),
            kind=kind, pdf_path=source, page_count=4, page_sizes=sizes, range_text="1-4",
            options=PrintOptions(page_indices=[0, 1, 2, 3]),
        ))
    window.items = items
    window._rebuild_table()
    chosen = PrintOptions(columns=2, rows=2, borders=True, printer_name="Generated test printer")
    preview = items[1]

    class FakeDialog:
        scope = "word"
        preview_item = preview
        active_profile = ""

        def __init__(self, *args, **kwargs):
            pass

        def exec(self):
            from PyQt6.QtWidgets import QDialog
            return QDialog.DialogCode.Accepted

        def options(self):
            return chosen

        def deleteLater(self):
            pass

    monkeypatch.setattr("batch_window.SettingsDialog", FakeDialog)
    try:
        window.open_settings()
        assert items[0].options.columns == 1
        assert items[1].options.columns == 2 and items[1].options.borders
        assert items[2].options.columns == 1
        assert all(item.options.printer_name == "Generated test printer" for item in items)
    finally:
        window.close()


def test_print_profiles_persist_and_exclude_per_file_values(tmp_path):
    store = ProfileStore(tmp_path / "profiles.json")
    options = PrintOptions(
        printer_name="Generated test printer", paper=QPageSize.PageSizeId.A5,
        orientation="landscape", columns=2, rows=2, page_order="row_rl",
        borders=True, auto_rotate=True, page_indices=[1, 2], copies=7,
    )
    store.save("发票 2×2", options)
    reloaded = ProfileStore(tmp_path / "profiles.json")
    assert reloaded.names() == ["发票 2×2"]
    loaded = reloaded.options("发票 2×2")
    assert loaded is not None
    assert loaded.columns == 2 and loaded.rows == 2
    assert loaded.page_order == "row_rl" and loaded.borders and loaded.auto_rotate
    assert loaded.paper == QPageSize.PageSizeId.A5
    assert loaded.page_indices == [] and loaded.copies == 1
    reloaded.delete("发票 2×2")
    assert not reloaded.names()


def test_file_list_profile_dropdown_applies_to_one_file(qapp, tmp_path):
    source = _pdf(tmp_path / "source.pdf", 3)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.profile_store.save("两页发票", PrintOptions(
        printer_name="Generated test printer", columns=2, rows=2,
        borders=True, page_order="row_rl",
    ))
    window.add_paths([source])
    try:
        item = window.items[0]
        item.copies = 3
        item.options = item.options.__class__(**{**item.options.__dict__, "copies": 3})
        window._rebuild_table()
        combo = window.table.cellWidget(0, 6)
        assert combo is not None
        combo.setCurrentIndex(combo.findData("两页发票"))
        assert item.profile_name == "两页发票"
        assert item.options.columns == 2 and item.options.rows == 2
        assert item.options.borders and item.options.page_order == "row_rl"
        assert item.options.page_indices == [0, 1, 2]
        assert item.options.copies == 3
    finally:
        window.close()


def test_settings_dialog_saves_named_profile(qapp, tmp_path, monkeypatch):
    source = _pdf(tmp_path / "source.pdf", 2)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.add_paths([source])
    dialog = SettingsDialog(window, window.items, window.items[0], "all",
                            window.items[0].options, profile_store=window.profile_store)
    try:
        dialog.tabs.setCurrentIndex(1)
        dialog.spin_pages.setValue(4)
        dialog.check_borders.setChecked(True)
        monkeypatch.setattr("settings_dialog.QInputDialog.getText",
                            lambda *args, **kwargs: ("四页合并", True))
        dialog._save_profile()
        assert "四页合并" in window.profile_store.names()
        assert dialog.active_profile == "四页合并"
        options = window.profile_store.options("四页合并")
        assert options.columns == 2 and options.rows == 2 and options.borders
        assert options.page_indices == []
    finally:
        dialog.close()
        window.close()


def test_ctrl_multi_select_syncs_profile_dropdown(qapp, tmp_path):
    source = _pdf(tmp_path / "source.pdf", 3)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.profile_store.save("两页发票", PrintOptions(
        printer_name="Generated test printer", columns=2, rows=2, borders=True,
    ))
    window.add_paths([source])
    try:
        # Three queue entries pointing at the same PDF.
        window.items.append(DocumentItem(
            path=str(tmp_path / "second.pdf"), kind="pdf", pdf_path=source,
            page_count=3, page_sizes=window.items[0].page_sizes, range_text="1-3",
        ))
        window.items.append(DocumentItem(
            path=str(tmp_path / "third.pdf"), kind="pdf", pdf_path=source,
            page_count=3, page_sizes=window.items[0].page_sizes, range_text="1-3",
        ))
        window._rebuild_table()

        # Ctrl+click rows 0 and 2 (skip the middle one).
        window.table.clearSelection()
        window._select_row_additive(0)
        window._select_row_additive(2)
        assert window._selected_rows() == [0, 2]

        combo = window.table.cellWidget(0, 6)
        combo.setCurrentIndex(combo.findData("两页发票"))

        # Both highlighted rows follow the change; the middle row is untouched.
        assert window.items[0].profile_name == "两页发票"
        assert window.items[2].profile_name == "两页发票"
        assert window.items[1].profile_name == ""
        for index in (0, 2):
            assert window.items[index].options.columns == 2
            assert window.items[index].options.rows == 2
            assert window.items[index].options.borders
            assert window.items[index].options.page_indices == [0, 1, 2]
        assert window.items[1].options.columns == 1
        # The dropdowns on the other highlighted rows are re-synced too.
        assert window.table.cellWidget(2, 6).currentData() == "两页发票"
        assert window.table.cellWidget(1, 6).currentData() == ""
    finally:
        window.close()


def test_single_row_selection_only_changes_that_file(qapp, tmp_path):
    source = _pdf(tmp_path / "source.pdf", 2)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.profile_store.save("单页", PrintOptions(columns=1, rows=1, borders=True))
    window.add_paths([source])
    try:
        window.items.append(DocumentItem(
            path=str(tmp_path / "second.pdf"), kind="pdf", pdf_path=source,
            page_count=2, page_sizes=window.items[0].page_sizes, range_text="1-2",
        ))
        window._rebuild_table()
        window.table.clearSelection()
        window.table.selectRow(1)
        combo = window.table.cellWidget(1, 6)
        combo.setCurrentIndex(combo.findData("单页"))
        assert window.items[1].profile_name == "单页"
        assert window.items[0].profile_name == ""
        assert not window.items[0].options.borders
    finally:
        window.close()


def test_settings_dialog_selected_scope_covers_highlighted_rows(qapp, tmp_path):
    source = _pdf(tmp_path / "source.pdf", 2)
    window = BatchPrintWindow()
    window.add_paths([source])
    try:
        for name in ("second.pdf", "third.pdf"):
            window.items.append(DocumentItem(
                path=str(tmp_path / name), kind="pdf", pdf_path=source,
                page_count=2, page_sizes=window.items[0].page_sizes, range_text="1-2",
            ))
        window._rebuild_table()
        group = [window.items[0], window.items[2]]
        dialog = SettingsDialog(window, window.items, group[0], "selected",
                                group[0].options, profile_store=ProfileStore(tmp_path / "p.json"),
                                selected_items=group)
        try:
            assert dialog.scope == "selected"
            assert dialog._scope_items("selected") == group
            # The "selected" entry appears in both the scope list and the footer combo.
            scopes = [dialog.category_list.item(row).data(Qt.ItemDataRole.UserRole)
                      for row in range(dialog.category_list.count())]
            assert "selected" in scopes
            assert dialog.combo_scope.findData("selected") >= 0
            # File navigation stays inside the highlighted group.
            assert dialog._preview_navigation_items() == group
        finally:
            dialog.close()
    finally:
        window.close()


def test_batch_edit_selected_applies_to_highlighted_rows(qapp, tmp_path, monkeypatch):
    source = _pdf(tmp_path / "source.pdf", 2)
    window = BatchPrintWindow()
    window.add_paths([source])
    try:
        for name in ("second.pdf", "third.pdf"):
            window.items.append(DocumentItem(
                path=str(tmp_path / name), kind="pdf", pdf_path=source,
                page_count=2, page_sizes=window.items[0].page_sizes, range_text="1-2",
            ))
        window._rebuild_table()
        window.table.clearSelection()
        window._select_row_additive(0)
        window._select_row_additive(2)
        chosen = PrintOptions(columns=2, rows=2, borders=True,
                              printer_name="Generated test printer")
        captured = {}

        class FakeDialog:
            def __init__(self, parent, items, preview_item, scope, options,
                         profile_store=None, selected_items=None):
                captured["scope"] = scope
                captured["selected"] = list(selected_items or [])
                self.scope = scope
                self.preview_item = preview_item
                self.active_profile = ""

            def exec(self):
                from PyQt6.QtWidgets import QDialog
                return QDialog.DialogCode.Accepted

            def options(self):
                return chosen

            def deleteLater(self):
                pass

        monkeypatch.setattr("batch_window.SettingsDialog", FakeDialog)
        window.batch_edit_selected()

        assert captured["scope"] == "selected"
        assert len(captured["selected"]) == 2
        assert window.items[0].options.columns == 2
        assert window.items[2].options.columns == 2
        assert window.items[0].options.borders and window.items[2].options.borders
        # Row 1 was not highlighted, so it keeps its own layout.
        assert window.items[1].options.columns == 1
        assert not window.items[1].options.borders
        # Per-file page ranges and copies survive the batch edit.
        assert window.items[2].options.page_indices == [0, 1]
        assert window.items[2].options.copies == 1
    finally:
        window.close()


def test_ctrl_multi_select_survives_real_widget_click(qapp, tmp_path):
    """Regression: clicking a row widget collapses the Qt selection to one row.

    The sync group must therefore be tracked when rows are Ctrl+clicked, not
    read back from the table at edit time.
    """
    source = _pdf(tmp_path / "source.pdf", 3)
    window = BatchPrintWindow()
    window.profile_store = ProfileStore(tmp_path / "profiles.json")
    window.profile_store.save("两页发票", PrintOptions(
        printer_name="Generated test printer", columns=2, rows=2, borders=True,
    ))
    window.add_paths([source])
    try:
        for name in ("second.pdf", "third.pdf"):
            window.items.append(DocumentItem(
                path=str(tmp_path / name), kind="pdf", pdf_path=source,
                page_count=3, page_sizes=window.items[0].page_sizes, range_text="1-3",
            ))
        window._rebuild_table()
        window.show()
        qapp.processEvents()

        # Real Ctrl+clicks on rows 0 and 2.
        window.table.clearSelection()
        for row in (0, 2):
            y = window.table.visualRect(window.table.model().index(row, 0)).center().y()
            pos = QPoint(window.table.columnViewportPosition(0) + 30, y)
            QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.ControlModifier, pos)
        assert window._selected_rows() == [0, 2]

        # A real press on the row widget collapses the table selection to one row.
        combo = window.table.cellWidget(0, 6)
        QTest.mouseClick(combo, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, combo.rect().center())
        qapp.processEvents()
        assert window._selected_rows() == [0]  # Qt collapsed it

        # The change must still reach both Ctrl+clicked rows.
        combo.setCurrentIndex(combo.findData("两页发票"))
        assert window.items[0].profile_name == "两页发票"
        assert window.items[2].profile_name == "两页发票"
        assert window.items[1].profile_name == ""
        assert window.items[2].options.columns == 2 and window.items[2].options.borders
        assert window.items[1].options.columns == 1
        assert window.table.cellWidget(2, 6).currentData() == "两页发票"
    finally:
        window.close()


def test_gear_click_uses_ctrl_group(qapp, tmp_path, monkeypatch):
    source = _pdf(tmp_path / "source.pdf", 2)
    window = BatchPrintWindow()
    window.add_paths([source])
    captured = {}

    def fake_open_settings(item=None, selected=None):
        captured["group"] = [record.name for record in window._sync_group(item)]

    monkeypatch.setattr(window, "open_settings", fake_open_settings)
    try:
        for name in ("second.pdf", "third.pdf"):
            window.items.append(DocumentItem(
                path=str(tmp_path / name), kind="pdf", pdf_path=source,
                page_count=2, page_sizes=window.items[0].page_sizes, range_text="1-2",
            ))
        window._rebuild_table()
        window.show()
        qapp.processEvents()
        window.table.clearSelection()
        for row in (0, 1):
            y = window.table.visualRect(window.table.model().index(row, 0)).center().y()
            pos = QPoint(window.table.columnViewportPosition(0) + 30, y)
            QTest.mouseClick(window.table.viewport(), Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.ControlModifier, pos)
        gear = window.table.cellWidget(0, 5).findChild(QToolButton)
        QTest.mouseClick(gear, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, gear.rect().center())
        qapp.processEvents()
        # The gear was pressed with rows 0 and 1 Ctrl+selected, so both must follow.
        assert captured["group"] == [window.items[0].name, window.items[1].name]
    finally:
        window.close()


def test_context_menu_registration_with_fake_registry(qapp, monkeypatch):
    import context_menu

    class FakeKey:
        def __init__(self, path, values):
            self.path = path
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    store = {}

    class FakeWinreg:
        HKEY_CURRENT_USER = "HKCU"
        KEY_READ = 0
        KEY_WRITE = 1
        REG_SZ = 2

        @staticmethod
        def OpenKey(root, path, reserved=0, access=0):
            if path not in store:
                raise FileNotFoundError(path)
            return FakeKey(path, store[path])

        @staticmethod
        def CreateKey(root, path):
            store.setdefault(path, {})
            return FakeKey(path, store[path])

        @staticmethod
        def QueryValueEx(key, name):
            return key.values[name], FakeWinreg.REG_SZ

        @staticmethod
        def SetValueEx(key, name, reserved, value_type, value):
            key.values[name] = value

        @staticmethod
        def DeleteKey(root, path):
            if path not in store:
                raise FileNotFoundError(path)
            if any(child.startswith(path + "\\") for child in store):
                raise OSError("key not empty")
            store.pop(path)

    monkeypatch.setattr(context_menu, "winreg", FakeWinreg)
    monkeypatch.setattr(context_menu, "is_windows", lambda: True)
    monkeypatch.setattr(context_menu, "_notify_shell", lambda: None)

    assert not context_menu.is_registered()
    context_menu.register()
    assert context_menu.is_registered()
    assert store[context_menu.VERB_KEY]["MultiSelectModel"] == "Single"
    assert context_menu.MENU_TITLE in store[context_menu.VERB_KEY].values()
    assert "%1" in store[context_menu.COMMAND_KEY][""]
    context_menu.unregister()
    assert not context_menu.is_registered()


def test_donation_page_requires_dwell_and_confirmation(qapp, tmp_path, monkeypatch):
    import i18n
    from donation_dialog import DonationDialog

    settings_path = tmp_path / "settings.ini"
    monkeypatch.setenv("BATCH_PRINT_TOOL_SETTINGS", str(settings_path))
    i18n.initialize()
    try:
        assert DonationDialog.should_show()

        # No countdown / dwell hint is shown on the QR page.
        dialog = DonationDialog(dwell_ms=0)
        dialog.btn_donate.click()
        assert dialog.pages.currentIndex() == 1
        assert dialog.btn_paid.isEnabled()
        assert not hasattr(dialog, "wait_label")
        dialog.btn_cancel.click()
        assert DonationDialog.should_show()

        # The paid button is clickable from the start, but an early click is a
        # fake donation: ignored, nothing persisted, the page stays open.
        dialog = DonationDialog(dwell_ms=60000)
        dialog.btn_donate.click()
        assert dialog.btn_paid.isEnabled()
        dialog.btn_paid.click()
        assert dialog._fake_click_rejected == 1
        assert not dialog._confirmed
        assert DonationDialog.should_show()
        assert dialog.pages.currentIndex() == 1
        dialog.reject()

        # After the dwell time, a click is a real donation: fade-out thank-you.
        dialog = DonationDialog(dwell_ms=0)
        dialog.btn_donate.click()
        dialog.btn_paid.click()
        assert not DonationDialog.should_show()
        assert dialog._confirmed
        assert dialog.thanks.text() == "感谢老板支持"
        assert not dialog.btn_cancel.isEnabled() and not dialog.btn_paid.isEnabled()
        assert dialog._fade.duration() > 0
        dialog._close_timer.stop()
    finally:
        monkeypatch.delenv("BATCH_PRINT_TOOL_SETTINGS", raising=False)
        i18n.initialize()


def test_donation_dialog_parent_arg_does_not_crash_on_click(qapp, tmp_path, monkeypatch):
    """Regression: main.py calls DonationDialog(parent=window).

    The first parameter used to be dwell_ms, so passing the main window made
    dwell_ms a QWidget and clicking "打赏0.1元" crashed with a TypeError.
    """
    import i18n
    from donation_dialog import DonationDialog

    monkeypatch.setenv("BATCH_PRINT_TOOL_SETTINGS", str(tmp_path / "s.ini"))
    i18n.initialize()
    try:
        parent = BatchPrintWindow()
        dialog = DonationDialog(parent=parent)
        assert isinstance(dialog.dwell_ms, (int, float))
        dialog.show()
        dialog.btn_donate.click()  # must not raise
        qapp.processEvents()
        assert dialog.pages.currentIndex() == 1
        dialog.reject()
        parent.close()
    finally:
        monkeypatch.delenv("BATCH_PRINT_TOOL_SETTINGS", raising=False)
        i18n.initialize()


def test_donation_initial_copy(qapp, tmp_path, monkeypatch):
    import i18n
    from donation_dialog import DonationDialog

    monkeypatch.setenv("BATCH_PRINT_TOOL_SETTINGS", str(tmp_path / "s.ini"))
    i18n.initialize()
    try:
        dialog = DonationDialog()
        labels = [label.text() for label in dialog.findChildren(QLabel)]
        tooltips = [label.toolTip() for label in dialog.findChildren(QLabel)]
        assert "小小支持，大大动力" in labels
        assert any("这个 APP 免费给大家使用。" in text for text in labels + tooltips)
        assert dialog.btn_donate.text() == "打赏0.1元"
        assert dialog.btn_skip.text() == "先不用啦"
        assert dialog.btn_cancel.text() == "取消打赏"
        assert dialog.btn_paid.text() == "已打赏"
        assert not dialog.isModal()  # main window stays open alongside it
    finally:
        monkeypatch.delenv("BATCH_PRINT_TOOL_SETTINGS", raising=False)
        i18n.initialize()


def test_office_kind_and_pdf_conversion_rejection(tmp_path):
    assert document_kind("a.PDF") == "pdf"
    assert document_kind("a.docx") == "word"
    assert document_kind("a.xlsx") == "excel"
    with pytest.raises(ConversionError):
        convert_to_pdf(_pdf(tmp_path / "plain.pdf", 1), tmp_path)
