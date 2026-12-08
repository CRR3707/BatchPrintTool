"""PDF rendering and native printing for the portable batch print tool."""
from __future__ import annotations

import pymupdf
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPageSize, QPainter
from PyQt6.QtPrintSupport import QPrinter, QPrinterInfo

from print_options import (
    MAX_PRINT_PX,
    PrintOptions,
    apply_sheet_layout,
    build_sheets,
    content_target,
    draw_cell_border,
    draw_image_rotated,
    face_cells,
    face_pages,
    page_is_portrait,
    page_pixels_for_target,
)
from i18n import tr


class PrintError(RuntimeError):
    pass


class PrintCancelled(RuntimeError):
    pass


def default_printer_name() -> str:
    names = QPrinterInfo.availablePrinterNames()
    if not names:
        return ""
    default = QPrinterInfo.defaultPrinterName()
    return default if default in names else names[0]


def available_printers() -> list[str]:
    return list(QPrinterInfo.availablePrinterNames())


def supported_papers(printer_name: str) -> list:
    if not printer_name:
        return []
    info = QPrinterInfo.printerInfo(printer_name)
    if info.isNull():
        return []
    result = []
    for size in info.supportedPageSizes():
        if size.id() != QPageSize.PageSizeId.Custom and size.id() not in result:
            result.append(size.id())
    return result


def page_size_mm(doc: pymupdf.Document, index: int) -> tuple[float, float]:
    rect = doc.load_page(index).rect
    return rect.width, rect.height


def _qimage_from_pixmap(pix: pymupdf.Pixmap) -> QImage:
    if pix.n not in (1, 3):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    fmt = QImage.Format.Format_Grayscale8 if pix.n == 1 else QImage.Format.Format_RGB888
    image = QImage(pix.samples, pix.width, pix.height, pix.stride, fmt)
    return image.convertToFormat(QImage.Format.Format_RGB32)


def render_page(doc: pymupdf.Document, index: int, width: int, options: PrintOptions) -> QImage:
    page = doc.load_page(index)
    base = page.rect.width or 1.0
    zoom = max(int(width), 1) / base
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False,
                          annots=bool(options.print_annotations))
    image = _qimage_from_pixmap(pix)
    if options.color_mode == "grayscale":
        image = image.convertToFormat(QImage.Format.Format_Grayscale8)
    return image


def _create_printer(options: PrintOptions, output_path: str | None) -> QPrinter:
    if output_path:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(output_path)
        return printer
    info = QPrinterInfo.printerInfo(options.printer_name)
    if info.isNull():
        raise PrintError(tr("没有可用的打印机，请先在打印设置中选择打印机。"))
    printer = QPrinter(info, QPrinter.PrinterMode.HighResolution)
    if not printer.isValid() or printer.printerName() != options.printer_name:
        raise PrintError(tr("打印机不可用，请检查连接或重新选择打印机。"))
    return printer


def _face_list(sheets, options: PrintOptions):
    faces = []
    for sheet in sheets:
        if face_pages(sheet) and (options.layout != "booklet" or options.booklet_sides in ("both", "front")):
            faces.append((face_pages(sheet), sheet.front_portrait))
        if face_pages(sheet, True) and (options.layout != "booklet" or options.booklet_sides in ("both", "back")):
            faces.append((face_pages(sheet, True), sheet.back_portrait))
    return faces


