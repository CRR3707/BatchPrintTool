"""Minimal Chinese/English localization for the portable batch print tool."""
from __future__ import annotations

import os
from pathlib import Path
import sys

from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QGroupBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QTabWidget,
    QTableWidget,
    QWidget,
)


LANGUAGES = {"zh-CN": "简体中文", "en": "English"}
LANGUAGE_KEY = "interface/language"
_OVERRIDE_ENV = "BATCH_PRINT_TOOL_SETTINGS"
_language = "zh-CN"
_settings: QSettings | None = None


def _config_path() -> Path:
    override = os.environ.get(_OVERRIDE_ENV)
    if override:
        return Path(override)
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "BatchPrintTool.ini")
    candidates.append(Path(__file__).resolve().parent / "BatchPrintTool.ini")
    for candidate in candidates:
        try:
            candidate.parent.mkdir(parents=True, exist_ok=True)
            if candidate.is_file() or os.access(candidate.parent, os.W_OK):
                return candidate
        except OSError:
            continue
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / "BatchPrintTool" / "settings.ini"


def initialize() -> str:
    global _language, _settings
    _settings = QSettings(str(_config_path()), QSettings.Format.IniFormat)
    saved = str(_settings.value(LANGUAGE_KEY, "zh-CN"))
    _language = saved if saved in LANGUAGES else "zh-CN"
    return _language


def current_language() -> str:
    return _language


def settings() -> QSettings:
    global _settings
    if _settings is None:
        initialize()
    return _settings


def set_language(code: str) -> None:
    global _language
    if code not in LANGUAGES:
        return
    _language = code
    if _settings is not None:
        _settings.setValue(LANGUAGE_KEY, code)
        _settings.sync()


def tr(source: str, **values) -> str:
    text = EN.get(source, source) if _language == "en" else source
    if values:
        try:
            return text.format(**values)
        except (KeyError, IndexError, ValueError):
            return source.format(**values)
    return text


def _tr_text(text: str) -> str:
    return tr(text) if text else text


def translate_ui(root: QWidget) -> None:
    """Translate static widget labels after a window/dialog is built."""
    if _language == "zh-CN":
        return
    widgets = [root, *root.findChildren(QWidget)]
    for widget in widgets:
        tooltip = widget.toolTip()
        if tooltip:
            widget.setToolTip(_tr_text(tooltip))
        if isinstance(widget, QLabel):
            widget.setText(_tr_text(widget.text()))
        elif isinstance(widget, QGroupBox):
            widget.setTitle(_tr_text(widget.title()))
        elif isinstance(widget, QAbstractButton):
            widget.setText(_tr_text(widget.text()))
        elif isinstance(widget, QTabWidget):
            for index in range(widget.count()):
                widget.setTabText(index, _tr_text(widget.tabText(index)))
        elif isinstance(widget, QComboBox):
            for index in range(widget.count()):
                widget.setItemText(index, _tr_text(widget.itemText(index)))
        elif isinstance(widget, QLineEdit):
            widget.setPlaceholderText(_tr_text(widget.placeholderText()))
        elif isinstance(widget, QTableWidget):
            for column in range(widget.columnCount()):
                item = widget.horizontalHeaderItem(column)
                if item is not None:
                    item.setText(_tr_text(item.text()))
        elif isinstance(widget, QListWidget):
            for index in range(widget.count()):
                item = widget.item(index)
                if item is not None:
                    item.setText(_tr_text(item.text()))
    for menu in root.findChildren(QMenu):
        menu.setTitle(_tr_text(menu.title()))
    for action in root.findChildren(QAction):
        if action.text():
            action.setText(_tr_text(action.text()))
    if root.windowTitle():
        root.setWindowTitle(_tr_text(root.windowTitle()))


