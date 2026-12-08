#!/usr/bin/env python3
"""Entry point — GNSS Simulation Lab v2.0."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from gnss_lab.app_controller import AppController
from gnss_lab.gui.main_window import MainWindow


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    logger = logging.getLogger(__name__)
    logger.info("Starting GNSS Simulation Lab v2.0")

    app = QApplication(sys.argv)
    app.setApplicationName("GNSS Simulation Lab")
    app.setOrganizationName("GNSS Lab")
    app.setFont(QFont("Segoe UI", 10))

    controller = AppController()
    window = MainWindow(controller)
    window.show()

    code = app.exec()
    logger.info("Exited with code %s", code)
    return code


if __name__ == "__main__":
    sys.exit(main())
