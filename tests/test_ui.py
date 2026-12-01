import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QLabel,
    QMessageBox,
    QStyle,
    QStyleOptionButton,
)

from lucifer3.generation import insert_card
from lucifer3.storage import Store
from lucifer3.ui import CheckBox, MainWindow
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
    window.tabs.setCurrentIndex(0)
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
    QTest.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=corner + QPoint(12, 12))
    assert canvas.drag[0] == "resize" and len(canvas.boxes) == 1
    QTest.mouseMove(canvas.viewport(), corner + QPoint(20, 20))
    QTest.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=corner + QPoint(20, 20))
    assert canvas.boxes[0]["w"] > width
    canvas.delete_box()
    assert store.rows("SELECT boxes FROM images")[0]["boxes"] == "[]"
    canvas.close()


def test_tab_order_image_filters_slide_shortcut_and_review_resize(qapp, tmp_path):
    store = Store(tmp_path / "projects/test")
    add_slide(store, 1)
    path = add_slide(store, 2)
    store.db.execute("INSERT INTO images(id,slide_id,path,kind) VALUES ('diagram',2,?,'embedded')", (path,))
    store.close()
    window = MainWindow(tmp_path)
    window.show()
    qapp.processEvents()
    assert window.tabs.tabText(0) == "1 · Image Occlusion"
    assert window.tabs.tabText(1) == "2 · Folien"
    window.image_filter.setCurrentIndex(2)
    assert all(i["kind"] == "slide" for i in window.image_data)
    window.image_filter.setCurrentIndex(3)
    assert [i["id"] for i in window.image_data] == ["diagram"]
    assert window.reveal.currentData() == "all"
    window.tabs.setCurrentIndex(1)
    window.slides_list.setCurrentRow(0)
    assert window.skip_checkbox.isEnabled() and window.skip_checkbox.isChecked()
    window.slides_list.setFocus()
    QTest.keyClick(window.slides_list, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
    assert not window.store.rows("SELECT skipped FROM slides WHERE id=1")[0]["skipped"]
    window.tabs.setCurrentIndex(2)
    qapp.processEvents()
    before = window.review_split.sizes()
    handle = window.review_split.handle(1)
    center = handle.rect().center()
    QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=center)
    QTest.mouseMove(handle, center + QPoint(0, 60))
    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=center + QPoint(0, 60))
    qapp.processEvents()
    assert window.review_split.sizes() != before
    assert window.store.meta("review_sizes") == window.review_split.sizes()
    window.review_split.setSizes([32, 32, 600])
    assert window.review_split.sizes()[0] < 60
    window.close()
    reopened = MainWindow(tmp_path)
    assert reopened.store.meta("review_sizes") is not None
    reopened.close()


def test_settings_popup_options_are_not_clipped(qapp, tmp_path, monkeypatch):
    window = MainWindow(tmp_path)
    checked = []
    def inspect(dialog):
        dialog.show()
        qapp.processEvents()
        combos = dialog.findChildren(QComboBox)
        for combo in combos:
            combo.showPopup()
            qapp.processEvents()
            required = max(combo.fontMetrics().horizontalAdvance(combo.itemText(i)) for i in range(combo.count()))
            assert combo.view().viewport().width() >= required + 16
            combo.hidePopup()
        checked.append(True)
        dialog.close()
    monkeypatch.setattr(QDialog, "exec", inspect)
    window.settings()
    assert checked
    window.close()


def review_window(tmp_path):
    store = Store(tmp_path / "projects/review")
    store.set_meta("name", "Vorlesung")
    add_slide(store, 2)
    store.update_image("p2-slide", selected=1, boxes=[box(), {**box("Axon"), "x": 0.6}], context="Anatomie eines Neurons")
    insert_card(store, box(), 2, "occlusion", "p2-slide", 0)
    insert_card(store, box("Axon"), 2, "occlusion", "p2-slide", 1)
    insert_card(store, {"question": "Wie arbeitet eine Synapse?", "answer": "Chemische Signalübertragung", "evidence": "Transmitterausschüttung"}, 2, "text")
    store.db.execute("UPDATE slides SET state='complete'")
    store.close()
    window = MainWindow(tmp_path)
    window.tabs.setCurrentIndex(2)
    return window


def test_review_full_text_search_combines_filters_and_clears(qapp, tmp_path):
    window = review_window(tmp_path)
    for text, count in [("SYNAPSE", 1), ("chemische signalübertragung", 1), ("Transmitterausschüttung", 1),
                        ("Anatomie Neurons", 2), ("Axon", 1), ("nicht vorhanden", 0), ("", 3)]:
        window.card_search.setText(text)
        assert window.cards_list.count() == count
    window.card_filter.setCurrentIndex(3)
    window.card_search.setText("Neuron")
    assert window.cards_list.count() == 0
    window.card_search.clear()
    assert window.cards_list.count() == 1
    assert not window.show_image_button.isVisibleTo(window.tabs.widget(2))
    window.close()


