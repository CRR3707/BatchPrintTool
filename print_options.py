"""Print options, N-up imposition, and page layout math for the portable tool."""
from __future__ import annotations

from dataclasses import dataclass, field
import math

from PyQt6.QtCore import QMarginsF, QRectF
from PyQt6.QtGui import QColor, QImage, QPageLayout, QPageSize, QPainter, QPen
from PyQt6.QtPrintSupport import QPrinter

from i18n import tr


PRINT_DPI = 300
MAX_PRINT_PX = 5000
MAX_PRINT_PIXELS = 32_000_000

PAPER_CHOICES = (
    QPageSize.PageSizeId.A4,
    QPageSize.PageSizeId.A3,
    QPageSize.PageSizeId.A5,
    QPageSize.PageSizeId.B5,
    QPageSize.PageSizeId.Letter,
    QPageSize.PageSizeId.Legal,
)

PAGE_ORDERS = (
    ("row_lr", "从左到右，再换行"),
    ("row_rl", "从右到左，再换行"),
    ("col_tb", "从上到下，再换列"),
    ("col_bt", "从下到上，再换列"),
    ("snake_lr", "蛇形：首行从左到右"),
    ("snake_rl", "蛇形：首行从右到左"),
)


@dataclass
class PrintOptions:
    printer_name: str = ""
    paper: QPageSize.PageSizeId | None = QPageSize.PageSizeId.A4
    orientation: str = "portrait"  # portrait | landscape
    margin_mm: float = 10.0
    scale_mode: str = "shrink"  # shrink | fit | actual
    color_mode: str = "color"  # color | grayscale
    duplex: str = "none"  # none | long_edge | short_edge
    collate: bool = True
    layout: str = "normal"  # normal | booklet
    columns: int = 1
    rows: int = 1
    page_order: str = "row_lr"
    borders: bool = False
    reverse: bool = False
    print_annotations: bool = True
    auto_center: bool = True
    auto_rotate: bool = False
    booklet_binding: str = "left"  # left | right
    booklet_sides: str = "both"  # both | front | back
    page_indices: list[int] = field(default_factory=list)
    copies: int = 1

    @property
    def pages_per_sheet(self) -> int:
        return 2 if self.layout == "booklet" else max(1, self.columns * self.rows)

    def validate(self) -> None:
        if self.layout not in ("normal", "booklet"):
            raise ValueError(tr("不支持的排版方式。"))
        if not (1 <= self.columns <= 8 and 1 <= self.rows <= 8):
            raise ValueError(tr("行列数必须在 1～8 之间。"))
        if self.columns * self.rows > 36:
            raise ValueError(tr("每面最多 36 页。"))
        if self.page_order not in {key for key, _ in PAGE_ORDERS}:
            raise ValueError(tr("不支持的页面顺序。"))
        if self.duplex not in ("none", "long_edge", "short_edge"):
            raise ValueError(tr("不支持的双面方式。"))
        if self.booklet_binding not in ("left", "right") or self.booklet_sides not in ("both", "front", "back"):
            raise ValueError(tr("不支持的小册子设置。"))
        if self.scale_mode not in ("shrink", "fit", "actual"):
            raise ValueError(tr("不支持的缩放方式。"))
        if self.color_mode not in ("color", "grayscale"):
            raise ValueError(tr("不支持的颜色模式。"))


@dataclass(frozen=True)
class Sheet:
    front: tuple[int | None, ...] = ()
    back: tuple[int | None, ...] = ()
    front_portrait: bool = True
    back_portrait: bool = True

    @property
    def mixed(self) -> bool:
        return bool(self.back) and self.front_portrait != self.back_portrait


@dataclass(frozen=True)
class SheetGeometry:
    width: float
    height: float
    left: float
    top: float
    right: float
    bottom: float

    @property
    def content_width(self) -> float:
        return max(self.width - self.left - self.right, 1.0)

    @property
    def content_height(self) -> float:
        return max(self.height - self.top - self.bottom, 1.0)

    @property
    def portrait(self) -> bool:
        return self.height >= self.width


def face_pages(sheet: Sheet, back: bool = False) -> tuple[int | None, ...]:
    return sheet.back if back else sheet.front


def _auto_orientation(options: PrintOptions, indices: tuple[int | None, ...],
                      page_is_portrait) -> bool:
    if options.orientation == "portrait":
        return True
    if options.orientation == "landscape":
        return False
    first = next((index for index in indices if index is not None), None)
    if first is None:
        return True
    if options.layout == "booklet":
        return False
    if options.columns * options.rows == 1:
        return bool(page_is_portrait(first))
    return options.rows >= options.columns