EN = {
    # Window / main page
    "批量打印": "Batch print",
    "批量打印 · 免安装版": "Batch print · Portable",
    "一次添加多个 PDF、Word、Excel，逐份设置页码范围与份数。":
        "Add multiple PDF, Word, and Excel files and set the page range and copies for each.",
    "Word / Excel 会先转换为 PDF 再预览和打印，最终效果以转换后的版式为准。":
        "Word/Excel files are converted to PDF before preview and printing; the converted layout is final.",
    "添加文件…": "Add files…",
    "添加文件夹…": "Add folder…",
    "添加文件": "Add files",
    "添加文件夹": "Add folder",
    "添加打印文件": "Add print files",
    "全选": "Select all",
    "移除选中": "Remove selected",
    "移除选中（{p0}/{p1}）": "Remove selected ({p0}/{p1})",
    "批量修改选中…": "Batch edit selected…",
    "批量修改选中（{p0}）…": "Batch edit selected ({p0})…",
    "按住 Ctrl 点击多选文件后，一次性修改这些文件的打印配置":
        "Ctrl+click to select several files, then edit their print settings at once",
    "批量修改打印配置": "Batch edit print profile",
    "请先在列表中点选文件；按住 Ctrl 可多选。":
        "Select files in the list first; hold Ctrl to select several.",
    "已为选中的 {p0} 个文件同步应用打印配置：{p1}":
        "Applied print profile to {p0} selected files: {p1}",
    "已同步清除 {p0} 个选中文件的打印配置。":
        "Cleared the print profile of {p0} selected files.",
    "已同步修改 {p0} 个选中文件的打印配置。":
        "Updated the print settings of {p0} selected files.",
    "设置此文件；按住 Ctrl 多选时同步到所有选中文件":
        "Configure this file; when several rows are Ctrl-selected, all of them are updated",
    "选择已保存的打印配置；按住 Ctrl 多选时同步应用到所有选中文件":
        "Choose a saved print profile; when several rows are Ctrl-selected, it applies to all of them",
    "清空": "Clear",
    "文件名": "File name",
    "文档页数": "Pages",
    "打印页面范围": "Page range",
    "份数": "Copies",
    "状态": "Status",
    "操作": "Actions",
    "打印配置": "Print profile",
    "手动设置": "Manual settings",
    "例如 1-3, 5": "e.g. 1-3, 5",
    "待打印": "Ready",
    "等待打印": "Waiting",
    "正在打印": "Printing",
    "已发送": "Sent",
    "失败": "Failed",
    "已取消": "Cancelled",
    "打印受限": "Printing restricted",
    "页码无效": "Invalid page range",
    "总计 {p0} 个文件 · 已选 {p1} 个 · 共 {p2} 页 · 耗纸 {p3} 张":
        "{p0} files · {p1} selected · {p2} pages · {p3} sheets",
    "点击“添加文件”或直接拖入 PDF、Word、Excel。":
        "Choose “Add files” or drag PDF, Word, or Excel files here.",
    "请勾选要打印的文件。": "Check the files to print.",
    "有文件的页码范围无效，请检查红色输入框。":
        "Some files have invalid page ranges. Check the fields marked in red.",
    "有文件没有设置打印机，请打开“批量打印设置”或选择带打印机的配置。":
        "Some files have no printer. Open “Batch print settings” or choose a profile with a printer.",
    "按列表顺序逐个发送到打印机；多份打印默认逐份装订。":
        "Files are sent one by one in list order; copies are collated by default.",
    "打印预览": "Print preview",
    "未选择文件": "No file selected",
    "选择左侧文件查看打印预览": "Select a file on the left to preview it.",
    "第 {p0} / {p1} 张纸": "Sheet {p0} / {p1}",
    "第 0 / 0 张纸": "Sheet 0 / 0",
    "没有可打印的纸张": "No printable sheets",
    "上一张纸": "Previous sheet",
    "下一张纸": "Next sheet",
    "打印设置": "Print settings",
    "批量打印设置…": "Batch print settings…",
    "开始打印": "Start printing",
    "关闭": "Close",
    "文件": "File",
    "帮助": "Help",
    "退出": "Exit",
    "关于": "About",
    "关于批量打印": "About Batch print",
    "语言": "Language",
    "简体中文": "简体中文",
    "English": "English",
    "需要重启": "Restart required",
    "语言已更改，重启后生效。当前文件列表不会保留。":
        "Language changed. Restart to apply. The current file list will not be kept.",
    "立即重启": "Restart now",
    "稍后": "Later",
    "语言已更改，重启后生效。": "Language changed. Restart to apply.",
    "就绪": "Ready",
    "正在准备打印…": "Preparing to print…",
    "正在打印 {p0}（{p1}/{p2}） · {p3}": "Printing {p0} ({p1}/{p2}) · {p3}",
    "没有可打印的文件": "No files to print",
    "请勾选至少一个要打印的文件。": "Check at least one file to print.",
    "页码范围无效": "Invalid page range",
    "请先修正标记为红色的页码范围。": "Fix the page ranges marked in red first.",
    "没有可用的打印机": "No printer available",
    "有 {p0} 个文件没有设置打印机，请先在“批量打印设置”或配置中选择打印机。":
        "{p0} files have no printer. Choose one in “Batch print settings” or in a profile first.",
    "已取消打印": "Printing cancelled",
    "已请求停止发送。已经交给打印机的页面可能仍会打印，可在系统打印队列中取消。":
        "Stop requested. Pages already sent may still print; cancel them in the Windows print queue.",
    "部分文件未打印": "Some files were not printed",
    "已发送 {p0} 个文件，{p1} 个未完成。\n\n{p2}":
        "Sent {p0} files, {p1} not completed.\n\n{p2}",
    "已发送 {p0} 个文件的打印任务": "Sent print jobs for {p0} files",
    "另有 {p0} 个文件未完成。": "{p0} more files were not completed.",
    "另有 {p0} 个文件未能添加。": "{p0} more files could not be added.",
    "部分文件未添加": "Some files were not added",
    "没有找到可打印的 PDF、Word 或 Excel 文件。":
        "No printable PDF, Word, or Excel files were found.",
    "无法打开": "Cannot open",
    "无法打开 PDF：{p0}": "Cannot open PDF: {p0}",
    "密码不正确，请重试。": "Incorrect password. Try again.",
    "加密 PDF": "Encrypted PDF",
    "{p0} 需要密码": "{p0} requires a password",
    "文档没有页面。": "The document has no pages.",
    "当前密码不允许打印。": "Printing is not allowed with the current password.",
    "正在将 {p0} 转换为 PDF…": "Converting {p0} to PDF…",
    "转换文件": "Convert file",
    "转换失败。": "Conversion failed.",
    "单独设置这个文件": "Configure this file separately",
    "移除此文件": "Remove this file",
    "选择已保存的打印配置，应用到这个文件": "Choose a saved print profile for this file",
    "已为 {p0} 应用打印配置：{p1}": "Applied print profile to {p0}: {p1}",
    "找不到配置“{p0}”。": "Print profile “{p0}” was not found.",
    "要移除全部 {p0} 个文件吗？": "Remove all {p0} files?",
    "请先勾选要移除的文件。": "Check the files to remove first.",
    "请先添加要打印的文件。": "Add files to print first.",
    "无法预览：{p0}": "Cannot preview: {p0}",
    "{p0} 页 · {p1}{p2}": "{p0} pages · {p1}{p2}",
    " · 配置：{p0}": " · Profile: {p0}",
    "{p0} 列 × {p1} 行": "{p0} columns × {p1} rows",
    "页码范围无效：{p0}": "Invalid page range: {p0}",
    "清空批量打印": "Clear batch print",
    "关于批量打印\n\n支持 PDF、Word、Excel 的批量打印与预览。\n所有文件均在本机处理，不上传网络。":
        "Batch print\n\nBatch printing and preview for PDF, Word, and Excel.\nAll files are processed locally and are never uploaded.",

    # Settings dialog
    "打印配置": "Print profile",
    "保存配置…": "Save profile…",
    "删除": "Delete",
    "保存打印配置": "Save print profile",
    "删除打印配置": "Delete print profile",
    "配置名称：": "Profile name:",
    "我的打印配置": "My print profile",
    "覆盖打印配置": "Overwrite print profile",
    "配置“{p0}”已经存在，要覆盖吗？": "Profile “{p0}” already exists. Overwrite it?",
    "已保存配置：{p0}": "Saved profile: {p0}",
    "已删除配置：{p0}": "Deleted profile: {p0}",
    "要删除配置“{p0}”吗？": "Delete profile “{p0}”?",
    "当前使用配置：{p0}": "Active profile: {p0}",
    "选择配置可复用版式；保存后可在文件列表最右侧逐份选择。":
        "Choose a profile to reuse a layout; saved profiles can be selected per file on the right.",
    "还没有保存的打印配置。调整好设置后点“保存配置…”。":
        "No saved print profiles yet. Adjust the settings and click “Save profile…”.",
    "设置已修改；保存为新配置可复用。":
        "Settings changed; save them as a new profile to reuse.",
    "文档范围": "Document scope",
    "全部文件 ({p0})": "All files ({p0})",
    "选中的文件 ({p0})": "Selected files ({p0})",
    "选中的文件": "Selected files",
    "PDF 文档 ({p0})": "PDF documents ({p0})",
    "Word 文档 ({p0})": "Word documents ({p0})",
    "Excel 表格 ({p0})": "Excel workbooks ({p0})",
    "当前文档": "Current document",
    "左侧选择设置范围，右侧调整参数并核对预览。":
        "Choose a scope on the left, adjust settings in the middle, and check the preview on the right.",
    "打印机": "Printer",
    "属性": "Properties",
    "页面大小": "Page size",
    "一张多页": "Multiple pages",
    "小册子": "Booklet",
    "每张纸打印 1 页。纸张大小、方向和边距在下方设置。":
        "One page per sheet. Set paper size, orientation, and margins below.",
    "每张页数": "Pages per sheet",
    "列": "Columns",
    "行": "Rows",
    "页面顺序": "Page order",
    "打印页面边框": "Print page borders",
    "页面设置": "Page setup",
    "纸张大小": "Paper size",
    "页面缩放": "Scale",
    "缩小过大页面": "Shrink oversized pages",
    "适合纸张": "Fit to paper",
    "实际大小（100%）": "Actual size (100%)",
    "页边距": "Margins",
    " 毫米": " mm",
    "纸张方向": "Orientation",
    "纵向": "Portrait",
    "横向": "Landscape",
    "灰度打印": "Grayscale",
    "双面与份数": "Duplex and copies",
    "使用双面打印": "Double-sided printing",
    "双面装订": "Duplex binding",
    "沿长边装订": "Long edge",
    "沿短边装订": "Short edge",
    "逐份打印（多份时按份装订）": "Collate copies",
    "内容": "Content",
    "打印内容": "Print content",
    "文档和标注": "Document and annotations",
    "仅文档": "Document only",
    "自动居中": "Center automatically",
    "自动旋转": "Auto-rotate",
    "页面方向与纸张方向不一致时，旋转 90° 以填满可打印区域。":
        "Rotate 90° to fill the printable area when page and paper orientations differ.",
    "按相反页序打印": "Reverse page order",
    "装订方向": "Binding",
    "左侧装订": "Left binding",
    "右侧装订": "Right binding",
    "本次打印": "This run",
    "双面（自动双面打印机）": "Both sides (automatic duplex)",
    "仅正面（手动双面第 1 步）": "Front only (manual duplex step 1)",
    "仅反面（手动双面第 2 步）": "Back only (manual duplex step 2)",
    "每面 2 页，自动编排对折后的页序；纸张横向输出。":
        "Two pages per side; folds are imposed automatically; paper is landscape.",
    "‹ 上一文件": "‹ Previous file",
    "下一文件 ›": "Next file ›",
    "切换到队列中的上一个文件预览": "Preview the previous file in the queue",
    "切换到队列中的下一个文件预览": "Preview the next file in the queue",
    "文件 {p0} / {p1} · {p2}": "File {p0} / {p1} · {p2}",
    "文件 0 / 0": "File 0 / 0",
    "{p0} 页内容 → 需要 {p1} 张纸 · {p2} {p3} · 实际页边距 {p4} 毫米":
        "{p0} pages → {p1} sheets · {p2} {p3} · margins {p4} mm",
    "当前没有可打印的文档。": "No printable document.",
    "页码范围无效：{p0}": "Invalid page range: {p0}",
    "应用于": "Apply to",
    "全部文件": "All files",
    "全部 PDF": "All PDF",
    "全部 Word": "All Word",
    "全部 Excel": "All Excel",
    "确定": "OK",
    "取消": "Cancel",
    "未找到可用打印机": "No printer found",
    "打印机：{p0}": "Printer: {p0}",
    "未选择打印机": "No printer selected",
    "当前没有可打印的页面": "No printable pages",
    "空白": "Blank",
    "第 {p0} 页": "Page {p0}",
    "正面": "Front",
    "背面": "Back",
    "PDF 需要密码，无法预览。": "This PDF requires a password and cannot be previewed.",
    "当前没有可打印的页面": "No printable pages",
    "上一步": "Previous",
    "下一步": "Next",

    # Print options / models
    "不支持的双面方式。": "Unsupported duplex mode.",
    "不支持的小册子设置。": "Unsupported booklet setting.",
    "不支持的打印缩放方式。": "Unsupported print scale mode.",
    "不支持的排版方式。": "Unsupported layout.",
    "不支持的缩放方式。": "Unsupported scale mode.",
    "不支持的页面顺序。": "Unsupported page order.",
    "不支持的颜色模式。": "Unsupported color mode.",
    "从上到下，再换列": "Top to bottom, then next column",
    "从下到上，再换列": "Bottom to top, then next column",
    "从右到左，再换行": "Right to left, then next row",
    "从左到右，再换行": "Left to right, then next row",
    "每面最多 36 页。": "At most 36 pages per side.",
    "蛇形：首行从右到左": "Snake: first row right to left",
    "蛇形：首行从左到右": "Snake: first row left to right",
    "行列数必须在 1～8 之间。": "Columns and rows must be between 1 and 8.",
    "请输入页码范围，例如 1-3,5": "Enter a page range, e.g. 1-3,5",
    "文档没有页面": "The document has no pages.",
    "无法识别页码「{p0}」": "Cannot parse page “{p0}”.",
    "页码 {p0}-{p1} 超出当前 1～{p2} 页": "Pages {p0}-{p1} are outside 1-{p2}.",
    "页码范围 {p0}-{p1} 无效": "Invalid page range {p0}-{p1}.",

    # Office/profile errors
    "未找到 Microsoft Office 或 LibreOffice。\nWord/Excel 文件需要先安装 Office 或 LibreOffice 才能预览和打印；也可以先另存为 PDF 再添加。":
        "Microsoft Office or LibreOffice was not found.\nInstall Office/LibreOffice to preview and print Word/Excel files, or save them as PDF first.",
    "转换 Word/Excel 失败。": "Failed to convert the Word/Excel file.",
    "文件不存在。": "The file does not exist.",
    "只有 Word 和 Excel 文件需要转换。": "Only Word and Excel files need conversion.",
    "无法启动 Excel": "Could not start Excel",
    "无法启动 Word": "Could not start Word",
    "未找到 LibreOffice": "LibreOffice was not found",
    "LibreOffice 没有生成 PDF 文件。": "LibreOffice did not produce a PDF file.",
    "LibreOffice 转换失败（退出码 {p0}）。": "LibreOffice conversion failed (exit code {p0}).",
    "LibreOffice 转换失败：{p0}": "LibreOffice conversion failed: {p0}",
    "LibreOffice 转换超过 180 秒，已停止。": "LibreOffice conversion exceeded 180 seconds and was stopped.",
    "Office 转换失败：{p0}": "Office conversion failed: {p0}",
    "Word/Excel 文件需要先安装 Office 或 LibreOffice 才能预览和打印；":
        "Install Office or LibreOffice to preview and print Word/Excel files;",
    "也可以先另存为 PDF 再添加。": "or save them as PDF first.",
    "已取消转换。": "Conversion cancelled.",
    "转换超过 240 秒，已停止。": "Conversion exceeded 240 seconds and was stopped.",
    "转换进程异常退出。": "The conversion process exited unexpectedly.",
    "转换进程没有生成 PDF 文件。": "The conversion process did not produce a PDF file.",
    "无法保存打印配置：{p0}": "Could not save print profile: {p0}",
    "配置名称不能为空。": "Profile name cannot be empty.",
    "配置名称不能超过 60 个字符。": "Profile name cannot exceed 60 characters.",
}