def test_review_approval_advances_and_unapproved_filter_removes(qapp, tmp_path):
    window = review_window(tmp_path)
    window.cards_list.setCurrentRow(0)
    first = window.current_card["id"]
    window.approved.setChecked(True)
    assert window.store.rows("SELECT approved FROM cards WHERE id=?", (first,))[0]["approved"]
    assert window.cards_list.currentRow() == 1
    window.card_filter.setCurrentIndex(1)
    window.cards_list.setCurrentRow(0)
    window.approve_current()
    assert window.cards_list.count() == 1
    assert not window.current_card["approved"]
    window.approve_current()
    assert not window.card_data and window.current_card is None
    window.close()


def test_excluded_card_is_done_and_leaves_review_queue_without_false_approval(qapp, tmp_path):
    window = review_window(tmp_path)
    window.card_filter.setCurrentIndex(1)
    first = window.current_card["id"]
    window.included.setChecked(False)
    assert window.cards_list.count() == 2
    excluded = next(c for c in window.store.cards() if c["id"] == first)
    assert not excluded["approved"] and not excluded["included"]
    assert "✓" in window.card_label(excluded) and "erledigt · ausgeschlossen" in window.card_label(excluded)
    window.card_filter.setCurrentIndex(0)
    window.cards_list.setCurrentRow(next(i for i, c in enumerate(window.card_data) if c["id"] == first))
    assert window.approved.text() == "Erledigt · ausgeschlossen"
    assert not window.approved.isEnabled()
    window.included.setChecked(True)
    window.card_filter.setCurrentIndex(1)
    assert window.cards_list.count() == 3
    window.store.skip_slide(2, True)
    window.refresh()
    assert window.cards_list.count() == 0
    window.close()


def test_slide_done_toggle_and_pending_card_approval_without_generation(qapp, tmp_path):
    window = review_window(tmp_path)
    window.store.update_image("p2-slide", reveal="one")
    window.refresh_cards()
    assert not window.slide_complete.isChecked()
    assert "offen" in window.slides_list.item(0).text()
    assert window.approved.isEnabled()
    assert "exportierbar" in window.card_status.text()
    first = window.current_card["id"]
    window.approved.setChecked(True)
    before = window.store.cards()
    window.slide_complete.setChecked(True)
    assert all(c["slide_state"] == "complete" for c in window.store.cards())
    assert [c["id"] for c in before] == [c["id"] for c in window.store.cards()]
    assert next(c for c in window.store.cards() if c["id"] == first)["approved"]
    window.slide_complete.setChecked(False)
    assert all(c["slide_state"] == "pending" and not c["approved"] for c in window.store.cards())
    window.close()


def test_ui_export_available_during_generation_with_nonblocking_review_warning(qapp, tmp_path, monkeypatch):
    window = review_window(tmp_path)
    destination = tmp_path / "during.apkg"
    window.store.set_meta("uuid", "ab12" * 8)
    window.store.set_meta("name", "Vorlesung")
    run_id = window.store.start_run("generate")
    window.store.db.execute("UPDATE slides SET state='running'")
    monkeypatch.setattr(window, "busy", lambda: True)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(destination), ""))
    warnings = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: warnings.append(a) or QMessageBox.StandardButton.Yes)
    window.update_enabled()
    assert window.export_button.isEnabled()
    window.export_clicked()
    assert destination.exists() and window.store.active()
    assert len(warnings) == 1
    assert "3 von 3" in warnings[0][2]
    assert warnings[0][4] == QMessageBox.StandardButton.No
    window.store.stop_run(run_id)
    monkeypatch.setattr(window, "busy", lambda: False)
    window.close()


@pytest.mark.parametrize("proceed", [False, True])
def test_export_warning_counts_only_included_unapproved_cards_and_can_cancel(qapp, tmp_path, monkeypatch, proceed):
    window = review_window(tmp_path)
    cards = window.store.cards()
    window.store.edit_card(cards[0]["id"], approved=1)
    window.store.edit_card(cards[1]["id"], included=0)
    warnings, dialogs, exports = [], [], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a: warnings.append(a[2]) or (
        QMessageBox.StandardButton.Yes if proceed else QMessageBox.StandardButton.No))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: dialogs.append(True) or (str(tmp_path / "deck.apkg"), ""))
    monkeypatch.setattr("lucifer3.ui.export_deck", lambda *a: exports.append(True) or 2)
    window.export_clicked()
    assert len(warnings) == 1 and "1 von 2" in warnings[0]
    assert len(dialogs) == len(exports) == int(proceed)
    window.close()


