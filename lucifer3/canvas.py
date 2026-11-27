import copy

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView


class BoxCanvas(QGraphicsView):
    """Normalized rectangles, with move/resize/draw operations saved on release."""
    changed = Signal(list)
    target_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QColor("#11141d"))
        self.boxes = []
        self.selected = -1
        self.image_width = self.image_height = 1
        self.editable = False
        self.drag = None
        self.drawing = False

    def load(self, path, boxes=None, editable=False):
        self.scene().clear()
        self.boxes = copy.deepcopy(boxes or [])
        self.selected = 0 if self.boxes else -1
        self.editable = editable
        self.drag = None
        pix = QPixmap(str(path)) if path else QPixmap()
        if not pix.isNull():
            self.image_width, self.image_height = pix.width(), pix.height()
            self.scene().addPixmap(pix)
            self.scene().setSceneRect(QRectF(0, 0, pix.width(), pix.height()))
        else:
            self.image_width = self.image_height = 1
            self.scene().setSceneRect(QRectF(0, 0, 1, 1))
        self.fit()
        self.viewport().update()

    def fit(self):
        self.resetTransform()
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def box_rect(self, box):
        return QRectF(box["x"] * self.image_width, box["y"] * self.image_height,
                      box["w"] * self.image_width, box["h"] * self.image_height)

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        scale = max(self.transform().m11(), 0.01)
        for index, box in enumerate(self.boxes):
            r = self.box_rect(box)
            active = index == self.selected
            color = QColor("#ff677a" if active else "#7c9fff")
            painter.setPen(QPen(color, 2 / scale))
            painter.setBrush(QColor(255, 90, 110, 70) if active else QColor(124, 159, 255, 45))
            painter.drawRect(r)
            painter.setBrush(color)
            if active:
                size = 8 / scale
                painter.drawRect(QRectF(r.right() - size / 2, r.bottom() - size / 2, size, size))
            font = painter.font()
            font.setPixelSize(max(12, round(14 / scale)))
            painter.setFont(font)
            painter.drawText(r.topLeft() + QPointF(3 / scale, -4 / scale), str(index + 1))

    def normalized(self, pos):
        scene_pos = self.mapToScene(pos)
        return QPointF(min(1, max(0, scene_pos.x() / self.image_width)),
                       min(1, max(0, scene_pos.y() / self.image_height)))

    def mousePressEvent(self, event):
        if not self.editable or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        p = self.normalized(event.position().toPoint())
        hit = -1
        near = False
        if not self.drawing and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # Test the active corner in viewport pixels BEFORE box containment:
            # the full handle hitbox extends outside the rectangle at every zoom.
            if 0 <= self.selected < len(self.boxes):
                edge = self.mapFromScene(self.box_rect(self.boxes[self.selected]).bottomRight())
                delta = event.position() - QPointF(edge)
                if abs(delta.x()) <= 18 and abs(delta.y()) <= 18:
                    hit, near = self.selected, True
            for index in reversed(range(len(self.boxes))):
                if hit >= 0:
                    break
                b = self.boxes[index]
                if b["x"] <= p.x() <= b["x"] + b["w"] and b["y"] <= p.y() <= b["y"] + b["h"]:
                    hit = index
                    break
        if hit >= 0:
            self.selected = hit
            b = copy.deepcopy(self.boxes[hit])
            scene_p = self.mapToScene(event.position().toPoint())
            edge = self.box_rect(b).bottomRight()
            near = near or (abs(scene_p.x() - edge.x()) * self.transform().m11() <= 18 and
                            abs(scene_p.y() - edge.y()) * self.transform().m11() <= 18)
            self.drag = ("resize" if near else "move", p, b)
        else:
            self.boxes.append({"x": p.x(), "y": p.y(), "w": 0.01, "h": 0.01,
                               "question": "", "answer": "", "evidence": ""})
            self.selected = len(self.boxes) - 1
            self.drag = ("draw", p, None)
        self.target_changed.emit(self.selected)
        self.viewport().update()

    def mouseMoveEvent(self, event):
        if not self.drag:
            return super().mouseMoveEvent(event)
        mode, start, old = self.drag
        p = self.normalized(event.position().toPoint())
        box = self.boxes[self.selected]
        if mode == "draw":
            box.update(x=min(start.x(), p.x()), y=min(start.y(), p.y()),
                       w=abs(p.x() - start.x()), h=abs(p.y() - start.y()))
        elif mode == "move":
            box.update(x=min(1 - old["w"], max(0, old["x"] + p.x() - start.x())),
                       y=min(1 - old["h"], max(0, old["y"] + p.y() - start.y())))
        else:
            box.update(w=max(0.005, min(1 - box["x"], p.x() - box["x"])),
                       h=max(0.005, min(1 - box["y"], p.y() - box["y"])))
        self.viewport().update()

    def mouseReleaseEvent(self, event):
        if self.drag:
            if self.boxes[self.selected]["w"] < 0.003 or self.boxes[self.selected]["h"] < 0.003:
                self.boxes.pop(self.selected)
                self.selected = min(self.selected, len(self.boxes) - 1)
            self.drag = None
            self.drawing = False
            self.changed.emit(copy.deepcopy(self.boxes))
            self.target_changed.emit(self.selected)
            self.viewport().update()
        else:
            super().mouseReleaseEvent(event)

    def delete_box(self):
        if self.editable and self.selected >= 0:
            self.boxes.pop(self.selected)
            self.selected = min(self.selected, len(self.boxes) - 1)
            self.changed.emit(copy.deepcopy(self.boxes))
            self.target_changed.emit(self.selected)
            self.viewport().update()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_box()
        elif event.key() == Qt.Key.Key_Escape:
            self.drawing = False
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier):
            factor = 1.15 if event.angleDelta().y() > 0 else 1 / 1.15
            if 0.05 < self.transform().m11() * factor < 8:
                self.scale(factor, factor)
            event.accept()
        else:
            super().wheelEvent(event)