EN.update({
    "没有可用的打印机。": "No printer is available.",
    "无法自动重启：{p0}": "Could not restart automatically: {p0}",
    "批量打印 · 免安装版\n\n支持 PDF、Word、Excel 的批量打印与预览。\nWord/Excel 需要本机安装 Microsoft Office 或 LibreOffice。\n所有文件均在本机处理，不上传网络。":
        "Batch print · Portable\n\nBatch printing and preview for PDF, Word, and Excel.\n"
        "Microsoft Office or LibreOffice is required for Word/Excel files.\n"
        "All files are processed locally and are never uploaded.",
    "Word/Excel 需要本机安装 Microsoft Office 或 LibreOffice。":
        "Microsoft Office or LibreOffice must be installed for Word/Excel files.",
    "支持 PDF、Word、Excel 的批量打印与预览。":
        "Batch printing and preview for PDF, Word, and Excel.",
    "所有文件均在本机处理，不上传网络。":
        "All files are processed locally and are never uploaded.",
    "没有可用的打印机，请先在打印设置中选择打印机。":
        "No printer is available. Choose a printer in print settings first.",
    "打印机不可用，请检查连接或重新选择打印机。":
        "The printer is unavailable. Check the connection or choose another printer.",
    "PDF 需要密码，无法打印。": "This PDF requires a password and cannot be printed.",
    "没有可打印的页面。": "There are no printable pages.",
    "无法启动打印任务，请检查打印机连接和驱动。":
        "Could not start the print job. Check the printer connection and driver.",
    "正在发送第 {p0} / {p1} 面": "Sending side {p0} / {p1}",
    "发送第 {p0} 面失败，请检查打印机状态。":
        "Failed to send side {p0}. Check the printer status.",
    "打印机没有提供有效的可打印区域。":
        "The printer did not provide a valid printable area.",
    "正在提交打印队列": "Submitting the print queue",
    "结束打印任务失败，请检查打印机队列。":
        "Failed to finish the print job. Check the printer queue.",
    "PDF 需要密码，无法预览。":
        "This PDF requires a password and cannot be previewed.",
})


