import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from lucifer3.generation import insert_card
from lucifer3.storage import Store
from lucifer3.ui import MainWindow
from tests.conftest import add_slide, box


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_picker_keyboard_review_edits_and_reopen_persist(qapp, tmp_path, monkeypatch):
    store = Store(tmp_path / "projects/ab12ab12")
    store.set_meta("uuid", "ab12" * 8)
    store.set_meta("name", "Neurobiologie")
    store.set_meta("import_complete", True)
    add_slide(store, 2)
    add_slide(store, 3)
    store.update_image("p2-slide", boxes=[box()])
    with store.transaction("fixture"):
        insert_card(store, box(), 2, "occlusion", "p2-slide", 0)
        store.db.execute("UPDATE slides SET state='complete'")
    store.close()
    window = MainWindow(tmp_path)
    window.show()
    qapp.processEvents()
    window.tabs.setCurrentIndex(1)
    window.images_list.setCurrentRow(0)
    window.images_list.setFocus()
    QTest.keyClick(window.images_list, Qt.Key.Key_Space)
    assert window.store.rows("SELECT selected FROM images WHERE id='p2-slide'")[0]["selected"] == 1
    QTest.keyClick(window.images_list, Qt.Key.Key_3)
    assert window.current_image["grouping"] == "related"
    QTest.keyClick(window.images_list, Qt.Key.Key_Right)
    assert window.current_image["id"] == "p3-slide"
    # Single-key mode shortcuts never intercept input inside a text editor.
    window.instruction.setFocus()
    QTest.keyClicks(window.instruction, "123")
    assert window.current_image["instruction"] == "123"
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    window.use_all()
    assert len(window.store.rows("SELECT id FROM images WHERE selected=1")) == 2
    window.tabs.setCurrentIndex(2)
    window.cards_list.setCurrentRow(0)
    window.answer_edit.setPlainText("Manuell bearbeitet")
    assert window.store.cards()[0]["answer"] == "Manuell bearbeitet"
    assert not window.store.cards()[0]["approved"]
    window.close()
    qapp.processEvents()
    reopened = MainWindow(tmp_path)
    assert reopened.tabs.currentIndex() == 2
    assert reopened.store.cards()[0]["answer"] == "Manuell bearbeitet"
    assert reopened.store.meta("selected_image") == "p3-slide"
    reopened.close()


def test_canvas_draw_move_resize_and_delete_are_saved(qapp, store):
    add_slide(store, 2)
    from lucifer3.canvas import BoxCanvas
    canvas = BoxCanvas()
    canvas.resize(600, 450)
    image = store.rows("SELECT * FROM images")[0]
    canvas.load(store.root / image["path"], editable=True)
    canvas.changed.connect(lambda boxes: store.update_image("p2-slide", boxes=boxes))
    canvas.show()
    qapp.processEvents()
    start = canvas.mapFromScene(40, 30)
    end = canvas.mapFromScene(130, 100)
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(canvas.viewport(), end)
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=end)
    assert len(canvas.boxes) == 1
    before = dict(canvas.boxes[0])
    center = canvas.mapFromScene(canvas.box_rect(before).center())
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(canvas.viewport(), center + QPoint(20, 20))
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=center + QPoint(20, 20))
    assert canvas.boxes[0]["x"] > before["x"]
    corner = canvas.mapFromScene(canvas.box_rect(canvas.boxes[0]).bottomRight())
    width = canvas.boxes[0]["w"]
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=corner - QPoint(2, 2))
    QTest.mouseMove(canvas.viewport(), corner + QPoint(20, 20))
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=corner + QPoint(20, 20))
    assert canvas.boxes[0]["w"] > width
    canvas.delete_box()
    assert store.rows("SELECT boxes FROM images")[0]["boxes"] == "[]"
    canvas.close()
