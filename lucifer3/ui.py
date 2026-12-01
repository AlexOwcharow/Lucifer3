import io
import json
from pathlib import Path

from PySide6.QtCore import QLockFile, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStyle,
    QStyleOptionButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from lucifer3.branding import app_icon
from lucifer3.canvas import BoxCanvas
from lucifer3.config import credentials, home
from lucifer3.export import card_images, escaped, export_deck
from lucifer3.jobs import JobManager
from lucifer3.storage import Store, atomic_bytes

STYLE = """
QWidget {background:#171a24;color:#e8eaf3;font-family:-apple-system;font-size:13px;}
QMainWindow {background:#171a24;}
QLabel#brand {font-size:23px;font-weight:750;color:#ff7085;}
QLabel#status {color:#9ba6c3;padding:5px 8px;background:#1d2130;border-radius:6px;}
QPushButton {background:#2a3043;border:1px solid #3b435b;border-radius:7px;padding:6px 10px;}
QPushButton:hover {background:#373f57;}
QPushButton:disabled {color:#62697e;background:#202534;}
QPushButton#primary {background:#df536b;color:white;border:0;font-weight:650;}
QPushButton#primary:hover {background:#ef647a;}
QPushButton#danger {color:#ff92a1;border-color:#703444;}
QComboBox,QLineEdit,QPlainTextEdit,QTextBrowser {background:#202534;border:1px solid #333c52;
border-radius:6px;padding:6px;selection-background-color:#594571;}
QComboBox {padding-right:26px;min-height:22px;combobox-popup:0;}
QComboBox::drop-down {width:24px;border:0;}
QComboBox::down-arrow {image:none;}
QComboBox QAbstractItemView {background:#202534;color:#e8eaf3;border:1px solid #66738f;
 selection-background-color:#594571;outline:0;padding:3px;}
QComboBox QAbstractItemView::item {min-height:28px;padding:4px 8px;}
QListWidget {background:#1d2130;border:1px solid #30374b;border-radius:8px;outline:none;}
QListWidget::item {padding:11px;border-bottom:1px solid #282e40;}
QListWidget::item:selected {background:#40354e;color:#fff;border-left:3px solid #ff7085;}
QTabWidget::pane {border:0;}
QTabBar::tab {background:#202534;color:#9fa8c0;padding:8px 18px;margin-right:5px;border-radius:6px;}
QTabBar::tab:selected {background:#3e3249;color:#ffd1d9;}
QSplitter::handle {background:#66738f;border:1px solid #8390ab;border-radius:3px;}
QSplitter::handle:hover {background:#ff7085;}
QScrollBar:vertical {background:#202534;width:14px;margin:0;}
QScrollBar:horizontal {background:#202534;height:14px;margin:0;}
QScrollBar::handle {background:#8390ab;border:2px solid #202534;border-radius:6px;min-width:26px;min-height:26px;}
QScrollBar::handle:hover {background:#ff7085;}
QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0;}
QScrollBar::add-page,QScrollBar::sub-page {background:none;}
QSlider::groove:horizontal {height:6px;background:#66738f;border-radius:3px;}
QSlider::handle:horizontal {width:18px;margin:-6px 0;background:#ff7085;border-radius:9px;}
QCheckBox {spacing:7px;padding:1px;}
QCheckBox::indicator {width:24px;height:24px;}
QCheckBox::indicator:unchecked {background:#202534;border:1px solid #8390ab;border-radius:4px;}
QCheckBox::indicator:unchecked:hover {border:1px solid #ff7085;}
QCheckBox::indicator:checked {image:none;background:#202534;border:1px solid #8390ab;border-radius:4px;}
QToolTip {color:#fff;background:#30374b;border:1px solid #555;}
"""


class CheckBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionButton()
        self.initStyleOption(option)
        rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self).adjusted(1, 1, -1, -1)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = "#ff7085" if self.underMouse() and self.isEnabled() else "#8390ab"
        painter.setPen(QPen(QColor(color if self.isEnabled() else "#62697e"), 1))
        painter.setBrush(QColor("#202534"))
        painter.drawRoundedRect(rect, 4, 4)
        if self.isChecked():
            painter.setPen(QPen(QColor("#ff92a1" if self.isEnabled() else "#62697e"), 2.5,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawLine(rect.left() + 5, rect.center().y(), rect.left() + 9, rect.bottom() - 6)
            painter.drawLine(rect.left() + 9, rect.bottom() - 6, rect.right() - 4, rect.top() + 6)


class ComboBox(QComboBox):
    """Keep popup labels readable even when the closed control is compact."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(12)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor("#b5bfd6" if self.isEnabled() else "#62697e"), 2))
        x, y = self.width() - 15, self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)

    def showPopup(self):
        width = max((self.fontMetrics().horizontalAdvance(self.itemText(i))
                     for i in range(self.count())), default=0) + 60
        self.view().setMinimumWidth(max(self.width(), width))
        super().showPopup()


def splitter(orientation=Qt.Orientation.Horizontal):
    widget = QSplitter(orientation)
    widget.setHandleWidth(8)
    widget.setChildrenCollapsible(False)
    return widget


def button(text, callback, primary=False, danger=False):
    widget = QPushButton(text)
    widget.clicked.connect(callback)
    if primary:
        widget.setObjectName("primary")
    if danger:
        widget.setObjectName("danger")
    return widget


def plain(height=100):
    widget = QPlainTextEdit()
    widget.setMaximumHeight(height)
    return widget


class MainWindow(QMainWindow):
    def __init__(self, base=None):
        super().__init__()
        self.base = Path(base) if base else home()
        self.base.mkdir(parents=True, exist_ok=True)
        self.lock = QLockFile(str(self.base / "workspace.lock"))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(0):
            raise RuntimeError("Lucifer 3 ist bereits geöffnet. Bitte das vorhandene Fenster verwenden.")
        self.store = None
        self.jobs = None
        self.loading = True
        self.current_image = None
        self.current_card = None
        self.slide_data = []
        self.image_data = []
        self.card_data = []
        self.last_signature = None
        self.setWindowTitle("Lucifer 3 · PDF → Anki")
        self.resize(1380, 900)
        self.setMinimumSize(1050, 700)
        self.setStyleSheet(STYLE)
        self.build_ui()
        self.build_shortcuts()
        self.load_projects()
        self.loading = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll_job)
        self.timer.start(250)

    def build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(12, 8, 12, 6)
        layout.setSpacing(6)
        header = QHBoxLayout()
        brand = QLabel("LUCIFER")
        brand.setObjectName("brand")
        header.addWidget(brand)
        data = io.BytesIO()
        app_icon().save(data, format="PNG")
        pixmap = QPixmap()
        pixmap.loadFromData(data.getvalue())
        self.setWindowIcon(QIcon(pixmap))
        self.brand_icon = QLabel()
        self.brand_icon.setPixmap(pixmap.scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        header.addWidget(self.brand_icon)
        header.addStretch()
        header.addWidget(button("Einstellungen", self.settings))
        header.addWidget(button("Projektordner", self.open_folder))
        layout.addLayout(header)
        toolbar = QHBoxLayout()
        self.project_combo = ComboBox()
        self.project_combo.setMinimumWidth(250)
        self.project_combo.currentIndexChanged.connect(self.project_changed)
        toolbar.addWidget(self.project_combo, 1)
        self.import_button = button("+ PDF importieren", self.import_pdf)
        toolbar.addWidget(self.import_button)
        self.resume_import_button = button("Import fortsetzen", lambda: self.start_job("import"))
        toolbar.addWidget(self.resume_import_button)
        self.generate_button = button("Generieren / Fortsetzen", self.generate_clicked, primary=True)
        toolbar.addWidget(self.generate_button)
        self.cancel_button = button("Abbrechen", self.cancel_job, danger=True)
        toolbar.addWidget(self.cancel_button)
        layout.addLayout(toolbar)
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self.tab_changed)
        self.build_images_tab()
        self.build_slides_tab()
        self.build_cards_tab()
        layout.addWidget(self.tabs, 1)
        self.status = QLabel("PDF importieren oder ein gespeichertes Projekt öffnen.")
        self.status.setWordWrap(True)
        self.status.setObjectName("status")
        layout.addWidget(self.status)

    def build_slides_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(5)
        hint = QLabel("2  ·  Quelle prüfen — Seite 1 ist standardmäßig ausgeschlossen, kann aber eingeschlossen werden.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        split = splitter()
        self.slides_list = QListWidget()
        self.slides_list.setMinimumWidth(240)
        self.slides_list.currentRowChanged.connect(self.slide_changed)
        split.addWidget(self.slides_list)
        detail = QWidget()
        col = QVBoxLayout(detail)
        col.setContentsMargins(6, 0, 0, 0)
        col.setSpacing(4)
        self.slide_reason = QLabel()
        self.slide_reason.setWordWrap(True)
        col.addWidget(self.slide_reason)
        self.skip_checkbox = CheckBox("Diese Folie für Text UND Image Occlusion ausschließen  [⌘E]")
        self.skip_checkbox.toggled.connect(self.skip_changed)
        col.addWidget(self.skip_checkbox)
        self.slide_complete = CheckBox("Folie fertig · vorhandene Karten behalten (ohne Neugeneration)")
        self.slide_complete.setToolTip("Aktivieren: beim Fortsetzen überspringen. Deaktivieren: für die nächste Generation vormerken.")
        self.slide_complete.toggled.connect(self.slide_complete_changed)
        col.addWidget(self.slide_complete)
        self.slide_canvas = BoxCanvas()
        col.addWidget(self.slide_canvas, 1)
        self.source_text = plain(150)
        self.source_text.setReadOnly(True)
        self.source_text.setPlaceholderText("Extrahierter Quelltext. Bildbasierte PDFs werden während der Generation visuell gelesen.")
        col.addWidget(self.source_text)
        split.addWidget(detail)
        split.setSizes([280, 1000])
        layout.addWidget(split, 1)
        self.tabs.addTab(tab, "2 · Folien")

    def build_images_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(5)
        top = QHBoxLayout()
        hint = QLabel("1  ·  Bilder für Image Occlusion wählen — Änderungen werden sofort gespeichert")
        top.addWidget(hint, 1)
        self.use_all_button = button("Alle verwenden  ⌘⇧A", self.use_all)
        top.addWidget(self.use_all_button)
        layout.addLayout(top)
        split = splitter()
        left = QWidget()
        lc = QVBoxLayout(left)
        lc.setContentsMargins(0, 0, 4, 0)
        lc.setSpacing(4)
        self.image_filter = ComboBox()
        self.image_filter.addItems(["Alle verfügbaren Bilder", "Nur ausgewählte Bilder", "Ganze Folie", "Extrahierte Bilder"])
        self.image_filter.currentIndexChanged.connect(self.image_filter_changed)
        lc.addWidget(self.image_filter)
        self.images_list = QListWidget()
        self.images_list.currentRowChanged.connect(self.image_changed)
        lc.addWidget(self.images_list, 1)
        nav = QHBoxLayout()
        nav.addWidget(button("← Vorheriges", lambda: self.navigate_image(-1)))
        nav.addWidget(button("Nächstes →", lambda: self.navigate_image(1)))
        lc.addLayout(nav)
        split.addWidget(left)
        middle = QWidget()
        mc = QVBoxLayout(middle)
        mc.setContentsMargins(4, 0, 4, 0)
        mc.setSpacing(4)
        self.image_selected = CheckBox("Für Image Occlusion verwenden  [Leertaste]")
        self.image_selected.toggled.connect(self.image_selection_changed)
        mc.addWidget(self.image_selected)
        controls = QHBoxLayout()
        self.grouping = ComboBox()
        for label, value in [("1 · Einzelne Elemente", "individual"), ("2 · Eine gemeinsame Box", "all"),
                             ("3 · Zusammengehörige Gruppen", "related"), ("4 · Eigene Vorgabe", "custom")]:
            self.grouping.addItem(label, value)
        self.grouping.currentIndexChanged.connect(self.grouping_changed)
        controls.addWidget(self.grouping, 1)
        self.reveal = ComboBox()
        self.reveal.addItem("Ein Ziel verdecken", "one")
        self.reveal.addItem("Alle verdecken, eines zeigen", "all")
        self.reveal.setCurrentIndex(1)
        self.reveal.currentIndexChanged.connect(self.reveal_changed)
        controls.addWidget(self.reveal, 1)
        mc.addLayout(controls)
        self.instruction = QLineEdit()
        self.instruction.setPlaceholderText("Eigene Gruppierung, z. B. jede Phase mit ihren Unterpunkten zusammen …")
        self.instruction.textEdited.connect(self.instruction_changed)
        mc.addWidget(self.instruction)
        self.image_canvas = BoxCanvas()
        self.image_canvas.changed.connect(self.boxes_changed)
        self.image_canvas.target_changed.connect(self.box_target_changed)
        mc.addWidget(self.image_canvas, 1)
        tools = QHBoxLayout()
        self.add_box_button = button("+ Box (⇧ziehen)", self.arm_draw)
        self.add_box_button.setToolTip("Neue Box zeichnen: Shift gedrückt halten und im Bild ziehen")
        tools.addWidget(self.add_box_button)
        self.delete_box_button = button("Box entfernen  [⌫]", self.delete_box)
        self.delete_box_button.setToolTip("Backspace: ausgewählte Box entfernen (mit Fokus auf dem Bild)")
        tools.addWidget(self.delete_box_button)
        tools.addWidget(button("Reset Zoom", self.image_canvas.fit))
        self.regenerate_button = button("Boxen neu vorschlagen", self.regenerate_boxes)
        tools.addWidget(self.regenerate_button)
        mc.addLayout(tools)
        self.image_hint = QLabel("Box verschieben: ziehen · Größe: Ecke rechts unten · Zoom: ⌘/Ctrl + Scrollen")
        self.image_hint.setWordWrap(True)
        mc.addWidget(self.image_hint)
        split.addWidget(middle)
        right = QWidget()
        rc = QVBoxLayout(right)
        rc.setContentsMargins(4, 0, 0, 0)
        rc.setSpacing(4)
        rc.addWidget(QLabel("Boxinhalt & eigenständiger Kontext"))
        self.box_combo = ComboBox()
        self.box_combo.currentIndexChanged.connect(self.box_combo_changed)
        rc.addWidget(self.box_combo)
        self.image_context = plain(80)
        self.image_context.setPlaceholderText("Konkretes System/Objekt, ohne Zielantwort zu verraten")
        self.image_context.textChanged.connect(self.context_changed)
        rc.addWidget(QLabel("Bildkontext"))
        rc.addWidget(self.image_context)
        self.box_answer = plain(120)
        self.box_evidence = plain(90)
        for label, editor, field in [("Antwort", self.box_answer, "answer"),
                                     ("Beleg im Bild", self.box_evidence, "evidence")]:
            rc.addWidget(QLabel(label))
            rc.addWidget(editor)
            editor.textChanged.connect(lambda f=field, e=editor: self.box_text_changed(f, e.toPlainText()))
        rc.addStretch()
        warning = QLabel("AI-Boxen sind Vorschläge. ‚Boxen neu vorschlagen‘ ersetzt nur dieses Bild und seine Bildkarten, nicht die Textkarten. Dabei können Dopplungen entstehen.")
        warning.setWordWrap(True)
        rc.addWidget(warning)
        split.addWidget(right)
        split.setSizes([210, 780, 260])
        layout.addWidget(split, 1)
        self.tabs.addTab(tab, "1 · Image Occlusion")

    def build_cards_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(5)
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("3  ·  Jede Karte mit der Quelle prüfen, bearbeiten und freigeben"), 1)
        self.card_filter = ComboBox()
        self.card_filter.addItems(["Alle Karten", "Noch zu prüfen", "Image Occlusion", "Textkarten"])
        self.card_filter.currentIndexChanged.connect(self.card_filter_changed)
        toolbar.addWidget(self.card_filter)
        self.export_button = button("Anki exportieren (.apkg)", self.export_clicked, primary=True)
        toolbar.addWidget(self.export_button)
        layout.addLayout(toolbar)
        self.card_search = QLineEdit()
        self.card_search.setPlaceholderText("Karten durchsuchen: Frage, Antwort, Bildbeschreibung und Quellenbeleg …")
        self.card_search.setClearButtonEnabled(True)
        self.card_search.textChanged.connect(lambda _: self.refresh_cards())
        layout.addWidget(self.card_search)
        split = splitter()
        split.setHandleWidth(4)
        split.setStyleSheet("QSplitter::handle {background:#333c52;border:0;border-radius:2px;} QSplitter::handle:hover {background:#59627a;}")
        self.cards_list = QListWidget()
        self.cards_list.currentRowChanged.connect(self.card_changed)
        split.addWidget(self.cards_list)
        right = QWidget()
        col = QVBoxLayout(right)
        col.setContentsMargins(6, 0, 0, 0)
        col.setSpacing(4)
        flags = QHBoxLayout()
        self.included = CheckBox("Im Deck enthalten")
        self.included.toggled.connect(lambda value: self.card_flag("included", value))
        flags.addWidget(self.included)
        self.approved = CheckBox("Geprüft & freigegeben  ⌘↵")
        self.approved.toggled.connect(lambda value: self.card_flag("approved", value))
        flags.addWidget(self.approved)
        self.show_answer = CheckBox("Antwortvorschau")
        self.show_answer.toggled.connect(self.preview_card)
        flags.addWidget(self.show_answer)
        col.addLayout(flags)
        self.card_status = QLabel()
        self.card_status.setWordWrap(True)
        col.addWidget(self.card_status)
        self.question_edit = QPlainTextEdit()
        self.answer_edit = QPlainTextEdit()
        self.question_edit.textChanged.connect(lambda: self.card_text_changed("question", self.question_edit.toPlainText()))
        self.answer_edit.textChanged.connect(lambda: self.card_text_changed("answer", self.answer_edit.toPlainText()))
        self.review_split = splitter(Qt.Orientation.Vertical)
        self.review_split.setHandleWidth(4)
        for label, editor in [("Frage · eigenständig, kein Cloze", self.question_edit),
                              ("Antwort · kompakt, nur PDF-Inhalt", self.answer_edit)]:
            panel = QWidget()
            panel.setMinimumHeight(32)
            panel_layout = QVBoxLayout(panel)
            panel_layout.setContentsMargins(0, 0, 0, 0)
            panel_layout.setSpacing(2)
            heading = QLabel(label)
            if editor is self.question_edit:
                self.question_heading = heading
            panel_layout.addWidget(heading)
            editor.setMinimumHeight(12)
            editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
            panel_layout.addWidget(editor, 1)
            self.review_split.addWidget(panel)
        self.preview = QTextBrowser()
        self.preview.setOpenExternalLinks(False)
        self.preview.setMinimumHeight(24)
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.review_split.addWidget(self.preview)
        self.review_split.setSizes([110, 140, 400])
        self.review_split.splitterMoved.connect(self.review_sizes_changed)
        col.addWidget(self.review_split, 1)
        self.evidence = QLabel()
        self.evidence.setWordWrap(True)
        self.evidence.setTextFormat(Qt.TextFormat.PlainText)
        self.evidence.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.evidence)
        buttons = QHBoxLayout()
        buttons.addWidget(button("Originalfolie ansehen", self.show_card_source))
        self.show_image_button = button("Zum Occlusion-Bild", self.show_card_image)
        buttons.addWidget(self.show_image_button)
        buttons.addWidget(button("← Vorherige Karte", lambda: self.navigate_card(-1)))
        buttons.addWidget(button("Nächste Karte →", lambda: self.navigate_card(1)))
        self.regenerate_slide_button = button("Neu generieren", self.regenerate_slide)
        self.regenerate_slide_button.setToolTip("Alle Karten der aktuellen Folie neu generieren")
        buttons.addWidget(self.regenerate_slide_button)
        col.addLayout(buttons)
        split.addWidget(right)
        split.setSizes([280, 1000])
        layout.addWidget(split, 1)
        self.tabs.addTab(tab, "3 · Kartenprüfung")

    def build_shortcuts(self):
        self.shortcuts = []
        for key, callback in [("Ctrl+O", self.import_pdf), ("Ctrl+Shift+A", self.use_all),
                              ("Ctrl+Return", self.approve_current), ("Ctrl+.", self.cancel_job),
                              ("Ctrl+E", self.toggle_current_slide), ("Ctrl+F", self.focus_card_search)]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)
        # Single-key commands operate only with list/canvas focus, never while typing.
        self.images_list.installEventFilter(self)
        self.image_canvas.installEventFilter(self)

    def eventFilter(self, watched, event):
        from PySide6.QtCore import QEvent
        if event.type() == QEvent.Type.KeyPress and self.tabs.currentIndex() == 0:
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                self.navigate_image(-1 if key == Qt.Key.Key_Left else 1)
                return True
            if not self.busy():
                if key == Qt.Key.Key_Space:
                    self.image_selected.toggle()
                    return True
                if Qt.Key.Key_1 <= key <= Qt.Key.Key_4:
                    self.grouping.setCurrentIndex(key - Qt.Key.Key_1)
                    return True
        return super().eventFilter(watched, event)

    def guarded(self, callback):
        try:
            result = callback()
            return True if result is None else result
        except Exception as exc:
            QMessageBox.warning(self, "Lucifer 3", str(exc))
            return None

    def busy(self):
        return self.jobs is not None and self.jobs.process is not None and self.jobs.process.is_alive()

    def load_projects(self, select=None):
        saved = self.base / "workspace.json"
        if not select and saved.exists():
            try:
                select = json.loads(saved.read_text()).get("active_project")
            except (ValueError, OSError):
                pass
        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        for database in sorted((self.base / "projects").glob("*/project.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True):
            store = Store(database.parent)
            self.project_combo.addItem(store.meta("name", database.parent.name), str(database.parent))
            store.close()
        index = self.project_combo.findData(str(select)) if select else 0
        self.project_combo.setCurrentIndex(max(0, index))
        self.project_combo.blockSignals(False)
        self.project_changed(self.project_combo.currentIndex())

    def project_changed(self, index):
        path = self.project_combo.itemData(index)
        if not path:
            self.update_enabled()
            return
        if self.busy():
            return
        if self.store:
            self.store.close()
        self.current_image = None
        self.current_card = None
        self.store = Store(Path(path))
        self.store.recover()
        self.jobs = JobManager(self.store)
        atomic_bytes(self.base / "workspace.json", json.dumps({"active_project": path}).encode())
        self.loading = True
        self.tabs.setCurrentIndex(self.store.meta("tab", 0))
        self.image_filter.setCurrentIndex(self.store.meta("image_filter", 0))
        self.card_filter.setCurrentIndex(self.store.meta("card_filter", 0))
        self.card_search.blockSignals(True)
        self.card_search.clear()
        self.card_search.blockSignals(False)
        self.review_split.setSizes(self.store.meta("review_sizes", [110, 140, 400]))
        self.loading = False
        self.refresh()

    def import_pdf(self):
        if self.busy():
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Vorlesungs-PDF wählen", "", "PDF (*.pdf)")
        if filename:
            created = self.guarded(lambda: Store.create(self.base, Path(filename)))
            if created:
                path = created.root
                created.close()
                self.load_projects(path)
                self.start_job("import")

    def start_job(self, kind, only_slides=None, image_id=None):
        if not self.store or self.busy():
            return
        selected_provider = self.store.meta("provider", credentials()["provider"])
        config = credentials(selected_provider)
        config["model"] = self.store.meta(f"model_{selected_provider}", config["model"])
        if image_id:
            config["image_id"] = image_id
        if kind != "import" and not config["api_key"]:
            key_name = {"sap": "LUCIFER_API_KEY", "openrouter": "OPENROUTER_API_KEY",
                        "anthropic": "ANTHROPIC_API_KEY"}[selected_provider]
            QMessageBox.information(self, "API-Schlüssel fehlt", f"Bitte {key_name} in Einstellungen → .env eintragen.")
            return
        if kind != "import" and not self.store.meta("import_complete", False):
            QMessageBox.information(self, "Import fortsetzen", "Die PDF muss zuerst vollständig importiert werden.")
            return
        if self.guarded(lambda: self.jobs.start(kind, config, only_slides)) is None and not self.busy():
            return
        self.status.setText("Import läuft …" if kind == "import" else
                            "Boxen werden vorgeschlagen · Textkarten bleiben unverändert · ⌘. bricht ab" if kind == "boxes" else
                            "Generierung läuft · bis zu fünf Folien parallel · ⌘. bricht ab")
        self.refresh()

    def generate_clicked(self):
        if not self.store or self.busy():
            return
        slides = self.store.rows("SELECT state FROM slides WHERE skipped=0")
        complete = sum(s["state"] == "complete" for s in slides)
        remaining = sum(s["state"] in ("pending", "failed") for s in slides)
        if not remaining:
            QMessageBox.information(self, "Keine offenen Folien", f"{complete}/{len(slides)} eingeschlossene Folien sind fertig. Es gibt nichts zu generieren.")
            return
        resumed = bool(self.store.rows("SELECT id FROM runs WHERE kind='generate' LIMIT 1"))
        action = "Generierung fortsetzen" if resumed or complete else "Generierung starten"
        selected = self.store.rows("""SELECT i.id FROM images i JOIN slides s ON s.id=i.slide_id
                                      WHERE i.selected=1 AND s.skipped=0 AND s.state IN ('pending','failed')""")
        answer = QMessageBox.question(self, action, f"{action}: {remaining} von {len(slides)} eingeschlossenen Folien werden jetzt generiert.\n"
                                      f"Bereits fertig: {complete} · Noch offen: {remaining}.\n"
                                      f"{len(selected)} Bilder dieser offenen Folien für Image Occlusion ausgewählt.\n"
                                      "Auswahl und Gruppierung sind fertig? Bis zu fünf Folien werden parallel an den gewählten Modellanbieter gesendet.\n"
                                      "Es entstehen API-Kosten. Fertige Folien werden nicht erneut generiert.")
        if answer == QMessageBox.StandardButton.Yes:
            self.start_job("generate")

    def cancel_job(self):
        if self.jobs and self.busy():
            self.guarded(self.jobs.cancel)
            self.status.setText("Abgebrochen · Fertige Ergebnisse bleiben erhalten · Fortsetzen nur auf deinen Wunsch")
            self.poll_job()
            self.refresh()

    def poll_job(self):
        if not self.jobs:
            return
        result = self.jobs.poll()
        if result and result["state"] != "running":
            self.refresh()
            failed = self.store.rows("SELECT id,error FROM slides WHERE state='failed'")
            if result["state"] == "failed":
                QMessageBox.warning(self, "Operation fehlgeschlagen", result["error"])
            elif failed:
                self.status.setText(f"{len(failed)} Folien mit Fehlern — Details unter Folien; andere Ergebnisse sind gespeichert.")
            elif result["kind"] == "import" and result["state"] == "complete":
                self.status.setText("PDF importiert · Bilder auswählen, Folien prüfen, danach generieren.")
            return
        if result:
            signature = tuple((s["id"], s["state"]) for s in self.store.rows("SELECT id,state FROM slides ORDER BY id"))
            if signature != self.last_signature:
                self.last_signature = signature
                self.refresh()

    def refresh(self):
        if not self.store:
            self.update_enabled()
            return
        self.loading = True
        self.slide_data = self.store.rows("SELECT * FROM slides ORDER BY id")
        self.slides_list.clear()
        for slide in self.slide_data:
            state = "ausgeschlossen" if slide["skipped"] else {"pending": "offen", "running": "läuft",
                    "complete": "fertig", "failed": "Fehler"}.get(slide["state"], slide["state"])
            self.slides_list.addItem(f"Seite {slide['id']} · {state}")
        saved_slide = self.store.meta("selected_slide", 2)
        self.slides_list.setCurrentRow(next((i for i, s in enumerate(self.slide_data) if s["id"] == saved_slide), 0))
        self.loading = False
        self.slide_changed(self.slides_list.currentRow())
        self.refresh_images()
        self.refresh_cards()
        self.update_enabled()
        self.update_status()

    def update_status(self):
        completed = sum(s["state"] == "complete" and not s["skipped"] for s in self.slide_data)
        relevant = sum(not s["skipped"] for s in self.slide_data)
        all_cards = self.store.cards()
        approved = sum(c["approved"] and c["included"] and not c["skipped"] for c in all_cards)
        excluded = sum(not c["included"] or c["skipped"] for c in all_cards)
        self.status.setText(f"Gespeichert ✓ · {completed}/{relevant} Folien fertig · {len(all_cards)} Karten · "
                            f"{approved} freigegeben · {excluded} erledigt (ausgeschlossen)"
                            + (" · Operation läuft …" if self.busy() else ""))

    def refresh_images(self):
        if not self.store:
            return
        previous = self.current_image["id"] if self.current_image else self.store.meta("selected_image")
        self.loading = True
        self.image_data = self.store.rows("""SELECT i.* FROM images i JOIN slides s ON s.id=i.slide_id
                                             WHERE s.skipped=0 ORDER BY i.slide_id,i.kind,i.id""")
        if self.image_filter.currentIndex() == 1:
            self.image_data = [i for i in self.image_data if i["selected"]]
        elif self.image_filter.currentIndex() == 2:
            self.image_data = [i for i in self.image_data if i["kind"] == "slide"]
        elif self.image_filter.currentIndex() == 3:
            self.image_data = [i for i in self.image_data if i["kind"] == "embedded"]
        self.images_list.clear()
        for image in self.image_data:
            kind = "Ganze Folie (auch Vektorgrafiken)" if image["kind"] == "slide" else image["id"]
            self.images_list.addItem(f"{'✓' if image['selected'] else '○'} Seite {image['slide_id']}\n{kind}")
        self.images_list.setCurrentRow(next((i for i, im in enumerate(self.image_data) if im["id"] == previous), 0))
        self.loading = False
        self.image_changed(self.images_list.currentRow())

    def refresh_cards(self):
        if not self.store:
            return
        previous = self.current_card["id"] if self.current_card else self.store.meta("selected_card")
        self.loading = True
        self.slide_data = self.store.rows("SELECT * FROM slides ORDER BY id")
        for index, slide in enumerate(self.slide_data):
            item = self.slides_list.item(index)
            if item:
                state = "ausgeschlossen" if slide["skipped"] else {"pending": "offen", "running": "läuft",
                        "complete": "fertig", "failed": "Fehler"}.get(slide["state"], slide["state"])
                item.setText(f"Seite {slide['id']} · {state}")
        index = self.slides_list.currentRow()
        if 0 <= index < len(self.slide_data):
            self.slide_complete.setChecked(self.slide_data[index]["state"] == "complete")
        self.card_data = self.store.cards()
        filt = self.card_filter.currentIndex()
        self.card_data = [c for c in self.card_data if (filt != 1 or (not c["approved"] and c["included"] and not c["skipped"]))
                          and (filt != 2 or c["kind"] == "occlusion") and (filt != 3 or c["kind"] == "text")]
        terms = self.card_search.text().casefold().split()
        self.card_data = [c for c in self.card_data if all(
            term in "\n".join(str(c.get(field) or "") for field in
                              ("answer", "context", "evidence", "slide_id") +
                              (("question",) if c["kind"] != "occlusion" else ())).casefold()
            for term in terms)]
        self.cards_list.clear()
        for card in self.card_data:
            self.cards_list.addItem(self.card_label(card))
        self.cards_list.setCurrentRow(next((i for i, c in enumerate(self.card_data) if c["id"] == previous), 0))
        self.loading = False
        self.card_changed(self.cards_list.currentRow())
        self.update_status()

    def card_label(self, card):
        marker = "✓" if card["approved"] else "○"
        state = "freigegeben" if card["approved"] else "noch zu prüfen"
        if not card["included"] or card["skipped"]:
            marker, state = "✓", "erledigt · ausgeschlossen"
        description = (card["context"] or "Image Occlusion") if card["kind"] == "occlusion" else card["question"]
        return f"{marker} Seite {card['slide_id']} · {'Bild' if card['kind']=='occlusion' else 'Text'} · {state}\n{description[:105]}"

    def update_enabled(self):
        exists, busy = self.store is not None, self.busy()
        for widget in (self.project_combo, self.import_button):
            widget.setEnabled(not busy)
        for widget in (self.generate_button, self.use_all_button,
                       self.image_selected, self.grouping, self.reveal, self.instruction,
                       self.regenerate_button, self.image_context, self.box_answer,
                       self.box_evidence, self.add_box_button, self.delete_box_button,
                       self.question_edit, self.answer_edit, self.included, self.approved,
                       self.regenerate_slide_button):
            widget.setEnabled(exists and not busy)
        self.export_button.setEnabled(exists)
        self.image_canvas.editable = exists and not busy
        self.cancel_button.setEnabled(busy)
        self.resume_import_button.setVisible(exists and not self.store.meta("import_complete", False))
        self.resume_import_button.setEnabled(exists and not busy)
        self.skip_checkbox.setEnabled(exists and not busy and bool(self.slide_data)
                                      and self.slides_list.currentRow() >= 0)
        self.slide_complete.setEnabled(self.skip_checkbox.isEnabled())
        self.approved.setEnabled(exists and not busy and self.current_card is not None
                                 and bool(self.current_card["included"]) and not self.current_card["skipped"])

    def tab_changed(self, index):
        if self.store and not self.loading:
            self.store.set_meta("tab", index)

    def review_sizes_changed(self, *_):
        if self.store and not self.loading:
            self.store.set_meta("review_sizes", self.review_split.sizes())

    def focus_card_search(self):
        if self.tabs.currentIndex() == 2:
            self.card_search.setFocus()
            self.card_search.selectAll()

    def toggle_current_slide(self):
        if self.tabs.currentIndex() == 1 and self.skip_checkbox.isEnabled():
            self.skip_checkbox.toggle()

    def slide_changed(self, index):
        if self.loading or not 0 <= index < len(self.slide_data):
            return
        slide = self.slide_data[index]
        self.store.set_meta("selected_slide", slide["id"])
        self.loading = True
        self.skip_checkbox.setChecked(bool(slide["skipped"]))
        self.slide_complete.setChecked(slide["state"] == "complete")
        self.source_text.setPlainText(slide["text"])
        self.slide_reason.setText(slide["error"] or slide["reason"] or "Fachinhalt · zur Generation vorgesehen")
        self.slide_canvas.load(self.store.root / slide["render"])
        self.loading = False
        self.update_enabled()

    def skip_changed(self, value):
        if self.loading or self.busy() or not self.store:
            return
        index = self.slides_list.currentRow()
        if 0 <= index < len(self.slide_data):
            self.guarded(lambda: self.store.skip_slide(self.slide_data[index]["id"], value))
            self.refresh()

    def slide_complete_changed(self, value):
        if self.loading or self.busy() or not self.store:
            return
        index = self.slides_list.currentRow()
        if 0 <= index < len(self.slide_data):
            self.guarded(lambda: self.store.set_slide_complete(self.slide_data[index]["id"], value))
            self.refresh()

    def image_filter_changed(self, index):
        if self.store and not self.loading:
            self.store.set_meta("image_filter", index)
            self.refresh_images()

    def image_changed(self, index):
        if self.loading:
            return
        self.current_image = self.image_data[index] if 0 <= index < len(self.image_data) else None
        self.loading = True
        image = self.current_image
        self.image_selected.setChecked(bool(image and image["selected"]))
        self.grouping.setCurrentIndex(self.grouping.findData(image["grouping"]) if image else 0)
        self.reveal.setCurrentIndex(self.reveal.findData(image["reveal"] if image else "all"))
        self.instruction.setText(image["instruction"] if image else "")
        self.image_context.setPlainText(image["context"] if image else "")
        self.image_canvas.load(self.store.root / image["path"] if image else None,
                               json.loads(image["boxes"]) if image else [], editable=not self.busy())
        self.loading = False
        if image:
            self.store.set_meta("selected_image", image["id"])
            saved_box = self.store.meta("selected_box", {})
            if saved_box.get("image") == image["id"]:
                self.image_canvas.selected = min(saved_box.get("index", 0), len(self.image_canvas.boxes) - 1)
        self.populate_boxes()
        self.box_target_changed(self.image_canvas.selected)

    def navigate_image(self, delta):
        count = self.images_list.count()
        if count:
            self.images_list.setCurrentRow((self.images_list.currentRow() + delta) % count)

    def image_selection_changed(self, selected):
        if self.loading or self.busy() or not self.current_image:
            return
        self.guarded(lambda: self.store.update_image(self.current_image["id"], selected=int(selected)))
        self.refresh_images()
        self.refresh_cards()
        self.update_enabled()

    def use_all(self):
        if not self.store or self.busy() or self.tabs.currentIndex() != 0:
            return
        if QMessageBox.question(self, "Alle verwenden", "Alle extrahierten Einzelbilder verwenden?\n"
                                "Wo keine Einzelbilder vorliegen, wird die ganze Folie verwendet.\n"
                                "Auch dekorative Bilder können enthalten sein: Auswahl bitte prüfen.") == QMessageBox.StandardButton.Yes:
            self.guarded(self.store.use_all)
            self.refresh()

    def grouping_changed(self, _):
        if not self.loading and not self.busy() and self.current_image:
            self.guarded(lambda: self.store.update_image(self.current_image["id"], grouping=self.grouping.currentData()))
            self.refresh_images()
            self.refresh_cards()

    def reveal_changed(self, _):
        if not self.loading and not self.busy() and self.current_image:
            self.guarded(lambda: self.store.update_image(self.current_image["id"], reveal=self.reveal.currentData()))
            self.current_image["reveal"] = self.reveal.currentData()
            self.refresh_cards()

    def instruction_changed(self, text):
        if not self.loading and not self.busy() and self.current_image:
            self.guarded(lambda: self.store.update_image(self.current_image["id"], instruction=text))
            self.current_image.update(instruction=text, boxes="[]")
            self.image_canvas.boxes = []
            self.image_canvas.selected = -1
            self.image_canvas.viewport().update()
            self.populate_boxes()
            self.refresh_cards()

    def context_changed(self):
        if not self.loading and not self.busy() and self.current_image:
            text = self.image_context.toPlainText()
            self.guarded(lambda: self.store.update_image(self.current_image["id"], context=text))
            self.current_image["context"] = text
            self.refresh_cards()

    def arm_draw(self):
        if self.current_image and not self.busy():
            self.image_canvas.drawing = True
            self.image_canvas.setFocus()

    def delete_box(self):
        self.image_canvas.delete_box()

    def populate_boxes(self):
        self.loading = True
        self.box_combo.clear()
        for index, box in enumerate(self.image_canvas.boxes):
            self.box_combo.addItem(f"Box {index + 1} · {box['answer'][:35] or 'Inhalt eintragen'}")
        self.box_combo.setCurrentIndex(self.image_canvas.selected)
        self.loading = False

    def boxes_changed(self, boxes):
        if self.current_image and not self.loading and not self.busy():
            self.guarded(lambda: self.store.update_image(self.current_image["id"], boxes=boxes))
            self.current_image["boxes"] = json.dumps(boxes)
            self.populate_boxes()
            self.refresh_cards()

    def box_combo_changed(self, index):
        if not self.loading:
            self.image_canvas.selected = index
            self.image_canvas.viewport().update()
            self.box_target_changed(index)

    def box_target_changed(self, index):
        if self.loading:
            return
        if self.current_image:
            self.store.set_meta("selected_box", {"image": self.current_image["id"], "index": index})
        self.loading = True
        self.box_combo.setCurrentIndex(index)
        box = self.image_canvas.boxes[index] if 0 <= index < len(self.image_canvas.boxes) else {}
        for field, editor in (("answer", self.box_answer), ("evidence", self.box_evidence)):
            editor.setPlainText(box.get(field, ""))
            editor.setEnabled(bool(box) and not self.busy())
        self.loading = False

    def box_text_changed(self, field, text):
        index = self.image_canvas.selected
        if not self.loading and not self.busy() and 0 <= index < len(self.image_canvas.boxes):
            self.image_canvas.boxes[index][field] = text
            self.boxes_changed(self.image_canvas.boxes)

    def regenerate_boxes(self):
        if not self.current_image or self.busy():
            return
        if not self.current_image["selected"]:
            QMessageBox.information(self, "Bild auswählen", "Bitte zuerst ‚Für Image Occlusion verwenden‘ aktivieren.")
            return
        if QMessageBox.question(self, "Boxen ersetzen", "Nur die Boxen und Bildkarten dieses Bildes neu vorschlagen?\n"
                                "Textkarten bleiben unverändert; Informationen können sich doppeln.\n"
                                "Andere Bilder behalten ihre Boxen. API-Kosten entstehen.") == QMessageBox.StandardButton.Yes:
            self.start_job("boxes", image_id=self.current_image["id"])

    def card_filter_changed(self, index):
        if self.store and not self.loading:
            self.store.set_meta("card_filter", index)
            self.refresh_cards()

    def card_changed(self, index):
        if self.loading:
            return
        self.current_card = self.card_data[index] if 0 <= index < len(self.card_data) else None
        card = self.current_card
        self.loading = True
        occlusion = bool(card and card["kind"] == "occlusion")
        self.question_heading.setText("Bildbeschreibung · bearbeiten im Occlusion-Menü" if occlusion else "Frage · eigenständig, kein Cloze")
        self.question_edit.setReadOnly(occlusion)
        self.question_edit.setPlainText((card["context"] if occlusion else card["question"]) if card else "")
        self.show_image_button.setVisible(occlusion)
        self.show_image_button.setEnabled(bool(occlusion and not card["skipped"]))
        self.answer_edit.setPlainText(card["answer"] if card else "")
        self.included.setChecked(bool(card and card["included"]))
        self.approved.setChecked(bool(card and card["approved"]))
        self.approved.setText("Erledigt · ausgeschlossen" if card and (not card["included"] or card["skipped"])
                              else "Geprüft & freigegeben  ⌘↵")
        self.evidence.setText(f"Quelle: Seite {card['slide_id']} · {card['evidence']}" if card else "")
        self.card_status.setText("Folie offen/geändert · vorhandene Karten bleiben prüf- und exportierbar.\n"
                                 "Unter Folien als fertig markieren, um sie ohne Neugeneration zu behalten."
                                 if card and card["slide_state"] != "complete" else "")
        self.card_status.setVisible(bool(self.card_status.text()))
        self.loading = False
        if card:
            self.store.set_meta("selected_card", card["id"])
        self.preview_card()
        self.update_enabled()

    def card_text_changed(self, field, text):
        if self.loading or self.busy() or not self.current_card:
            return
        if field == "question" and self.current_card["kind"] == "occlusion":
            return
        self.guarded(lambda: self.store.edit_card(self.current_card["id"], **{field: text}))
        self.current_card[field] = text
        self.current_card["approved"] = 0
        self.loading = True
        self.approved.setChecked(False)
        self.loading = False
        self.cards_list.currentItem().setText(self.card_label(self.current_card))
        self.preview_card()
        self.update_status()

    def card_flag(self, field, value):
        if self.loading or self.busy() or not self.current_card:
            return
        if self.guarded(lambda: self.store.edit_card(self.current_card["id"], **{field: int(value)})) is None:
            self.refresh_cards()
            return
        self.current_card[field] = int(value)
        self.cards_list.currentItem().setText(self.card_label(self.current_card))
        self.update_status()
        if field == "included":
            row = self.cards_list.currentRow()
            self.refresh_cards()
            if self.card_filter.currentIndex() == 1:
                self.cards_list.setCurrentRow(min(row, self.cards_list.count() - 1))
            return
        if field == "approved" and value:
            row = self.cards_list.currentRow()
            if self.card_filter.currentIndex() == 1:
                self.refresh_cards()
                self.cards_list.setCurrentRow(min(row, self.cards_list.count() - 1))
            elif row + 1 < self.cards_list.count():
                self.cards_list.setCurrentRow(row + 1)

    def approve_current(self):
        if self.tabs.currentIndex() == 2 and self.approved.isEnabled() and self.current_card:
            if self.approved.isChecked():
                row = self.cards_list.currentRow()
                if row + 1 < self.cards_list.count():
                    self.cards_list.setCurrentRow(row + 1)
            else:
                self.approved.setChecked(True)

    def navigate_card(self, delta):
        count = self.cards_list.count()
        if count:
            self.cards_list.setCurrentRow((self.cards_list.currentRow() + delta) % count)

    def preview_card(self, *_):
        card = self.current_card
        if not card:
            self.preview.setHtml("<p>Keine Karten für diese Suche oder diesen Filter.</p>" if self.card_search.text() or self.card_filter.currentIndex()
                                 else "<p>Nach der Generation erscheinen hier deine Karten.</p>")
            return
        try:
            front, back = card_images(self.store, card)
        except Exception as exc:
            self.preview.setPlainText(str(exc))
            return
        answer = self.show_answer.isChecked()
        image = back if answer else front
        question = card["context"] if card["kind"] == "occlusion" else card["question"]
        content = f'<div style="font-size:19px;color:#e8eaf3"><b>{escaped(question)}</b>'
        if image:
            from PIL import Image
            with Image.open(image) as im:
                width = min(im.width, max(200, self.preview.viewport().width() - 50))
            content += f'<p><img src="{QUrl.fromLocalFile(str(image)).toString()}" width="{width}"></p>'
        if answer:
            content += "<hr>" + escaped(card["answer"])
        self.preview.setHtml(content + "</div>")

    def show_card_source(self):
        if self.current_card:
            sid = self.current_card["slide_id"]
            self.tabs.setCurrentIndex(1)
            self.slides_list.setCurrentRow(next(i for i, s in enumerate(self.slide_data) if s["id"] == sid))

    def show_card_image(self):
        if not self.current_card or self.current_card["kind"] != "occlusion":
            return
        image_id, target = self.current_card["image_id"], self.current_card["target"]
        self.image_filter.setCurrentIndex(0)
        self.refresh_images()
        row = next((i for i, image in enumerate(self.image_data) if image["id"] == image_id), None)
        if row is None:
            QMessageBox.information(self, "Bild nicht verfügbar", "Das Bild gehört zu einer ausgeschlossenen Folie.")
            return
        self.tabs.setCurrentIndex(0)
        self.images_list.setCurrentRow(row)
        self.image_canvas.selected = target if target is not None and 0 <= target < len(self.image_canvas.boxes) else -1
        self.box_target_changed(self.image_canvas.selected)
        self.image_canvas.viewport().update()

    def regenerate_slide(self):
        if not self.current_card or self.busy():
            return
        sid = self.current_card["slide_id"]
        if QMessageBox.question(self, "Folie neu generieren", "Die Karten dieser Folie werden nach erfolgreicher Generation ersetzt.\n"
                                "Andere Folien bleiben erhalten. API-Kosten entstehen.") == QMessageBox.StandardButton.Yes:
            with self.store.transaction("regenerate-slide", sid):
                self.store.invalidate_slide(sid)
            self.start_job("generate", [sid])

    def export_clicked(self):
        if not self.store:
            return
        cards = [c for c in self.store.cards() if c["included"] and not c["skipped"]]
        unreviewed = sum(not c["approved"] for c in cards)
        if unreviewed and QMessageBox.question(
                self, "Ungeprüfte Karten exportieren?",
                f"{unreviewed} von {len(cards)} eingeschlossenen Karten sind noch nicht geprüft/freigegeben.\n"
                f"Trotzdem alle {len(cards)} Karten exportieren?\n"
                "Ausgeschlossene Karten und Folien werden nicht exportiert.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        filename, _ = QFileDialog.getSaveFileName(self, "Anki-Deck speichern", self.store.meta("name") + ".apkg", "Anki-Deck (*.apkg)")
        if filename:
            path = Path(filename)
            if path.suffix.lower() != ".apkg":
                path = path.with_suffix(".apkg")
            count = self.guarded(lambda: export_deck(self.store, path))
            if count:
                self.status.setText(f"{count} Karten exportiert → {path}")

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.root if self.store else self.base)))

    def settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Einstellungen · lokal gespeichert")
        dialog.setMinimumWidth(640)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        provider = ComboBox()
        for label, value in [("SAP-Proxy · Responses API", "sap"), ("OpenRouter", "openrouter"),
                             ("Anthropic direkt (optional)", "anthropic")]:
            provider.addItem(label, value)
        initial = self.store.meta("provider", credentials()["provider"]) if self.store else credentials()["provider"]
        provider.setCurrentIndex(provider.findData(initial))
        form.addRow("Modellanbieter", provider)
        model_values = {kind: self.store.meta(f"model_{kind}", credentials(kind)["model"])
                        if self.store else credentials(kind)["model"] for kind in ("sap", "openrouter", "anthropic")}
        model = QLineEdit(model_values[initial])
        previous = [initial]
        def provider_changed(_):
            model_values[previous[0]] = model.text().strip()
            previous[0] = provider.currentData()
            model.setText(model_values[previous[0]])
        provider.currentIndexChanged.connect(provider_changed)
        form.addRow("Modell (pro Anbieter)", model)
        granularity = ComboBox()
        for label, value in [("Ausgewogen (empfohlen)", "balanced"), ("Kompakt / stärker bündeln", "compact"),
                             ("Detaillierter, nicht atomar", "detailed")]:
            granularity.addItem(label, value)
        if self.store:
            granularity.setCurrentIndex(granularity.findData(self.store.meta("granularity", "balanced")))
        form.addRow("Kartengranularität", granularity)
        name = QLineEdit(self.store.meta("name", "") if self.store else "")
        form.addRow("Deckname", name)
        layout.addLayout(form)
        env_path = home() / ".env"
        info = QLabel(f"Desktop-Konfiguration: {env_path}")
        info.setWordWrap(True)
        layout.addWidget(info)
        def open_env():
            if not env_path.exists():
                atomic_bytes(env_path, b"LUCIFER_PROVIDER=sap\nLUCIFER_BASE_URL=https://YOUR-SAP-PROXY/openai/v1\n"
                             b"LUCIFER_API_KEY=\nLUCIFER_MODEL=gpt-6-luna\nLUCIFER_TIMEOUT_SECONDS=180\n"
                             b"LUCIFER_MAX_RETRIES=2\nOPENROUTER_API_KEY=\nOPENROUTER_MODEL=openai/gpt-6-luna\n"
                             b"ANTHROPIC_API_KEY=\nANTHROPIC_MODEL=claude-opus-4-6\n")
                env_path.chmod(0o600)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(env_path)))
        layout.addWidget(button(".env öffnen / anlegen", open_env))
        note = QLabel("Modell/Detailgrad wirken auf noch nicht fertige Folien. Fertige Folien bleiben erhalten; gezielt neu generieren, wenn gewünscht.")
        note.setWordWrap(True)
        layout.addWidget(note)
        def save():
            if self.store and not self.busy():
                if not model.text().strip() or not name.text().strip():
                    QMessageBox.warning(dialog, "Einstellungen", "Modell und Deckname dürfen nicht leer sein.")
                    return
                model_values[provider.currentData()] = model.text().strip()
                self.store.set_meta("provider", provider.currentData())
                for kind, value in model_values.items():
                    self.store.set_meta(f"model_{kind}", value)
                self.store.set_meta("granularity", granularity.currentData())
                self.store.set_meta("name", name.text().strip())
                self.project_combo.setItemText(self.project_combo.currentIndex(), name.text().strip())
            dialog.accept()
        save_button = button("Speichern", save, primary=True)
        save_button.setEnabled(not self.busy())
        layout.addWidget(save_button)
        dialog.exec()

    def closeEvent(self, event):
        if self.busy():
            self.jobs.cancel()
            self.jobs.poll()
        if self.store:
            self.store.set_meta("tab", self.tabs.currentIndex())
            self.store.close()
            self.store = None
        self.lock.unlock()
        event.accept()
