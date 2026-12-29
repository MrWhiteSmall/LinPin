from linpin import *
from PyQt5.QtTest import QTest

app = QApplication([])
w = Window()
w.show()
app.processEvents()
a = np.random.default_rng(42).integers(0, 256, (900, 500), dtype=np.uint8)


def picture(y):
    return QImage(a[y : y + 500].data, 500, 500, 500, QImage.Format_Grayscale8).copy()


w.load(picture(0))
orig = w.c.image.copy()
for mode in ["画笔", "矩形", "箭头", "圆形", "马赛克", "裁剪"]:
    w.c.mode = mode
    QTest.mousePress(w.c, Qt.LeftButton, pos=QPoint(20, 20))
    QTest.mouseRelease(w.c, Qt.LeftButton, pos=QPoint(130, 100))
    assert w.c.image != orig, mode
    w.history(False)
    assert w.c.image == orig
    w.history(True)
    w.history(False)
w.c.mode = "画笔"
w.copy()
assert QApplication.clipboard().image().size() == orig.size()
w.pin()
assert w.pins[0].isVisible()
w.pins[0].close()
w.original = orig
w.begin(orig.rect())
for y in [0, 90, 205, 310, 400]:
    picture(y).save(str(w.frame), "BMP")
    w.tick()
w.finish()
assert np.array_equal(gray(w.c.image), a), w.total
print("OK: editing, undo/redo, clipboard, pin, stitch")
w.close()