EN.update({
    "批量打印工具-By CRR": "Batch Print Tool - By CRR",
    "批量打印工具-By CRR\n\n支持 PDF、Word、Excel 的批量打印与预览。\nWord/Excel 需要本机安装 Microsoft Office 或 LibreOffice。\n所有文件均在本机处理，不上传网络。":
        "Batch Print Tool - By CRR\n\nBatch printing and preview for PDF, Word, and Excel.\n"
        "Microsoft Office or LibreOffice is required for Word/Excel files.\n"
        "All files are processed locally and are never uploaded.",
})


EN.update({
    # Explorer context menu
    "注册 PDF 右键菜单": "Register PDF context menu",
    "取消 PDF 右键菜单": "Unregister PDF context menu",
    "右键菜单注册": "Context menu registration",
    "右键菜单注册仅支持 Windows。": "Context menu registration is Windows-only.",
    "注册右键菜单失败：{p0}": "Could not register the context menu: {p0}",
    "取消右键菜单失败：{p0}": "Could not unregister the context menu: {p0}",
    "已注册 PDF 右键菜单：选中单个 PDF 文件即可用本工具打印。":
        "PDF context menu registered. Select a single PDF file to print it with this tool.",
    "已取消 PDF 右键菜单注册。": "PDF context menu registration removed.",
    # Donation screen
    "小小支持，大大动力": "Small support, big motivation",
    "这个 APP 免费给大家使用。\n如果你觉得还不错，可以打赏支持一下，帮助它继续变得更好。":
        "This app is free for everyone.\nIf it helps, consider a small donation to keep it improving.",
    "这个 APP 免费给大家使用。": "This app is free for everyone.",
    "如果你觉得还不错，可以打赏支持一下，帮助它继续变得更好。":
        "If it helps, consider a small donation to keep it improving.",
    "请将收款码图片命名为\ndonate-qr.png\n放在程序旁边":
        "Name your QR image\ndonate-qr.png\nand place it beside the program",
    "扫码打赏 0.1 元": "Scan to donate ¥0.1",
    "请在二维码页面停留 {p0} 秒后再点击“已打赏”。":
        "Stay on this page for {p0} more seconds, then click “I donated”.",
    "确认已完成打赏后，点击“已打赏”。":
        "Once you have donated, click “I donated”.",
    "打赏0.1元": "Donate ¥0.1",
    "先不用啦": "Not now",
    "取消打赏": "Cancel donation",
    "已打赏": "I donated",
    "感谢老板支持": "Thank you for your support!",
})
