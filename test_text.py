from linpin import *
from PyQt5.QtTest import QTest

app = QApplication(["test", "-platform", "offscreen"])
w = Window()
w.show()
app.processEvents()
im = QImage(500, 400, QImage.Format_ARGB32)
im.fill(Qt.white)
w.load(im)
c = w.c


def click(pt):
    QTest.mouseClick(c, Qt.LeftButton, pos=pt)
    app.processEvents()


pt = QPoint(45, 50)
c.mode = "文字"
click(pt)
c.editor.setPlainText("测试")
c.editor.moveCursor(QTextCursor.End)
QTest.keyClick(c.editor, Qt.Key_Return, Qt.ShiftModifier)
c.editor.insertPlainText("第二行")
QTest.keyClick(c.editor, Qt.Key_Return)
assert not w.isMinimized() and c.labels[0][1] == "测试\n第二行" and c.output() != im
click(pt)
c.editor.setPlainText("编辑")
QTest.keyClick(c.editor, Qt.Key_Return)
assert len(c.labels) == 1 and c.labels[0][1] == "编辑"
click(pt)
c.editor.setPlainText("取消")
QTest.keyClick(c.editor, Qt.Key_Escape)
assert c.labels[0][1] == "编辑"
w.history(False)
assert c.labels[0][1] == "测试\n第二行"
w.history(True)
c.mode = "橡皮擦"
click(pt)
assert c.output() == im
w.history(False)
assert c.labels[0][1] == "编辑"
w.history(True)
for mode in ["画笔", "橡皮擦"]:
    c.mode = mode
    QTest.mousePress(c, Qt.LeftButton, pos=pt)
    QTest.mouseRelease(c, Qt.LeftButton, pos=QPoint(300, 150))
    assert (c.output() == im) == (mode == "橡皮擦")
w.history(False)
assert c.output() != im
print("OK inline edit, multiline, cancel, undo/redo, erase")
w.close()
