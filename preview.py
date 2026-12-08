"""Single-sheet print preview used by the batch print settings dialog."""
from __future__ import annotations

from collections import OrderedDict
import pymupdf
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QPageSize, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from print_engine import render_page
from i18n import tr
from print_options import (
    PrintOptions,
    build_sheets,
    content_target,
    draw_cell_border,
    draw_image_rotated,
    face_cells,
    face_pages,
    page_is_portrait,
)


class PdfPreviewSource:
    def __init__(self, path: str, password: str = "") -> None:
        self.path = path
        self.doc = pymupdf.open(path)
        if self.doc.needs_pass and not self.doc.authenticate(password or ""):
            self.doc.close()
            raise ValueError(tr("PDF 需要密码，无法预览。"))
        self.page_count = self.doc.page_count
        self.sizes = []
        for index in range(self.page_count):
            rect = self.doc.load_page(index).rect
            self.sizes.append((rect.width, rect.height))
        self._cache: OrderedDict[tuple, QImage] = OrderedDict()
        self._cache_bytes = 0

    def page_size(self, index: int) -> tuple[float, float]:
        return self.sizes[index]

    def page_is_portrait(self, index: int) -> bool:
        return page_is_portrait(self.sizes[index])

    def render(self, index: int, width: int, options: PrintOptions) -> QImage:
        bucket = max(96, min(((max(1, width) + 63) // 64) * 64, 1600))
        key = (index, bucket, options.color_mode, bool(options.print_annotations))
        image = self._cache.get(key)
        if image is None:
            image = render_page(self.doc, index, bucket, options)
            self._cache[key] = image
            self._cache_bytes += image.sizeInBytes()
            while len(self._cache) > 32 or (self._cache_bytes > 96 * 1024 * 1024 and len(self._cache) > 1):
                _, dropped = self._cache.popitem(last=False)
                self._cache_bytes -= dropped.sizeInBytes()
        else:
            self._cache.move_to_end(key)
        return image

    def close(self) -> None:
        self._cache.clear()
        if self.doc is not None:
            self.doc.close()
            self.doc = None


class SheetPreview(QWidget):
    """Show one physical sheet, including front and back for duplex/booklet."""

    PAD = 22
    sheet_changed = pyqtSignal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.source: PdfPreviewSource | None = None
        self.options = PrintOptions()
        self.sheets = []
        self.sheet_index = 0
        self.setMinimumSize(360, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_document(self, source: PdfPreviewSource, options: PrintOptions) -> None:
        self.source = source
        self.set_options(options, keep_index=False)

    def set_options(self, options: PrintOptions, *, keep_index: bool = True) -> None:
        self.options = options
        if self.source is None:
            self.sheets = []
        else:
            self.sheets = build_sheets(
                self.source.page_count, options,
                lambda index: self.source.page_is_portrait(index) if self.source else True,
            )
        if not keep_index:
            self.sheet_index = 0
        self.sheet_index = max(0, min(self.sheet_index, max(0, len(self.sheets) - 1)))
        self.sheet_changed.emit(self.sheet_index)
        self.update()

    @property
    def sheet_count(self) -> int:
        return len(self.sheets)

    def show_sheet(self, index: int) -> None:
        if not self.sheets:
            self.sheet_index = 0
            self.sheet_changed.emit(0)
            return
        self.sheet_index = max(0, min(index, len(self.sheets) - 1))
        self.sheet_changed.emit(self.sheet_index)
        self.update()

    def next_sheet(self) -> None:
        self.show_sheet(self.sheet_index + 1)

    def previous_sheet(self) -> None:
        self.show_sheet(self.sheet_index - 1)

    def sizeHint(self) -> QSize:
        return QSize(620, 430)

    def _page_label(self, page_index: int | None) -> str:
        return tr("空白") if page_index is None else tr("第 {p0} 页", p0=page_index + 1)

    def _face_label(self, indices: tuple[int | None, ...]) -> str:
        if not indices:
            return tr("空白")
        return " · ".join(self._page_label(index) for index in indices)

    def _paper_mm(self) -> tuple[float, float]:
        paper = self.options.paper or QPageSize.PageSizeId.A4
        size = QPageSize(paper).size(QPageSize.Unit.Millimeter)
        width, height = size.width(), size.height()
        landscape = self.options.layout == "booklet" or self.options.orientation == "landscape"
        if landscape:
            width, height = max(width, height), min(width, height)
        else:
            width, height = min(width, height), max(width, height)
        return width, height

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt callback
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor("#EDF2F1"))
        if self.source is None or not self.sheets:
            painter.setPen(QColor("#64748B"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("当前没有可打印的页面"))
            return
        sheet = self.sheets[self.sheet_index]
        duplex = self.options.duplex != "none"
        if self.options.layout == "booklet":
            if self.options.booklet_sides == "back":
                faces = [(face_pages(sheet, True), True, tr("背面"))]
            elif self.options.booklet_sides == "front":
                faces = [(face_pages(sheet), False, tr("正面"))]
            else:
                faces = [(face_pages(sheet), False, tr("正面")), (face_pages(sheet, True), True, tr("背面"))]
        else:
            faces = [(face_pages(sheet), False, tr("正面"))]
            if duplex and sheet.back:
                faces.append((face_pages(sheet, True), True, tr("背面")))

        paper_w, paper_h = self._paper_mm()
        gap = 16.0
        total_w = paper_w * len(faces) + gap * (len(faces) - 1)
        total_h = paper_h
        avail_w = max(1, self.width() - 2 * self.PAD)
        avail_h = max(1, self.height() - 2 * self.PAD - 28)
        unit = min(avail_w / total_w, avail_h / total_h)
        draw_w = total_w * unit
        draw_h = total_h * unit
        x0 = (self.width() - draw_w) / 2
        y0 = self.PAD + 16

        for face_index, (indices, is_back, title) in enumerate(faces):
            px = x0 + face_index * (paper_w + gap) * unit
            paper = QRectF(px, y0, paper_w * unit, paper_h * unit)
            painter.fillRect(paper.translated(4, 4), QColor(15, 23, 42, 26))
            painter.fillRect(paper, QColor("#FFFFFF"))
            margin = max(0.0, float(self.options.margin_mm)) * unit
            content = paper.adjusted(margin, margin, -margin, -margin)
            if margin > 1:
                painter.setPen(QPen(QColor("#DCE7E4"), 1, Qt.PenStyle.DashLine))
                painter.drawRect(content)
            for page_index, cell in face_cells(content, indices, self.options):
                if page_index is None:
                    if self.options.borders:
                        draw_cell_border(painter, cell, self.options, content.width())
                    continue
                page_size = self.source.page_size(page_index)
                target, rotate = content_target(cell, page_size, unit, self.options)
                dpr = max(self.devicePixelRatioF(), 1.0)
                pixels = max(1, int(target.width() * min(dpr, 2.0)))
                image = self.source.render(page_index, pixels, self.options)
                painter.save()
                painter.setClipRect(cell)
                draw_image_rotated(painter, target, image, rotate)
                painter.restore()
                if self.options.borders:
                    draw_cell_border(painter, cell, self.options, content.width())
            if self.options.layout == "booklet":
                painter.setPen(QPen(QColor("#0F766E"), 1, Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(paper.center().x(), paper.top() + 4),
                                 QPointF(paper.center().x(), paper.bottom() - 4))
            painter.setPen(QPen(QColor("#9AA8B2"), 1))
            painter.drawRect(paper)
            painter.setPen(QColor("#64748B"))
            painter.drawText(
                QRectF(px, paper.bottom() + 3, paper.width(), 22),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                f"{title} · {self._face_label(indices)}",
            )

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt callback
        if event.angleDelta().y() > 0:
            self.previous_sheet()
        elif event.angleDelta().y() < 0:
            self.next_sheet()
        event.accept()
