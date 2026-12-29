import os, sys, tempfile, math
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "xcb"
from PyQt5.QtCore import *
from PyQt5.QtGui import *
from PyQt5.QtWidgets import *
import cv2, numpy as np

os.environ.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)
ROOT = Path(__file__).resolve().parent


def shift(a, b):
    """Estimate downwards scroll, ignoring fixed page headers and footers."""
    h, w = a.shape
    band = max(12, h // 12)
    votes = []
    for y in range(h // 10, h * 8 // 10, band):
        patch = b[y : y + band, w // 10 : w * 9 // 10]
        if patch.std() < 6:
            continue
        scores = cv2.matchTemplate(
            a[y:, w // 10 : w * 9 // 10], patch, cv2.TM_CCOEFF_NORMED
        ).ravel()
        d = int(scores.argmax())
        if scores[d] > 0.87 and d > 2 and d < h * 0.75 and scores[0] < 0.96:
            votes.append(d)
    for d in votes:
        if sum(abs(x - d) <= 1 for x in votes) >= 2:
            return d
    return 0


def gray(im):
    g = im.convertToFormat(QImage.Format_Grayscale8)
    p = g.bits()
    p.setsize(g.sizeInBytes())
    return (
        np.frombuffer(p, np.uint8)
        .reshape(g.height(), g.bytesPerLine())[:, : g.width()]
        .copy()
    )


class Pin(QLabel):
    def __init__(self, im):
        super().__init__(
            None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.pic = QPixmap.fromImage(im)
        self.zoom = min(1, 900 / im.width(), 700 / im.height())
        self.draw()
        self.setToolTip("拖动移动 · 滚轮缩放 · 双击关闭 · 右键复制或关闭")
        self.move(QCursor.pos())
        self.show()

    def draw(self):
        self.setPixmap(
            self.pic.scaledToWidth(
                max(1, int(self.pic.width() * self.zoom)), Qt.SmoothTransformation
            )
        )
        self.adjustSize()

    def wheelEvent(self, e):
        self.zoom = min(
            4, max(0.03, self.zoom * (1.12 if e.angleDelta().y() > 0 else 1 / 1.12))
        )
        self.draw()

    def mousePressEvent(self, e):
        self.offset = e.globalPos() - self.pos()
        if e.button() == Qt.RightButton:
            m = QMenu(self)
            m.addAction(
                "复制原图", lambda: QApplication.clipboard().setPixmap(self.pic)
            )
            m.addAction("关闭贴图", self.close)
            m.exec_(e.globalPos())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self.offset)

    def mouseDoubleClickEvent(self, e):
        self.close()


class InlineText(QPlainTextEdit):
    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and e.key() in (
            Qt.Key_Return,
            Qt.Key_Enter,
            Qt.Key_Escape,
            Qt.Key_Z,
            Qt.Key_Y,
        ):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.parent().commit(True)
        elif (
            e.key() in (Qt.Key_Return, Qt.Key_Enter)
            and not e.modifiers() & Qt.ShiftModifier
        ):
            self.parent().commit()
        else:
            super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if self.parent().editor is self:
            self.parent().commit()


class Canvas(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.image = QImage()
        self.base = QImage()
        self.labels = []
        self.editor = None
        self.start = None
        self.mode = "画笔"
        self.color = QColor("#fa453b")
        self.setMouseTracking(True)
        self.hover = None
        self.drag = None
        self.setCursor(Qt.CrossCursor)

    def diameter(self):
        n = self.win.sizebox.value()
        return max(8, n * 4) if self.mode == "橡皮擦" else n

    def feedback(self):
        brush = self.mode in ("画笔", "橡皮擦")
        self.win.tipSize.setText(f"直径 {self.diameter()} px" if brush else "")
        if self.image.isNull() or self.hover is None:
            cursor = Qt.CrossCursor
        elif brush:
            cursor = Qt.BlankCursor
        elif self.mode == "文字":
            cursor = (
                Qt.ClosedHandCursor
                if self.drag
                else (
                    Qt.OpenHandCursor
                    if self.hit(self.hover) is not None
                    else Qt.IBeamCursor
                )
            )
        else:
            cursor = Qt.CrossCursor
        self.setCursor(cursor)
        self.update()

    def leaveEvent(self, e):
        self.hover = None
        self.feedback()

    def enterEvent(self, e):
        self.hover = self.mapFromGlobal(QCursor.pos())
        self.feedback()

    def set_tool(self, mode):
        self.commit()
        self.mode = mode
        self.feedback()
        if mode == "文字":
            self.win.statusBar().showMessage(
                "单击输入或编辑文字  ·  按住已有文字拖动移位"
            )

    def hit(self, pos):
        pt = self.to_image(pos)
        return next(
            (
                i
                for i in reversed(range(len(self.labels)))
                if self.bounds(self.labels[i]).contains(pt)
            ),
            None,
        )

    def move_label(self, pos):
        idx, origin = self.drag
        pt, t, f, c = self.labels[idx]
        size = self.bounds(self.labels[idx]).size()
        target = pt + self.to_image(pos) - self.to_image(origin)
        target.setX(max(0, min(self.image.width() - size.width(), target.x())))
        target.setY(max(0, min(self.image.height() - size.height(), target.y())))
        return target, t, f, c

    def snapshot(self):
        return QImage(self.image), QImage(self.base), self.labels[:]

    def draw_labels(self, p, labels):
        for pt, text, font, color in labels:
            p.setFont(font)
            p.setPen(color)
            fm = p.fontMetrics()
            for i, line in enumerate(text.split("\n")):
                p.drawText(pt + QPoint(0, fm.ascent() + i * fm.height()), line)

    def output(self):
        self.commit()
        out = QImage(self.image)
        if self.labels:
            p = QPainter(out)
            self.draw_labels(p, self.labels)
            p.end()
        return out

    def bounds(self, label):
        pt, text, font, _ = label
        fm = QFontMetrics(font)
        lines = text.split("\n")
        return QRect(
            pt,
            QSize(
                max(fm.horizontalAdvance(line) for line in lines),
                fm.height() * len(lines),
            ),
        )

    def edit_text(self, pt):
        idx = next(
            (
                i
                for i in reversed(range(len(self.labels)))
                if self.bounds(self.labels[i]).contains(pt)
            ),
            None,
        )
        font = QFont(self.font())
        font.setPixelSize(16 + 3 * self.win.sizebox.value())
        text, color = "", self.color
        if idx is not None:
            pt, text, font, color = self.labels[idx]
        self.editing = idx, pt, font, color
        box = self.editor = InlineText(self)
        box.setLineWrapMode(QPlainTextEdit.NoWrap)
        box.document().setDocumentMargin(3)
        z = self.width() / self.image.width()
        f = QFont(font)
        f.setPixelSize(max(12, round(font.pixelSize() * z)))
        box.setFont(f)
        box.setStyleSheet(
            f"QPlainTextEdit{{border:1px solid #008879;background:rgba(255,255,255,225);color:{color.name()};}}"
        )
        box.setPlaceholderText("输入文字")
        box.setPlainText(text)

        def resize_box():
            fm = box.fontMetrics()
            lines = box.toPlainText().split("\n")
            w = min(
                self.width(), max(165, max(fm.horizontalAdvance(l) for l in lines) + 45)
            )
            h = min(self.height(), fm.height() * len(lines) + 22)
            box.setGeometry(
                max(0, min(round(pt.x() * z) - 4, self.width() - w)),
                max(0, min(round(pt.y() * z) - 4, self.height() - h)),
                w,
                h,
            )

        box.textChanged.connect(resize_box)
        resize_box()
        box.show()
        box.setFocus()
        box.moveCursor(QTextCursor.End)
        self.win.statusBar().showMessage(
            "回车完成  ·  Shift+回车换行  ·  Esc 取消  ·  文字工具点选已有文字可修改"
        )
        self.update()

    def commit(self, cancel=False):
        box = self.editor
        if box is None:
            return
        self.editor = None
        idx, pt, font, color = self.editing
        text = box.toPlainText()
        box.hide()
        box.deleteLater()
        if not cancel and text != (self.labels[idx][1] if idx is not None else ""):
            self.win.remember()
            if idx is not None:
                self.labels.pop(idx)
            if text.strip():
                self.labels.insert(
                    len(self.labels) if idx is None else idx, (pt, text, font, color)
                )
        self.win.statusBar().showMessage("文字工具点选已有文字可修改  ·  回车复制图片")
        self.update()

    def erase(self):
        path = QPainterPath()
        radius = self.diameter() / 2
        path.addEllipse(QPointF(self.end), radius, radius)
        if self.start != self.end:
            line = QPainterPath(QPointF(self.start))
            line.lineTo(QPointF(self.end))
            stroke = QPainterPathStroker()
            stroke.setWidth(radius * 2)
            path = path.united(stroke.createStroke(line))
        self.labels = [
            l for l in self.labels if not path.intersects(QRectF(self.bounds(l)))
        ]
        p = QPainter(self.image)
        p.setClipPath(path)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.drawImage(0, 0, self.base)
        p.end()

    def paintEvent(self, e):
        p = QPainter(self)
        if self.image.isNull():
            p.setPen(QColor("#64748b"))
            p.drawText(
                self.rect(),
                Qt.AlignCenter,
                "LinPin     /     Ctrl + 1 截图，或按 Ctrl + E 编辑图片",
            )
            return
        p.drawImage(self.rect(), self.image)
        if self.labels and not self.win.selecting:
            p.save()
            p.scale(
                self.width() / self.image.width(), self.height() / self.image.height()
            )
            self.draw_labels(
                p,
                [
                    self.move_label(self.hover)
                    if self.drag
                    and self.hover is not None
                    and self.drag[0] == i
                    and self.moving
                    else l
                    for i, l in enumerate(self.labels)
                    if self.editor is None or i != self.editing[0]
                ],
            )
            p.restore()
        if self.start is not None and self.mode not in ("画笔", "橡皮擦"):
            p.scale(
                self.width() / self.image.width(), self.height() / self.image.height()
            )
            self.mark(p, True)

        if self.hover is not None and self.mode in ("画笔", "橡皮擦"):
            p.setRenderHint(QPainter.Antialiasing)
            r = self.diameter() * self.width() / self.image.width() / 2
            center = QPointF(self.hover) + QPointF(0.5, 0.5)
            for color, width in [("#45370a", 3), ("#ffdf00", 1.5)]:
                p.setPen(QPen(QColor(color), width))
                p.drawEllipse(center, r, r)

    def point(self, e):
        return self.to_image(e.pos())

    def to_image(self, pos):
        return QPoint(
            min(
                self.image.width() - 1,
                max(0, int(pos.x() * self.image.width() / self.width())),
            ),
            min(
                self.image.height() - 1,
                max(0, int(pos.y() * self.image.height() / self.height())),
            ),
        )

    def mousePressEvent(self, e):
        if self.image.isNull() or e.button() != Qt.LeftButton:
            return
        self.commit()
        self.start = self.end = self.point(e)
        if self.mode == "文字":
            self.start = None
            idx = self.hit(e.pos())
            if idx is None:
                self.edit_text(self.end)
            else:
                self.drag = (idx, e.pos())
                self.moving = False
                self.hover = e.pos()
                self.feedback()
        elif self.mode in ("画笔", "橡皮擦"):
            self.win.remember()

    def mouseMoveEvent(self, e):
        self.hover = e.pos()
        if self.drag:
            self.moving |= (
                e.pos() - self.drag[1]
            ).manhattanLength() >= QApplication.startDragDistance()
        self.feedback()
        if self.start is None:
            return
        self.end = self.point(e)
        if self.mode == "橡皮擦":
            self.erase()
            self.start = self.end
        elif self.mode == "画笔":
            p = QPainter(self.image)
            self.mark(p, False)
            p.end()
            self.start = self.end
        self.update()

    def mark(self, p, preview):
        a, b = self.start, self.end
        r = QRect(a, b).normalized()
        n = self.win.sizebox.value()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(self.color, n, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if self.mode == "矩形":
            p.drawRect(r)
        elif self.mode == "圆形":
            p.drawEllipse(r)
        elif self.mode in ("马赛克", "裁剪", "滚动选区"):
            if preview:
                p.setPen(QPen(QColor("#00a99d"), 2, Qt.DashLine))
                p.setBrush(QColor(0, 180, 165, 50))
                p.drawRect(r)
        else:
            p.drawLine(a, b)
            if self.mode == "箭头":
                angle = math.atan2(a.y() - b.y(), a.x() - b.x())
                for x in (angle - 0.48, angle + 0.48):
                    p.drawLine(
                        b,
                        b
                        + QPoint(
                            int((10 + n * 2) * math.cos(x)),
                            int((10 + n * 2) * math.sin(x)),
                        ),
                    )

    def mouseReleaseEvent(self, e):
        if self.drag:
            idx, origin = self.drag
            moving = (
                self.moving
                or (e.pos() - origin).manhattanLength()
                >= QApplication.startDragDistance()
            )
            label = self.move_label(e.pos())
            self.drag = None
            if moving:
                if label != self.labels[idx]:
                    self.win.remember()
                    self.labels[idx] = label
            else:
                self.edit_text(self.to_image(origin))
            self.feedback()
            return
        if self.start is None:
            return
        self.end = self.point(e)
        r = QRect(self.start, self.end).normalized().intersected(self.image.rect())
        if self.mode == "滚动选区":
            self.start = None
            self.win.begin(r)
            return
        if self.mode not in ("画笔", "橡皮擦"):
            self.win.remember()
        if self.mode == "橡皮擦":
            self.erase()
        elif self.mode == "裁剪":
            self.base = self.base.copy(r)
            self.labels = [
                (pt - r.topLeft(), t, f, c)
                for pt, t, f, c in self.labels
                if self.bounds((pt, t, f, c)).intersects(r)
            ]
            self.image = self.image.copy(r)
            self.win.fit()
        elif self.mode == "马赛克":
            n = 6 + self.win.sizebox.value() * 2
            covered = [l for l in self.labels if self.bounds(l).intersects(r)]
            if covered:
                p = QPainter(self.image)
                self.draw_labels(p, covered)
                p.end()
                self.labels = [l for l in self.labels if l not in covered]
            tile = self.image.copy(r).scaled(
                max(1, r.width() // n), max(1, r.height() // n)
            )
            p = QPainter(self.image)
            p.drawImage(r, tile)
            p.end()
        else:
            p = QPainter(self.image)
            self.mark(p, False)
            p.end()
        self.start = None
        self.update()


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LinPin  ·  截图与标注")
        self.resize(1040, 700)
        self.tmp = tempfile.TemporaryDirectory(prefix="linpin-")
        self.frame = Path(self.tmp.name) / "frame.bmp"
        self.pins = []
        self.undoStack = []
        self.redoStack = []
        self.c = Canvas(self)
        self.area = QScrollArea()
        self.area.setAlignment(Qt.AlignCenter)
        self.area.setWidget(self.c)
        self.setCentralWidget(self.area)
        self.proc = None
        self.selecting = False
        self.recording = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.top = self.addToolBar("文件")
        self.top.setMovable(False)
        for title, key, fn in [
            ("截图", "Ctrl+1", lambda: self.capture(False)),
            ("滚动截图", "Ctrl+L", lambda: self.capture(True)),
            ("编辑图片", "Ctrl+E", self.open),
            ("保存", "Ctrl+S", self.save),
            ("复制", "Return", self.copy),
            ("贴图", "Ctrl+T", self.pin),
            ("OCR 识别", "", self.ocr),
            ("撤销", "Ctrl+Z", lambda: self.history(False)),
            ("重做", "Ctrl+Shift+Z", lambda: self.history(True)),
            ("适应窗口", "Ctrl+0", self.fit),
            ("原尺寸", "", lambda: self.scale(1)),
        ]:
            act = self.top.addAction(
                title, lambda checked=False, action=fn: (self.c.commit(), action())
            )
            if title == "复制":
                act.setShortcuts(
                    [QKeySequence(Qt.Key_Return), QKeySequence(Qt.Key_Enter)]
                )
            elif key:
                act.setShortcut(key)
            act.setToolTip(title + "  " + key)
        self.addToolBarBreak()
        self.tools = self.addToolBar("绘图")
        self.tools.setMovable(False)
        group = QActionGroup(self)
        for name in [
            "画笔",
            "箭头",
            "矩形",
            "圆形",
            "文字",
            "橡皮擦",
            "马赛克",
            "裁剪",
        ]:
            a = self.tools.addAction(name)
            group.addAction(a)
            a.setCheckable(True)
            a.setChecked(name == "画笔")
            a.triggered.connect(lambda _, m=name: self.c.set_tool(m))
        self.group = group
        self.tools.addSeparator()
        self.swatch = QPushButton("颜色")
        self.swatch.clicked.connect(self.color)
        self.tools.addWidget(self.swatch)
        self.color(False)
        self.tools.addWidget(QLabel("   粗细  "))
        self.sizebox = QSpinBox()
        self.sizebox.setRange(1, 30)
        self.sizebox.setValue(4)
        self.tools.addWidget(self.sizebox)
        self.tipSize = QLabel()
        self.tipSize.setMinimumWidth(92)
        self.tools.addWidget(self.tipSize)
        self.sizebox.valueChanged.connect(self.c.feedback)
        self.c.feedback()
        self.tools.addAction("  −  ", lambda: self.scale(self.zoom * 0.8))
        self.tools.addAction("  ＋  ", lambda: self.scale(self.zoom * 1.25))
        self.zoom = 1
        self.stop = QPushButton("完成滚动截图", None)
        self.stop.setWindowFlags(Qt.Tool | Qt.WindowStaysOnTopHint)
        self.stop.clicked.connect(self.finish)
        self.stop.installEventFilter(self)
        QShortcut(QKeySequence("Escape"), self, self.cancel)
        QShortcut(QKeySequence("Ctrl+W"), self, self.close)
        self.c.resize(700, 350)
        self.statusBar().showMessage(
            "准备就绪   ·   截图 Ctrl+1    保存 Ctrl+S    贴图 Ctrl+T    回车复制"
        )

    def eventFilter(self, obj, e):
        if obj is self.stop and e.type() == QEvent.Close and self.recording:
            self.finish()
        return False

    def color(self, choose=True):
        if self.sender() is self.swatch:
            c = QColorDialog.getColor(self.c.color, self)
            if c.isValid():
                self.c.color = c
        self.swatch.setStyleSheet(
            "background:"
            + self.c.color.name()
            + ";color:white;padding:5px 14px;border-radius:5px"
        )

    def scale(self, z):
        im = self.c.image
        if im.isNull():
            return
        self.zoom = min(5, max(0.001, z))
        self.c.resize(
            max(1, round(im.width() * self.zoom)),
            max(1, round(im.height() * self.zoom)),
        )
        self.c.update()
        self.statusBar().showMessage(
            f"{im.width()} × {im.height()} px    ·    {self.zoom:.0%}"
        )

    def fit(self):
        v = self.area.viewport().size()
        im = self.c.image
        if not im.isNull():
            self.scale(
                min(1, (v.width() - 12) / im.width(), (v.height() - 12) / im.height())
            )

    def remember(self):
        self.undoStack.append(self.c.snapshot())
        while (
            len(self.undoStack) > 1
            and sum(i[0].sizeInBytes() for i in self.undoStack) > 300_000_000
        ):
            self.undoStack.pop(0)
        self.redoStack.clear()

    def history(self, redo):
        a, b = self.undoStack, self.redoStack
        if redo:
            a, b = b, a
        if a:
            b.append(self.c.snapshot())
            self.c.drag = None
            self.c.image, self.c.base, self.c.labels = a.pop()
            self.scale(self.zoom)

    def load(self, im):
        if im.isNull():
            return self.warn("没有可用的图片")
        if not self.c.image.isNull():
            self.remember()
        self.c.image = im.convertToFormat(QImage.Format_ARGB32)
        self.c.base = QImage(self.c.image)
        self.c.labels = []
        self.c.start = self.c.drag = None
        self.scale(1)
        self.area.horizontalScrollBar().setValue(0)
        self.area.verticalScrollBar().setValue(0)
        self.c.feedback()

    def warn(self, t):
        QMessageBox.warning(self, "LinPin", t)

    def open(self):
        path = QFileDialog.getOpenFileName(
            self, "打开图片", "", "图片 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )[0]
        if path:
            self.load(QImage(path))

    def save(self):
        if self.c.image.isNull():
            return
        path = QFileDialog.getSaveFileName(
            self,
            "保存图片",
            str(
                Path.home()
                / QDateTime.currentDateTime().toString("'LinPin-'yyyyMMdd-hhmmss'.png'")
            ),
            "PNG (*.png);;JPEG (*.jpg)",
        )[0]
        if path:
            if not Path(path).suffix:
                path += ".png"
            if not self.c.output().save(path):
                self.warn("保存失败，请检查路径或格式")
            else:
                self.statusBar().showMessage("已保存  " + path)

    def copy(self):
        if not self.c.image.isNull():
            QApplication.clipboard().setImage(self.c.output())
            self.statusBar().showMessage("已复制图片")
            self.showMinimized()

    def pin(self):
        if self.c.image.isNull():
            return
        p = Pin(self.c.output())
        self.pins.append(p)
        p.destroyed.connect(lambda: self.pins.remove(p) if p in self.pins else None)
        self.showMinimized()

    def ocr(self):
        if self.c.image.isNull() or getattr(self, "worker", None):
            return
        path = str(Path(self.tmp.name) / "ocr.png")
        if not self.c.output().save(path):
            return self.warn("无法准备识别图片")
        self.statusBar().showMessage("正在本机识别文字…")
        self.worker = QProcess(self)
        self.worker.finished.connect(self.result)
        self.worker.start(sys.executable, [str(ROOT / "ocr.py"), path])

    def result(self, code):
        p = self.worker
        self.worker = None
        self.statusBar().showMessage("识别完成")
        if code:
            return self.warn(bytes(p.readAllStandardError()).decode()[-500:])
        t = bytes(p.readAllStandardOutput()).decode().strip()
        if not t:
            return self.warn("没有识别到文字")
        d = QDialog(self)
        d.setWindowTitle("本地文字识别")
        d.resize(580, 400)
        layout = QVBoxLayout(d)
        box = QPlainTextEdit(t)
        layout.addWidget(box)
        button = QPushButton("复制全部文字")
        button.clicked.connect(
            lambda: QApplication.clipboard().setText(box.toPlainText())
        )
        layout.addWidget(button)
        d.exec_()

    def capture(self, scroll):
        if self.proc:
            return
        self.c.commit()
        self.scroll = scroll
        self.frame.unlink(missing_ok=True)
        self.proc = QProcess(self)
        self.proc.finished.connect(self.ended)
        self.hide()
        args = [str(ROOT / "capture.py")] + ([str(self.frame)] if scroll else [])
        QTimer.singleShot(
            300, lambda: self.proc and self.proc.start("/usr/bin/python3", args)
        )
        if scroll:
            self.timer.start(240)

    def ended(self, code):
        p = self.sender()
        if self.proc != p:
            return
        self.proc = None
        self.timer.stop()
        if self.recording:
            return self.finish()
        self.showNormal()
        if self.selecting:
            self.restore()
        if code == 2:
            return
        if code or self.scroll:
            return self.warn(
                bytes(p.readAllStandardError()).decode()[-500:] or "屏幕共享已结束"
            )
        self.load(QImage(bytes(p.readAllStandardOutput()).decode().strip()))
        self.raise_()
        self.activateWindow()

    def tick(self):
        if self.selecting or not self.frame.exists():
            return
        im = QImage(str(self.frame))
        if im.isNull():
            return
        if not self.recording:
            self.original = self.c.image
            self.c.image = im
            self.selecting = True
            self.c.set_tool("滚动选区")
            self.top.setEnabled(False)
            self.tools.setEnabled(False)
            self.showNormal()
            self.fit()
            self.statusBar().showMessage(
                "拖框选取滚动内容，避开固定栏。按 Esc 取消。开始后慢慢向下滚动，完成按钮可移到选区外。"
            )
            return
        if not im.rect().contains(self.region):
            return
        part = im.copy(self.region)
        g = gray(part)
        d = shift(self.last, g)
        if d:
            h = part.height()
            cut = (h - d) // 2
            self.parts.append(self.previous.copy(0, 0, part.width(), cut + d))
            if self.trim:
                self.parts[-1] = self.parts[-1].copy(
                    0, self.trim, part.width(), cut + d - self.trim
                )
            self.trim = cut
            self.previous = part
            self.last = g
            self.total += d
            self.stop.setText(f"完成滚动截图  ·  {self.total} px")
            if self.total >= 30000 or self.total * part.width() > 65000000:
                self.finish()

    def begin(self, r):
        if r.width() < 80 or r.height() < 120:
            self.statusBar().showMessage("选区过小，请重新拖框，至少 80 × 120 像素")
            self.c.update()
            return
        self.region = r
        self.previous = self.c.image.copy(r)
        self.last = gray(self.previous)
        self.parts = []
        self.trim = 0
        self.total = r.height()
        self.recording = True
        self.selecting = False
        self.hide()
        self.stop.setText("完成滚动截图  ·  请缓慢向下滚动")
        self.stop.resize(310, 48)
        self.stop.move(16, 50)
        self.stop.show()

    def restore(self):
        self.c.image = self.original
        self.c.set_tool(self.group.checkedAction().text())
        self.c.start = None
        self.selecting = False
        self.tools.setEnabled(True)
        self.top.setEnabled(True)
        self.showNormal()
        self.fit()

    def release(self):
        self.timer.stop()
        p, self.proc = self.proc, None
        if p:
            p.kill()
            p.waitForFinished(1000)
        self.frame.unlink(missing_ok=True)

    def cancel(self):
        if self.c.drag:
            self.c.drag = None
            self.c.feedback()
        elif self.selecting:
            self.release()
            self.restore()

    def finish(self):
        if not self.recording:
            return
        self.recording = False
        self.release()
        self.stop.hide()
        self.restore()
        w = self.previous.width()
        im = QImage(w, self.total, QImage.Format_RGB32)
        self.parts.append(
            self.previous.copy(0, self.trim, w, self.previous.height() - self.trim)
        )
        painter = QPainter(im)
        y = 0
        for part in self.parts:
            painter.drawImage(0, y, part)
            y += part.height()
        painter.end()
        self.parts.clear()
        self.load(im)

    def closeEvent(self, e):
        self.release()
        if getattr(self, "worker", None):
            self.worker.finished.disconnect()
            self.worker.kill()
            self.worker.waitForFinished()
        self.tmp.cleanup()
        QApplication.quit()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("LinPin")
    app.setStyle("Fusion")
    app.setStyleSheet(
        "QMainWindow,QToolBar,QStatusBar{background:#ffffff;color:#24354a} QToolBar{spacing:3px;padding:6px;border-bottom:1px solid #dee5eb} QToolButton,QPushButton{padding:7px;border:0;border-radius:5px;color:#24354a;background:#f1f5f9} QToolButton:hover,QPushButton:hover{background:#dceeea} QToolButton:checked{background:#087d72;color:white} QScrollArea{background:#e8eef3;border:0} QStatusBar{padding:4px}"
    )
    from PyQt5.QtNetwork import QLocalServer, QLocalSocket

    endpoint = str(
        Path(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation))
        / "linpin-app"
    )
    client = QLocalSocket()
    client.connectToServer(endpoint)
    if client.waitForConnected(400):
        client.write(b"capture" if "--capture" in sys.argv else b"show")
        client.waitForBytesWritten(500)
        client.disconnectFromServer()
        sys.exit(0)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    QLocalServer.removeServer(endpoint)
    if not server.listen(endpoint):
        sys.exit(server.errorString())
    win = Window()

    def dispatch():
        conn = server.nextPendingConnection()
        if conn.bytesAvailable() or conn.waitForReadyRead(500):
            cmd = bytes(conn.readAll())
            if not win.proc and not app.activeModalWidget():
                if cmd == b"capture":
                    win.capture(False)
                else:
                    win.showNormal()
                    win.raise_()
                    win.activateWindow()
        conn.deleteLater()

    server.newConnection.connect(dispatch)
    if "--capture" not in sys.argv:
        win.show()
    if "--capture" in sys.argv:
        QTimer.singleShot(50, lambda: win.capture(False))
    sys.exit(app.exec_())