def test_export_no_review_warning_when_remaining_cards_approved_or_excluded(qapp, tmp_path, monkeypatch):
    window = review_window(tmp_path)
    cards = window.store.cards()
    window.store.edit_card(cards[0]["id"], approved=1)
    window.store.edit_card(cards[1]["id"], approved=1)
    window.store.edit_card(cards[2]["id"], included=0)
    add_slide(window.store, 3)
    insert_card(window.store, {"question": "Ausgeschlossen?", "answer": "Ja", "evidence": "Beleg"}, 3, "text")
    window.store.skip_slide(3, True)
    monkeypatch.setattr(QMessageBox, "question", lambda *a: pytest.fail("Nothing included remains unreviewed"))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    window.export_clicked()
    window.close()


def test_occlusion_review_has_description_and_navigates_to_exact_image_box(qapp, tmp_path):
    window = review_window(tmp_path)
    window.card_filter.setCurrentIndex(2)
    row = next(i for i, c in enumerate(window.card_data) if c["target"] == 1)
    window.cards_list.setCurrentRow(row)
    # Legacy question remains in storage but is never shown or exported.
    window.store.db.execute("UPDATE cards SET question='Legacy Zusatzfrage?' WHERE kind='occlusion'")
    window.refresh_cards()
    assert window.question_edit.toPlainText() == "Anatomie eines Neurons"
    assert window.question_edit.isReadOnly()
    assert "Legacy" not in window.preview.toPlainText()
    assert "Legacy" not in window.cards_list.currentItem().text()
    window.image_filter.setCurrentIndex(3)  # Hides the whole-slide target.
    window.show_card_image()
    assert window.tabs.currentIndex() == 0
    assert window.image_filter.currentIndex() == 0
    assert window.current_image["id"] == "p2-slide"
    assert window.image_canvas.selected == window.box_combo.currentIndex() == 1
    assert window.store.meta("selected_box") == {"image": "p2-slide", "index": 1}
    window.card_search.setText("Legacy")
    assert window.cards_list.count() == 0
    window.card_search.clear()
    window.current_card["target"] = 99  # A retained stale card can reference a deleted box.
    window.show_card_image()
    assert window.image_canvas.selected == -1
    window.delete_box()
    assert len(window.image_canvas.boxes) == 2
    window.close()


def test_generation_confirmation_reports_start_resume_and_remaining(qapp, tmp_path, monkeypatch):
    store = Store(tmp_path / "projects/generation")
    for sid in range(1, 5):
        add_slide(store, sid)
    store.close()
    window = MainWindow(tmp_path)
    messages, starts, info = [], [], []
    monkeypatch.setattr(QMessageBox, "question", lambda parent, title, text: messages.append((title, text)) or QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda parent, title, text: info.append(text))
    monkeypatch.setattr(window, "start_job", lambda kind: starts.append(kind))
    window.generate_clicked()
    assert messages[-1][0] == "Generierung starten"
    assert "3 von 3" in messages[-1][1]
    window.store.db.execute("UPDATE slides SET state='complete' WHERE id=2")
    window.store.db.execute("UPDATE slides SET state='failed' WHERE id=3")
    window.generate_clicked()
    assert messages[-1][0] == "Generierung fortsetzen"
    assert "2 von 3" in messages[-1][1] and "Bereits fertig: 1" in messages[-1][1]
    window.store.db.execute("UPDATE slides SET state='pending' WHERE id=2")
    rid = window.store.start_run("generate")
    window.store.stop_run(rid)
    window.generate_clicked()
    assert messages[-1][0] == "Generierung fortsetzen"
    window.store.db.execute("UPDATE slides SET state='complete'")
    window.generate_clicked()
    assert len(starts) == 3 and "nichts zu generieren" in info[-1]
    window.close()


def test_header_checkbox_geometry_and_review_handles(qapp, tmp_path):
    window = MainWindow(tmp_path)
    labels = [label.text() for label in window.findChildren(QLabel)]
    assert "Vorlesungen rein. Wissen bleibt." not in labels
    assert "LUCIFER" in labels and "LUCIFER 3" not in labels
    assert not window.brand_icon.pixmap().isNull()
    assert "⌫" in window.delete_box_button.text()
    assert window.review_split.handleWidth() == 4
    checkbox = CheckBox("Test")
    checkbox.setStyleSheet(window.styleSheet())
    checkbox.resize(150, 40)
    checkbox.show()
    qapp.processEvents()
    rects, images = [], []
    for checked in (False, True):
        checkbox.setChecked(checked)
        option = QStyleOptionButton()
        checkbox.initStyleOption(option)
        rect = checkbox.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, checkbox)
        rects.append(rect)
        images.append(checkbox.grab().toImage().copy(rect))
    assert rects[0] == rects[1] and rects[0].width() >= 24
    assert images[0] != images[1]
    checkbox.close()
    window.close()
