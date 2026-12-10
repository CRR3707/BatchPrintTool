"""Startup donation screen for the portable batch print tool."""
from __future__ import annotations

from pathlib import Path
import sys

from PyQt6.QtCore import (
    QElapsedTimer,
    Qt,
    QTimer,
    QPropertyAnimation,
    QEasingCurve,
)
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    QFrame,
)

import i18n
from i18n import tr, translate_ui
from ui_theme import make_app_icon

SETTINGS_KEY = "donation/acknowledged"
DWELL_MS = 4000
QR_FILENAMES = ("qr.png", "donate-qr.png", "donate_qr.png", "收款码.png")


def _bundled_qr() -> QPixmap | None:
    """Read the QR image embedded in the exe by PyInstaller."""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        # PyInstaller stores --add-data names with a platform separator.
        for relative in ("donation/qr.png", "donation\\qr.png"):
            candidate = Path(bundle) / relative
            if candidate.is_file():
                pixmap = QPixmap(str(candidate))
                if not pixmap.isNull():
                    return pixmap
    return None


def _qr_path() -> Path | None:
    """Look for a QR image beside the exe (or in docs when running from source)."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent)
    else:
        root = Path(__file__).resolve().parent
        candidates.extend((root, root / "docs"))
    candidates.append(Path.cwd())
    for directory in candidates:
        for filename in QR_FILENAMES:
            candidate = directory / filename
            if candidate.is_file():
                return candidate
    return None


def _placeholder_qr() -> QPixmap:
    pixmap = QPixmap(320, 320)
    pixmap.fill(Qt.GlobalColor.white)
    painter = QPainter(pixmap)
    try:
        painter.setPen(Qt.GlobalColor.darkGray)
        font = QFont("Microsoft YaHei UI", 14)
        painter.setFont(font)
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter,
                         tr("请将收款码图片命名为\ndonate-qr.png\n放在程序旁边"))
    finally:
        painter.end()
    return pixmap


def load_qr_pixmap() -> QPixmap:
    pixmap = _bundled_qr()
    if pixmap is not None:
        return pixmap.scaled(320, 320, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    path = _qr_path()
    pixmap = QPixmap(str(path)) if path is not None else QPixmap()
    if pixmap.isNull():
        return _placeholder_qr()
    return pixmap.scaled(320, 320, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)


class DonationDialog(QDialog):
    def __init__(self, parent=None, dwell_ms: int = DWELL_MS) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("小小支持，大大动力"))
        self.setWindowIcon(make_app_icon())
        # Non-modal: the main window stays usable while the donation page is open.
        self.setModal(False)
        self.setFixedSize(620, 500)
        self.dwell_ms = dwell_ms
        self._elapsed = QElapsedTimer()
        self._confirmed = False
        self._fake_click_rejected = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self.pages.addWidget(self._build_intro())
        self.pages.addWidget(self._build_qr_page())

        # Timing validity is judged by QElapsedTimer in confirm_donation().

        # Floating "thank you" toast shown after a confirmed donation.
        self.thanks = QLabel(tr("感谢老板支持"), self)
        self.thanks.setObjectName("donationThanks")
        self.thanks.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thanks.setStyleSheet(
            "QLabel#donationThanks {"
            " background: rgba(15, 118, 110, 235); color: white;"
            " font-size: 20px; font-weight: 700; border-radius: 14px; padding: 18px 28px;"
            "}"
        )
        effect = QGraphicsDropShadowEffect(self.thanks)
        effect.setBlurRadius(24)
        effect.setColor(QColor(0, 0, 0, 90))
        effect.setOffset(0, 6)
        self.thanks.setGraphicsEffect(effect)
        self.thanks.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.thanks.setWindowModality(Qt.WindowModality.NonModal)
        self.thanks.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.thanks.hide()
        self._fade = QPropertyAnimation(self.thanks, b"windowOpacity", self)
        self._close_timer = QTimer(self)
        self._close_timer.setSingleShot(True)
        self._close_timer.timeout.connect(self.accept)

        translate_ui(self)

    def _build_intro(self) -> QWidget:
        page = QFrame()
        page.setObjectName("card")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 34, 20, 30)
        layout.setSpacing(14)
        title = QLabel("小小支持，大大动力")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body = QLabel()
        body.setObjectName("donationBody")
        body.setStyleSheet(
            "QLabel#donationBody { font-size: 17px; color: #134E4A; }"
        )
        # Qt QLabel honours line-height in rich text (not in widget CSS).
        body_text = "这个 APP 免费给大家使用。\n如果你觉得还不错，可以打赏支持一下，帮助它继续变得更好。"
        first = tr("这个 APP 免费给大家使用。")
        second = tr("如果你觉得还不错，可以打赏支持一下，帮助它继续变得更好。")
        body.setText(
            f'<p style="line-height:170%; margin:0;">{first}</p>'
            f'<p style="line-height:170%; margin:0;">{second}</p>'
        )
        body.setToolTip(body_text)
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        layout.addStretch(1)
        layout.addWidget(title)
        layout.addSpacing(16)
        layout.addWidget(body)
        layout.addStretch(2)
        buttons = QHBoxLayout()
        buttons.setSpacing(24)
        self.btn_donate = QPushButton("打赏0.1元")
        self.btn_donate.setProperty("primary", True)
        self.btn_donate.setMinimumWidth(150)
        self.btn_donate.clicked.connect(self.show_qr_page)
        self.btn_skip = QPushButton("先不用啦")
        self.btn_skip.setMinimumWidth(120)
        self.btn_skip.clicked.connect(self.reject)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_skip)
        buttons.addWidget(self.btn_donate)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return page

    def _build_qr_page(self) -> QWidget:
        page = QFrame()
        page.setObjectName("card")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(22, 26, 22, 24)
        layout.setSpacing(10)
        title = QLabel("扫码打赏 0.1 元")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image = QLabel()
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image.setPixmap(load_qr_pixmap())
        layout.addWidget(title)
        layout.addSpacing(12)
        layout.addWidget(image, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(24)
        self.btn_cancel = QPushButton("取消打赏")
        self.btn_cancel.setMinimumWidth(120)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_paid = QPushButton("已打赏")
        self.btn_paid.setProperty("primary", True)
        self.btn_paid.setMinimumWidth(150)
        # Always clickable; timing validity is judged in confirm_donation().
        self.btn_paid.clicked.connect(self.confirm_donation)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_cancel)
        buttons.addWidget(self.btn_paid)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        return page

    @staticmethod
    def should_show() -> bool:
        return not bool(i18n.settings().value(SETTINGS_KEY, False, type=bool))

    def show_qr_page(self) -> None:
        self._elapsed.start()
        self.pages.setCurrentIndex(1)
        self.btn_paid.setEnabled(True)

    def _waited_enough(self) -> bool:
        if not isinstance(self.dwell_ms, (int, float)):
            self.dwell_ms = DWELL_MS
        return self._elapsed.isValid() and self._elapsed.elapsed() >= self.dwell_ms

    def confirm_donation(self) -> None:
        # Any click closes the donation page. Only a click after the dwell time
        # counts as a real donation and suppresses the page on future launches.
        if not self._waited_enough():
            self._fake_click_rejected += 1
            self.reject()
            return
        self._confirmed = True
        i18n.settings().setValue(SETTINGS_KEY, True)
        i18n.settings().sync()
        self._show_thanks()

    def _show_thanks(self) -> None:
        """Show a floating thank-you note that fades away before closing."""
        center = self.frameGeometry().center()
        self.thanks.move(center.x() - self.thanks.width() // 2,
                         center.y() - self.thanks.height() // 2)
        self.thanks.setWindowOpacity(1.0)
        self.thanks.show()
        self.thanks.raise_()
        self._fade.stop()
        self._fade.setDuration(2600)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InQuad)
        self._fade.start()
        self.btn_paid.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self._close_timer.start(2600)

    def reject(self) -> None:  # noqa: N802 - Qt callback
        self._close_timer.stop()
        self._fade.stop()
        self.thanks.hide()
        super().reject()

    def accept(self) -> None:  # noqa: N802 - Qt callback
        self._close_timer.stop()
        self._fade.stop()
        self.thanks.hide()
        super().accept()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt callback
        self.reject()
        super().closeEvent(event)