def print_document(pdf_path: str, options: PrintOptions, *, output_path: str | None = None,
                   progress=None, cancel=None, password: str = "") -> None:
    """Print one PDF as one printer job. output_path is used by tests and PDF export."""
    options.validate()
    doc = pymupdf.open(pdf_path)
    try:
        if doc.needs_pass and not doc.authenticate(password or ""):
            raise PrintError(tr("PDF 需要密码，无法打印。"))
        sizes = {index: page_size_mm(doc, index) for index in range(doc.page_count)}
        sheets = build_sheets(doc.page_count, options,
                              lambda index: page_is_portrait(sizes[index]))
        if not sheets:
            raise PrintError(tr("没有可打印的页面。"))
        faces = _face_list(sheets, options)
        if not faces:
            raise PrintError(tr("没有可打印的页面。"))

        printer = _create_printer(options, output_path)
        duplex = options.duplex
        if options.layout == "booklet":
            duplex = ("long_edge" if sheets[0].front_portrait else "short_edge") \
                if options.booklet_sides == "both" else "none"
        mode = {
            "none": QPrinter.DuplexMode.DuplexNone,
            "long_edge": QPrinter.DuplexMode.DuplexLongSide,
            "short_edge": QPrinter.DuplexMode.DuplexShortSide,
        }[duplex]
        if mode == QPrinter.DuplexMode.DuplexNone:
            printer.setDuplex(mode)
        printer.setCopyCount(max(1, int(options.copies)))
        printer.setCollateCopies(bool(options.collate))
        printer.setColorMode(QPrinter.ColorMode.GrayScale if options.color_mode == "grayscale"
                             else QPrinter.ColorMode.Color)
        geometry = apply_sheet_layout(printer, options, faces[0][1])
        if mode != QPrinter.DuplexMode.DuplexNone:
            printer.setDuplex(mode)

        painter = QPainter()
        if not painter.begin(printer):
            raise PrintError(tr("无法启动打印任务，请检查打印机连接和驱动。"))
        try:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            applied_portrait = faces[0][1]
            for position, (indices, portrait) in enumerate(faces):
                if cancel and cancel():
                    printer.abort()
                    raise PrintCancelled()
                if progress:
                    progress(position, len(faces), tr("正在发送第 {p0} / {p1} 面", p0=position + 1, p1=len(faces)))
                if position > 0:
                    if portrait != applied_portrait:
                        geometry = apply_sheet_layout(printer, options, portrait)
                        applied_portrait = portrait
                    if not printer.newPage():
                        raise PrintError(tr("发送第 {p0} 面失败，请检查打印机状态。", p0=position + 1))
                viewport = painter.viewport()
                if viewport.width() <= 0 or viewport.height() <= 0:
                    raise PrintError(tr("打印机没有提供有效的可打印区域。"))
                draw_rect = QRectF(viewport)
                if portrait and draw_rect.width() > draw_rect.height():
                    draw_rect = QRectF(draw_rect.x(), draw_rect.y(), draw_rect.height(), draw_rect.width())
                elif not portrait and draw_rect.height() > draw_rect.width():
                    draw_rect = QRectF(draw_rect.x(), draw_rect.y(), draw_rect.height(), draw_rect.width())
                units = draw_rect.width() / geometry.content_width
                for page_index, cell in face_cells(draw_rect, indices, options):
                    if cancel and cancel():
                        printer.abort()
                        raise PrintCancelled()
                    if page_index is None:
                        if options.borders:
                            draw_cell_border(painter, cell, options, draw_rect.width())
                        continue
                    target, rotate = content_target(cell, sizes[page_index], units, options)
                    pixels = page_pixels_for_target(target, draw_rect.width(),
                                                    geometry.content_width, sizes[page_index])
                    pixels = min(pixels, MAX_PRINT_PX)
                    image = render_page(doc, page_index, pixels, options)
                    painter.save()
                    painter.setClipRect(cell)
                    draw_image_rotated(painter, target, image, rotate)
                    painter.restore()
                    if options.borders:
                        draw_cell_border(painter, cell, options, draw_rect.width())
            if progress:
                progress(len(faces), len(faces), tr("正在提交打印队列"))
            if not painter.end():
                raise PrintError(tr("结束打印任务失败，请检查打印机队列。"))
        except Exception:
            printer.abort()
            if painter.isActive():
                painter.end()
            raise
    finally:
        doc.close()


def render_preview_page(pdf_path: str, page_index: int, width: int, options: PrintOptions,
                        password: str = "") -> QImage:
    with pymupdf.open(pdf_path) as doc:
        if doc.needs_pass and not doc.authenticate(password or ""):
            raise PrintError(tr("PDF 需要密码，无法预览。"))
        return render_page(doc, page_index, width, options)
