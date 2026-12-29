from linpin import *
from PyQt5.QtTest import QTest

app = QApplication(["test", "-platform", "offscreen"])
w = Window()
w.show()
app.processEvents()
im = QImage(1800, 1200, QImage.Format_ARGB32)
im.fill(Qt.white)
w.load(im)
c = w.c
assert c.size() == im.size() and w.zoom == 1
w.scale(0.5)
c.set_tool("文字")
pt = QPoint(50, 60)
QTest.mouseClick(c, Qt.LeftButton, pos=pt)
c.editor.setPlainText("移动文字")
QTest.keyClick(c.editor, Qt.Key_Return)
end = QPoint(150, 120)
QTest.mousePress(c, Qt.LeftButton, pos=pt)
QTest.mouseMove(c, end)
QTest.mouseRelease(c, Qt.LeftButton, pos=end)
assert c.labels[0][0] == end * 2 and c.editor is None
w.history(False)
assert c.labels[0][0] == pt * 2 and w.zoom == 0.5
w.history(True)
assert c.labels[0][0] == end * 2
for mode, d in [("画笔", 16), ("橡皮擦", 64)]:
    c.set_tool(mode)
    w.sizebox.setValue(16)
    c.hover = pt
    assert str(d) in w.tipSize.text()
    screen = c.grab().toImage()
    assert screen.pixelColor(pt.x() + d // 4, pt.y()).red() > 180
    assert screen.pixelColor(pt.x() + d // 4, pt.y()).blue() < 120
    assert c.output().pixelColor(pt * 2) == QColor(Qt.white)
QTest.keyClick(w, Qt.Key_W, Qt.ControlModifier)
assert not w.isVisible()
print("OK: original size, drag at 50%, history, brush and eraser preview, Ctrl+W")