def build_sheets(page_count: int, options: PrintOptions, page_is_portrait) -> list[Sheet]:
    """Turn selected PDF pages into physical sheets (front/back faces)."""
    options.validate()
    valid = [index for index in options.page_indices if 0 <= index < page_count]
    if not valid:
        return []
    if options.layout == "booklet":
        padded: list[int | None] = [*valid, *([None] * (-len(valid) % 4))]
        sheets: list[Sheet] = []
        for number in range(len(padded) // 4):
            front = (padded[-1 - 2 * number], padded[2 * number])
            back = (padded[2 * number + 1], padded[-2 - 2 * number])
            if options.booklet_binding == "right":
                front, back = front[::-1], back[::-1]
            sheets.append(Sheet(front, back, False, False))
        return sheets[::-1] if options.reverse else sheets

    if options.reverse:
        valid.reverse()
    count = max(1, options.columns * options.rows)
    if count == 1:
        faces = [(index,) for index in valid]
    else:
        faces = [tuple(valid[i:i + count]) for i in range(0, len(valid), count)]
    stride = 1 if options.duplex == "none" else 2
    sheets = []
    for position in range(0, len(faces), stride):
        front = faces[position]
        back = faces[position + 1] if stride == 2 and position + 1 < len(faces) else ()
        sheets.append(Sheet(
            front, back,
            _auto_orientation(options, front, page_is_portrait),
            _auto_orientation(options, back, page_is_portrait) if back else False,
        ))
    return sheets


def _cell_for_position(position: int, columns: int, rows: int, order: str) -> tuple[int, int]:
    row = position // columns
    column = position % columns
    if order == "row_lr":
        return row, column
    if order == "row_rl":
        return row, columns - 1 - column
    if order == "col_tb":
        return position % rows, position // rows
    if order == "col_bt":
        return rows - 1 - (position % rows), position // rows
    if order == "snake_lr":
        return row, (column if row % 2 == 0 else columns - 1 - column)
    if order == "snake_rl":
        return row, (columns - 1 - column if row % 2 == 0 else column)
    return row, column


def face_cells(outer: QRectF, indices: tuple[int | None, ...], options: PrintOptions):
    """Yield (page_index_or_None, cell_rect) in the selected reading order."""
    if options.layout == "booklet":
        columns, rows = 2, 1
    else:
        columns, rows = max(1, options.columns), max(1, options.rows)
    width, height = outer.width() / columns, outer.height() / rows
    gap = min(width, height) * 0.025 if columns * rows > 1 or options.layout == "booklet" else 0.0
    for position, page_index in enumerate(indices):
        row, column = _cell_for_position(position, columns, rows, options.page_order)
        yield page_index, QRectF(
            outer.x() + column * width + gap / 2,
            outer.y() + row * height + gap / 2,
            max(width - gap, 1.0),
            max(height - gap, 1.0),
        )


def content_target(cell: QRectF, page_size: tuple[float, float], units_per_mm: float,
                   options: PrintOptions) -> tuple[QRectF, int]:
    """Return the destination rect and a 0/90 rotation that fits the page."""
    if options.scale_mode not in ("shrink", "fit", "actual"):
        raise ValueError(tr("不支持的打印缩放方式。"))
    width = page_size[0] * 25.4 / 72 * units_per_mm
    height = page_size[1] * 25.4 / 72 * units_per_mm
    if min(width, height, cell.width(), cell.height()) <= 0:
        return QRectF(cell), 0
    rotate = 0
    if options.auto_rotate and (width > height) != (cell.width() > cell.height()):
        width, height = height, width
        rotate = 90
    factor = min(cell.width() / width, cell.height() / height)
    if options.scale_mode == "shrink":
        factor = min(factor, 1.0)
    elif options.scale_mode == "actual":
        factor = 1.0
    width, height = width * factor, height * factor
    x = cell.x() + (cell.width() - width) / 2 if options.auto_center else cell.x()
    y = cell.y() + (cell.height() - height) / 2 if options.auto_center else cell.y()
    return QRectF(x, y, width, height), rotate


def apply_sheet_layout(printer: QPrinter, options: PrintOptions, portrait: bool) -> SheetGeometry:
    printer.setFullPage(False)
    if options.paper is not None:
        printer.setPageSize(QPageSize(options.paper))
    printer.setPageOrientation(
        QPageLayout.Orientation.Portrait if portrait else QPageLayout.Orientation.Landscape)
    margin = max(float(options.margin_mm), 0.0)
    printer.setPageMargins(QMarginsF(margin, margin, margin, margin), QPageLayout.Unit.Millimeter)

    final = printer.pageLayout()
    full = final.fullRect(QPageLayout.Unit.Millimeter)
    margins = final.margins(QPageLayout.Unit.Millimeter)
    width, height = full.width(), full.height()
    left, top, right, bottom = margins.left(), margins.top(), margins.right(), margins.bottom()
    # Defensive alignment for drivers that report the paper without transposing.
    if portrait and width > height:
        width, height = height, width
        left, top, right, bottom = top, right, bottom, left
    elif not portrait and height > width:
        width, height = height, width
        left, top, right, bottom = top, right, bottom, left
    return SheetGeometry(width, height, left, top, right, bottom)


def page_is_portrait(size: tuple[float, float]) -> bool:
    return size[1] >= size[0]


def page_pixels_for_target(target: QRectF, draw_width: float, content_width_mm: float,
                           page_size: tuple[float, float] | None = None) -> int:
    if draw_width <= 0:
        return 1
    wanted = int(content_width_mm / 25.4 * PRINT_DPI * target.width() / draw_width)
    if page_size is not None and page_size[1] > 0:
        limit = int(math.sqrt(MAX_PRINT_PIXELS * page_size[0] / page_size[1]))
        wanted = min(wanted, max(1, limit))
    return max(1, min(wanted, MAX_PRINT_PX, int(target.width())))


def draw_image_rotated(painter: QPainter, target: QRectF, image: QImage, rotate: int) -> None:
    if rotate % 180:
        painter.save()
        painter.translate(target.center())
        painter.rotate(rotate)
        painter.drawImage(
            QRectF(-target.height() / 2, -target.width() / 2, target.height(), target.width()),
            image,
        )
        painter.restore()
    else:
        painter.drawImage(target, image)


def draw_cell_border(painter: QPainter, rect: QRectF, options: PrintOptions, width: float) -> None:
    color = QColor("#737373" if options.color_mode == "grayscale" else "#64748B")
    painter.setPen(QPen(color, max(1.0, width * 0.0007)))
    painter.drawRect(rect)
