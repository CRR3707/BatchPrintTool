"""Small visual helpers and the portable tool's stylesheet."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication

from print_options import _cell_for_position


ACCENT = "#0F766E"
ACCENT_HOVER = "#0D9488"
TEXT = "#134E4A"
MUTED = "#64748B"


APP_QSS = """
* { font-family: "Microsoft YaHei UI", "Segoe UI", "Microsoft YaHei"; }
QMainWindow, QDialog { background: #F3F6F5; color: #134E4A; font-size: 13px; }
QWidget#central { background: transparent; }
QFrame#card {
    background: #FFFFFF;
    border: 1px solid #E2EEEC;
    border-radius: 10px;
}
QLabel#title { font-size: 18px; font-weight: 700; color: #134E4A; }
QLabel#subtitle { font-size: 12px; color: #60756A; }
QLabel#summary { font-size: 13px; font-weight: 600; color: #134E4A; }
QLabel#hint { font-size: 12px; color: #64748B; }
QLabel#section { font-size: 12px; font-weight: 600; color: #526B65; }
QPushButton {
    min-height: 22px;
    padding: 5px 14px;
    background: #FFFFFF;
    color: #134E4A;
    border: 1px solid #D5E2DE;
    border-radius: 6px;
}
QPushButton:hover { background: #F0FDFA; border-color: #99B2AC; }
QPushButton:pressed { background: #CCFBF1; }
QPushButton:disabled { color: #94A3B8; background: #F7FAF9; border-color: #E5EEEC; }
QPushButton[primary="true"] {
    background: #0F766E;
    color: #FFFFFF;
    border-color: #0F766E;
    font-weight: 600;
}
QPushButton[primary="true"]:hover { background: #0D9488; border-color: #0D9488; }
QPushButton[primary="true"]:pressed { background: #115E59; }
QPushButton[primary="true"]:disabled { background: #CBD5E1; border-color: #CBD5E1; color: #F8FAFC; }
QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 3px;
}
QToolButton:hover { background: #F0FDFA; border-color: #CCFBF1; }
QToolButton:checked { background: #CCFBF1; border-color: #0F766E; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #FFFFFF;
    border: 1px solid #D7E8E4;
    border-radius: 6px;
    padding: 4px 8px;
    min-height: 22px;
    color: #134E4A;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border-color: #0F766E;
}
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView {
    background: #FFFFFF;
    border: 1px solid #D7E8E4;
    selection-background-color: #CCFBF1;
    selection-color: #0F766E;
}
QCheckBox, QRadioButton { color: #134E4A; spacing: 6px; }
QTableWidget {
    background: #FFFFFF;
    border: 1px solid #E2EEEC;
    border-radius: 10px;
    gridline-color: #F3F6F5;
    color: #134E4A;
    outline: none;
}
QTableWidget::item { padding: 5px 8px; border-bottom: 1px solid #F8FBFA; }
QTableWidget::item:selected { background: #CCFBF1; color: #0F766E; }
QHeaderView::section {
    background: #F8FAF9;
    border: none;
    border-bottom: 1px solid #E2EEEC;
    padding: 7px 8px;
    color: #526B65;
    font-weight: 600;
}
QTabWidget::pane { border: 1px solid #E2EEEC; background: #FFFFFF; border-radius: 8px; }
QTabBar::tab {
    background: #EEF3F0;
    color: #4D6B67;
    border: 1px solid #D7E8E4;
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    padding: 6px 18px;
    margin-right: 2px;
}
QTabBar::tab:selected { background: #FFFFFF; color: #0F766E; font-weight: 600; }
QScrollArea { background: transparent; border: none; }
QScrollArea#settingsScroll {
    background: #FFFFFF;
    border: 1px solid #E2EEEC;
    border-radius: 10px;
}
QWidget#settingsInner { background: #FFFFFF; border-radius: 10px; }
QListWidget {
    background: #F8FAF9;
    border: 1px solid #E2EEEC;
    border-radius: 8px;
    outline: none;
    padding: 4px;
}
QListWidget::item { padding: 8px 10px; border-radius: 6px; color: #4D6B67; }
QListWidget::item:selected { background: #CCFBF1; color: #0F766E; font-weight: 600; }
QListWidget::item:hover { background: #F0FDFA; }
QLineEdit[invalid="true"] { border: 1px solid #DC2626; background: #FEF2F2; }
QToolTip {
    background: #FFFFFF;
    color: #134E4A;
    border: 1px solid #CBD5E1;
    padding: 4px;
}
"""


def apply_app_style(app: QApplication) -> None:
    app.setStyleSheet(APP_QSS)


def make_app_icon(size: int = 64) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#0F766E"))
    painter.drawRoundedRect(QRectF(2, 2, size - 4, size - 4), 14, 14)
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawRoundedRect(QRectF(size * 0.24, size * 0.2, size * 0.52, size * 0.32), 5, 5)
    painter.drawRoundedRect(QRectF(size * 0.18, size * 0.43, size * 0.64, size * 0.32), 6, 6)
    painter.setPen(QPen(QColor("#0F766E"), max(2, size // 24)))
    painter.drawLine(int(size * 0.32), int(size * 0.62), int(size * 0.68), int(size * 0.62))
    painter.end()
    return QIcon(pixmap)


def file_icon(kind: str, size: int = 32) -> QIcon:
    colors = {"pdf": "#D14343", "word": "#2B579A", "excel": "#217346"}
    labels = {"pdf": "PDF", "word": "W", "excel": "X"}
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors.get(kind, "#64748B")))
    painter.drawRoundedRect(QRectF(2, 1, size - 4, size - 2), 5, 5)
    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Segoe UI", 8 if kind == "pdf" else 11)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, labels.get(kind, "F"))
    painter.end()
    return QIcon(pixmap)


def order_icon(mode: str, size: int = 34) -> QIcon:
    pixmap = QPixmap(size, int(size * 0.78))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    width = size
    height = int(size * 0.78)
    cell_w = (width - 8) / 2
    cell_h = (height - 8) / 2
    painter.setPen(QPen(QColor("#99B2AC"), 1))
    painter.setBrush(QColor("#F3F6F5"))
    for row in range(2):
        for column in range(2):
            painter.drawRoundedRect(
                QRectF(3 + column * (cell_w + 2), 3 + row * (cell_h + 2), cell_w, cell_h), 2, 2)
    painter.setPen(QColor("#0F766E"))
    font = QFont("Segoe UI", 6)
    font.setBold(True)
    painter.setFont(font)
    for position in range(4):
        row, column = _cell_for_position(position, 2, 2, mode)
        painter.drawText(
            QRectF(3 + column * (cell_w + 2), 3 + row * (cell_h + 2), cell_w, cell_h),
            Qt.AlignmentFlag.AlignCenter, str(position + 1))
    painter.end()
    return QIcon(pixmap)


def gear_icon(size: int = 18, color: str = "#134E4A") -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(size / 2, size / 2)
    painter.setPen(QPen(QColor(color), max(1.3, size / 12)))
    radius = size * 0.31
    for index in range(8):
        painter.drawLine(0, int(-radius), 0, int(-radius * 1.38))
        painter.rotate(45)
    painter.drawEllipse(QRectF(-radius, -radius, radius * 2, radius * 2))
    hole = radius * 0.42
    painter.drawEllipse(QRectF(-hole, -hole, hole * 2, hole * 2))
    painter.end()
    return QIcon(pixmap)


def trash_icon(size: int = 18, color: str = "#B91C1C") -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor(color), max(1.3, size / 13)))
    painter.drawLine(int(size * 0.26), int(size * 0.32), int(size * 0.74), int(size * 0.32))
    painter.drawLine(int(size * 0.4), int(size * 0.32), int(size * 0.4), int(size * 0.22))
    painter.drawLine(int(size * 0.4), int(size * 0.22), int(size * 0.6), int(size * 0.22))
    painter.drawLine(int(size * 0.6), int(size * 0.22), int(size * 0.6), int(size * 0.32))
    painter.drawRoundedRect(QRectF(size * 0.33, size * 0.36, size * 0.34, size * 0.43), 2, 2)
    painter.drawLine(int(size * 0.43), int(size * 0.45), int(size * 0.43), int(size * 0.7))
    painter.drawLine(int(size * 0.57), int(size * 0.45), int(size * 0.57), int(size * 0.7))
    painter.end()
    return QIcon(pixmap)
