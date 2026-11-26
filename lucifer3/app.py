import multiprocessing
import sys


def main():
    # Must precede Qt imports and QApplication for PyInstaller spawn workers.
    multiprocessing.freeze_support()
    if "--worker-smoke-test" in sys.argv:
        return worker_smoke_test()
    from PySide6.QtWidgets import QApplication, QMessageBox

    from lucifer3.ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Lucifer3")
    app.setOrganizationName("Lucifer3")
    try:
        window = MainWindow()
    except Exception as exc:
        QMessageBox.critical(None, "Lucifer 3", str(exc))
        return 1
    window.show()
    if "--smoke-test" in sys.argv:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(500, window.close)
        QTimer.singleShot(700, app.quit)
    return app.exec()


def worker_smoke_test():
    """Exercise the frozen spawn worker and PDFium without user data or keys."""
    import tempfile
    from pathlib import Path

    from pypdf import PdfWriter

    from lucifer3.config import home
    from lucifer3.jobs import JobManager
    from lucifer3.storage import Store

    with tempfile.TemporaryDirectory(prefix="worker-smoke-", dir=home()) as folder:
        root = Path(folder)
        pdf = root / "fixture.pdf"
        writer = PdfWriter()
        for _ in range(5):
            writer.add_blank_page(width=640, height=480)
        with pdf.open("wb") as out:
            writer.write(out)
        store = Store.create(root, pdf)
        manager = JobManager(store)
        manager.start("import", {})
        manager.process.join(40)
        if manager.process.is_alive():
            manager.cancel()
            manager.poll()
            store.close()
            return 1
        result = manager.poll()
        ok = result["state"] == "complete" and store.meta("page_count") == 5
        store.close()
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
