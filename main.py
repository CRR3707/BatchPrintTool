"""Portable batch printing tool entry point."""
from __future__ import annotations

import os
import sys


def main() -> int:
    if len(sys.argv) >= 4 and sys.argv[1] == "--convert":
        from office_convert import worker_main
        return worker_main(sys.argv[2:])

    from PyQt6.QtCore import QLibraryInfo, QLocale, QTranslator, QTimer
    from PyQt6.QtWidgets import QApplication

    from batch_window import BatchPrintWindow
    import context_menu
    from donation_dialog import DonationDialog
    import i18n
    from office_convert import SUPPORTED_SUFFIXES
    from ui_theme import apply_app_style, make_app_icon

    i18n.initialize()
    app = QApplication(sys.argv)
    if i18n.current_language() == "zh-CN":
        translator = QTranslator(app)
        if translator.load(
            QLocale(QLocale.Language.Chinese, QLocale.Country.China),
            "qtbase", "_", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath),
        ):
            app.installTranslator(translator)
    app.setApplicationName(i18n.tr("批量打印"))
    app.setOrganizationName("BatchPrintTool")
    app.setWindowIcon(make_app_icon())
    app.setStyle("Fusion")
    apply_app_style(app)
    window = BatchPrintWindow()
    window.show()
    # Both windows are visible at startup: the main tool and the donation page.
    donation = None
    if DonationDialog.should_show():
        donation = DonationDialog(parent=window)
        donation.show()
    arguments = [value for value in sys.argv[1:] if value != context_menu.ARG_FLAG]
    paths = [
        os.path.abspath(value) for value in arguments
        if os.path.isfile(value) and os.path.splitext(value)[1].lower() in SUPPORTED_SUFFIXES
    ]
    # Explorer invokes the verb once per selected file; only one PDF is allowed.
    if context_menu.ARG_FLAG in sys.argv and len(paths) > 1:
        paths = paths[:1]
    if paths:
        QTimer.singleShot(0, lambda: window.add_paths(paths))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
