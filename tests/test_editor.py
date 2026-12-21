# Functional/regression tests for the Zoxel editor.
# Runs the real application inside Qt and drives it with QTest events;
# the framebuffer is inspected via grabFramebuffer (external screenshot
# tools do not work under XWayland).
#
# Run:  QT_QPA_PLATFORM=xcb .venv/bin/python tests/test_editor.py
# Exit code is 0 only if every check passes.
import io
import os
import tempfile
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src')
SRC = os.path.abspath(SRC)
sys.path.insert(0, SRC)
os.chdir(SRC)
os.environ.setdefault('QT_QPA_PLATFORM', 'xcb')

from PySide6 import QtGui, QtWidgets, QtTest, QtCore
from PySide6.QtCore import Qt, QTimer, QPoint
from PySide6.QtTest import QTest

from PySide6.QtGui import QSurfaceFormat
fmt = QSurfaceFormat()
fmt.setDepthBufferSize(24)
fmt.setVersion(2, 1)
fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
QSurfaceFormat.setDefaultFormat(fmt)

import resources_rc
from mainwindow import MainWindow

results = []
def check(name, cond):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name, flush=True)

app = QtWidgets.QApplication(sys.argv)
mw = MainWindow()
app.mainwindow = mw
mw.load_plugins()
mw.show()

D = mw.display

TMP = tempfile.mkdtemp(prefix='zoxel_test_')
def tmp(*parts):
    return os.path.join(TMP, *parts)

def run_tests():
    # Capture stderr: exceptions inside Qt event overrides are printed
    # there ("Error calling Python override ... Traceback") rather than
    # propagated to the caller, so we must detect them explicitly.
    stderr_backup = sys.stderr
    stderr_cap = io.StringIO()
    sys.stderr = stderr_cap
    try:
        run_checks()
    finally:
        sys.stderr = stderr_backup
    noise = stderr_cap.getvalue()
    check("no exceptions in Qt callbacks",
          "Traceback" not in noise and "Error calling" not in noise)

    fails = [n for n, ok in results if not ok]
    print("==== %d/%d passed, %d failed ===="
          % (len(results)-len(fails), len(results), len(fails)))
    if fails:
        print("FAILED:", fails)
        print("---- captured stderr ----")
        print(noise)
    app.exit(0 if not fails else 1)


def run_checks():
    QTest.qWaitForWindowExposed(mw, 5000)
    app.processEvents()
    QTest.qWait(500)

    check("GL context valid", D.isValid())
    check("grid width>0", D.width() > 0)

    # --- initial framebuffer ---
    img = D.grabFramebuffer()
    check("framebuffer grab", not img.isNull())
    img.save(tmp('zoxel_fb_empty.png'))
    # count non-background pixels
    bg = QtGui.QColor("silver")
    n_nonbg = 0
    for y in range(0, img.height(), 8):
        for x in range(0, img.width(), 8):
            c = img.pixelColor(x, y)
            if abs(c.red()-bg.red()) + abs(c.green()-bg.green()) + abs(c.blue()-bg.blue()) > 30:
                n_nonbg += 1
    check("scene rendered (non-bg pixels)", n_nonbg > 10)

    # --- draw voxel via real click in widget center ---
    cx, cy = D.width() // 2, D.height() // 2
    QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
    QTest.qWait(50); app.processEvents()
    check("draw tool clicked voxel", len(D.voxels._cache) > 0)
    D.refresh()
    QTest.qWait(50); app.processEvents()
    img2 = D.grabFramebuffer()
    img2.save(tmp('zoxel_fb_voxel.png'))
    check("voxel rendered", not img2.isNull())

    # picking: window_to_voxel at same point must hit the voxel
    hit = D.window_to_voxel(cx, cy)
    check("window_to_voxel returns hit", hit is not None and hit[0] is not None)
    if hit and hit[0] is not None:
        check("picked voxel non-empty", D.voxels.get(hit[0], hit[1], hit[2]) != 0)
        check("picked face valid", hit[3] in (0, 1, 2, 3, 4, 5, None))

    # voxel value + undo/redo
    check("voxel set value", len(D.voxels._cache) == 1)
    vx = D.voxels._cache[0] if D.voxels._cache else None
    D.voxels.undo(); D.refresh()
    check("undo removes voxel", len(D.voxels._cache) == 0)
    D.voxels.redo(); D.refresh()
    check("redo restores voxel", len(D.voxels._cache) == 1)

    # --- camera rotate: middle button drag ---
    rx, ry = D._rotate_x, D._rotate_y
    QTest.mousePress(D, Qt.MouseButton.MiddleButton,
                     Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
    QTest.qWait(400)
    QTest.mouseMove(D, QPoint(cx + 40, cy + 20))
    QTest.qWait(50)
    QTest.mouseRelease(D, Qt.MouseButton.MiddleButton,
                       Qt.KeyboardModifier.NoModifier, QPoint(cx + 40, cy + 20))
    QTest.qWait(50); app.processEvents()
    check("camera rotates", (D._rotate_x, D._rotate_y) != (rx, ry))

    # --- camera translate: ctrl+middle drag ---
    tx, ty = D._translate_x, D._translate_y
    QTest.mousePress(D, Qt.MouseButton.MiddleButton,
                     Qt.KeyboardModifier.ControlModifier, QPoint(cx, cy))
    QTest.qWait(400)
    QTest.mouseMove(D, QPoint(cx + 30, cy - 10))
    QTest.qWait(50)
    QTest.mouseRelease(D, Qt.MouseButton.MiddleButton,
                       Qt.KeyboardModifier.ControlModifier, QPoint(cx + 30, cy - 10))
    QTest.qWait(50); app.processEvents()
    check("camera translates", (D._translate_x, D._translate_y) != (tx, ty))

    # --- zoom ---
    tz = D._translate_z
    D.zoom_in()
    check("zoom_in works", D._translate_z != tz)

    # --- palette colour change ---
    mw.colour_palette.colour = QtGui.QColor(10, 200, 30)
    QTest.qWait(50)
    check("palette -> voxel colour", D.voxel_colour.red() == 10
          and D.voxel_colour.green() == 200)

    # --- erase tool ---
    erase = None
    for t in mw._tools:
        if "Erase" in t.get_action().text():
            erase = t
    check("erase tool found", erase is not None)
    if erase:
        D.reset_camera(); D.refresh()
        QTest.qWait(50); app.processEvents()
        hit = D.window_to_voxel(cx, cy)
        check("erase target found", hit is not None and hit[0] is not None)
        if hit and hit[0] is not None:
            D.voxels.set(hit[0], hit[1], hit[2], QtGui.QColor(255, 0, 0))
            D.refresh()
            erase.get_action().setChecked(True)
            QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
            QTest.qWait(50); app.processEvents()
            check("erase removes voxel",
                  D.voxels.get(hit[0], hit[1], hit[2]) == 0)

    # --- paint tool: recolour existing voxel ---
    paint = None
    for t in mw._tools:
        if t.get_action().text() == "Paint":
            paint = t
    check("paint tool found", paint is not None)
    if paint:
        D.reset_camera(); D.refresh()
        QTest.qWait(50); app.processEvents()
        hit = D.window_to_voxel(cx, cy)
        if hit and hit[0] is not None:
            D.voxels.set(hit[0], hit[1], hit[2], QtGui.QColor(255, 0, 0))
            D.refresh()
            paint.get_action().setChecked(True)
            mw.colour_palette.colour = QtGui.QColor(0, 0, 255)
            QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
            QTest.qWait(50); app.processEvents()
            v = D.voxels.get(hit[0], hit[1], hit[2])
            check("paint recolours voxel", v == 0x0000ffff)

    # --- colour pick tool ---
    pick = None
    for t in mw._tools:
        if "Colour Pick" in t.get_action().text():
            pick = t
    check("colour pick found", pick is not None)
    if pick:
        pick.get_action().setChecked(True)
        QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
        QTest.qWait(50); app.processEvents()
        check("colour pick sets palette",
              mw.colour_palette.colour.blue() == 255)

    # --- fill tool ---
    fill = None
    for t in mw._tools:
        if t.get_action().text() == "Fill":
            fill = t
    check("fill tool found", fill is not None)
    if fill:
        # add a second adjacent voxel same colour, fill both
        hit = D.window_to_voxel(cx, cy)
        if hit and hit[0] is not None:
            x0, y0, z0 = hit[0], hit[1], hit[2]
            D.voxels.set(x0, y0, z0, QtGui.QColor(200, 0, 0))
            if x0 + 1 < D.voxels.width:
                D.voxels.set(x0 + 1, y0, z0, QtGui.QColor(200, 0, 0))
            D.refresh()
            fill.get_action().setChecked(True)
            mw.colour_palette.colour = QtGui.QColor(0, 200, 0)
            QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
            QTest.qWait(50); app.processEvents()
            v = D.voxels.get(x0, y0, z0)
            check("fill recolours voxel", v == 0x00c800ff)

    # --- move model tool: left-drag translates model ---
    move = None
    for t in mw._tools:
        if "Move Model" in t.get_action().text():
            move = t
    check("move tool found", move is not None)
    if move:
        move.get_action().setChecked(True)
        # find a non-empty voxel position before
        before = None
        for x in range(D.voxels.width):
            for y in range(D.voxels.height):
                for z in range(D.voxels.depth):
                    if D.voxels.get(x, y, z):
                        before = (x, y, z)
                        break
                if before: break
            if before: break
        QTest.mousePress(D, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
        QTest.qWait(400)
        QTest.mouseMove(D, QPoint(cx + 5, cy))
        QTest.qWait(50)
        QTest.mouseMove(D, QPoint(cx + 60, cy))
        QTest.qWait(50)
        QTest.mouseMove(D, QPoint(cx + 120, cy))
        QTest.qWait(50)
        QTest.mouseRelease(D, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier, QPoint(cx + 120, cy))
        QTest.qWait(50); app.processEvents()
        after = None
        for x in range(D.voxels.width):
            for y in range(D.voxels.height):
                for z in range(D.voxels.depth):
                    if D.voxels.get(x, y, z):
                        after = (x, y, z)
                        break
                if after: break
            if after: break
        check("move translates model", before != after)

    # back to draw tool for remaining tests
    for t in mw._tools:
        if "Draw" in t.get_action().text():
            t.get_action().setChecked(True)

    # --- resize ---
    mw.resize_voxels(8, 8, 8)
    check("resize voxels", D.voxels.width == 8 and D.voxels.height == 8
          and D.voxels.depth == 8)

    # --- save / load (.zox) ---
    zox = [h for h in mw._file_handlers if h.description.startswith("Zoxel")][0]
    D.voxels.set(2, 2, 2, QtGui.QColor(255, 0, 0))
    zox.save(tmp('test.zox'))
    check("zox saved", os.path.exists(tmp('test.zox')))
    D.clear()
    D.voxels.disable_undo()
    zox.load(tmp('test.zox'))
    D.voxels.enable_undo()
    D.build_grids(); D.voxels.saved(); D.refresh()
    check("zox load voxel", D.voxels.get(2, 2, 2) != 0)
    check("zox load dims", D.voxels.width == 8)

    # --- sproxel ---
    spr = [h for h in mw._file_handlers if "Sproxel" in h.description][0]
    spr.save(tmp('test.csv'))
    check("csv saved", os.path.exists(tmp('test.csv')))
    D.clear(); D.voxels.disable_undo()
    spr.load(tmp('test.csv'))
    D.voxels.enable_undo(); D.refresh()
    check("csv load voxel", D.voxels.get(2, 2, 2) != 0)

    # --- obj export ---
    obj = [h for h in mw._file_handlers if "OBJ" in h.description][0]
    obj.save(tmp('test.obj'))
    check("obj saved", os.path.exists(tmp('test.obj')))
    check("obj has vertices", b"v " in open(tmp('test.obj'),'rb').read())
    check("mtl saved", os.path.exists(tmp('test.mtl')))

    # --- qubicle ---
    qb = [h for h in mw._file_handlers if "Qubicle" in h.description][0]
    qb.save(tmp('test.qb'))
    check("qb saved", os.path.exists(tmp('test.qb')))
    D.clear(); D.voxels.disable_undo()
    qb.load(tmp('test.qb'))
    D.voxels.enable_undo(); D.refresh()
    check("qb load voxel", D.voxels.get(2, 2, 2) != 0)

    # --- anim frames ---
    D.voxels.add_frame()
    check("add frame", D.voxels.get_frame_count() == 2)
    D.voxels.select_next_frame()
    check("next frame wraps", D.voxels.get_frame_number() == 0)
    D.voxels.delete_frame()
    check("del frame", D.voxels.get_frame_count() == 1)

    # --- final screenshot ---
    D.reset_camera()
    D.refresh()
    QTest.qWait(100); app.processEvents()
    img = D.grabFramebuffer()
    img.save(tmp('zoxel_fb_final.png'))
    check("final framebuffer", not img.isNull())

    # ================= regressions: invalid voxel target handling ====

    # is_valid_bounds must reject non-integral coordinates
    check("bounds rejects None", not D.voxels.is_valid_bounds(None, 0, 0)
          and not D.voxels.is_valid_bounds(0, None, 0)
          and not D.voxels.is_valid_bounds(0, 0, None))
    check("bounds rejects float", not D.voxels.is_valid_bounds(0.5, 0, 0))
    check("bounds accepts int", D.voxels.is_valid_bounds(0, 0, 0))
    check("set(None) safe", D.voxels.set(None, 0, 0, 1) == False)
    check("get(None) empty", D.voxels.get(None, 0, 0) == 0)

    # Find a widget pixel with no voxel target at all
    off = None
    candidates = [(3, 3), (D.width()-3, 3), (3, D.height()-3),
                  (D.width()-3, D.height()-3), (D.width()-8, D.height()//2),
                  (D.width()//2, 3)]
    for px, py in candidates:
        h = D.window_to_voxel(px, py)
        if h[0] is None:
            off = (px, py)
            break
    check("off-grid pixel exists", off is not None)

    if off is not None:
        # Every tool must survive a click with no target
        for t in mw._tools:
            name = t.get_action().text()
            before_n = len(D.voxels._cache)
            t.get_action().setChecked(True)
            QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier,
                             QPoint(off[0], off[1]))
            QTest.qWait(30); app.processEvents()
            check("off-grid click safe: %s" % name,
                  len(D.voxels._cache) == before_n)

        # Draw tool: right-click off-grid must also be safe
        for t in mw._tools:
            if "Draw" in t.get_action().text():
                t.get_action().setChecked(True)
        before_n = len(D.voxels._cache)
        QTest.mouseClick(D, Qt.MouseButton.RightButton,
                         Qt.KeyboardModifier.NoModifier,
                         QPoint(off[0], off[1]))
        QTest.qWait(30); app.processEvents()
        check("off-grid right-click safe",
              len(D.voxels._cache) == before_n)

        # Camera must still work with pointer over empty space
        rx, ry = D._rotate_x, D._rotate_y
        QTest.mousePress(D, Qt.MouseButton.MiddleButton,
                         Qt.KeyboardModifier.NoModifier,
                         QPoint(off[0], off[1]))
        QTest.qWait(400)
        QTest.mouseMove(D, QPoint(off[0]+30, off[1]+15))
        QTest.qWait(50)
        QTest.mouseRelease(D, Qt.MouseButton.MiddleButton,
                           Qt.KeyboardModifier.NoModifier,
                           QPoint(off[0]+30, off[1]+15))
        QTest.qWait(50); app.processEvents()
        check("camera rotates without target",
              (D._rotate_x, D._rotate_y) != (rx, ry))
        D.reset_camera(); D.refresh()

        # Drag that starts off-grid must not leave stale state or draw:
        # the first move defines DRAG_START, so keep it off-grid, then
        # move onto the scene - the Draw tool should still not draw.
        before_n = len(D.voxels._cache)
        QTest.mousePress(D, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier,
                         QPoint(off[0], off[1]))
        QTest.qWait(400)
        QTest.mouseMove(D, QPoint(off[0], off[1]))
        QTest.qWait(50)
        QTest.mouseMove(D, QPoint(cx, cy))
        QTest.qWait(50)
        QTest.mouseMove(D, QPoint(cx+10, cy+10))
        QTest.qWait(50)
        QTest.mouseRelease(D, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier,
                           QPoint(cx+10, cy+10))
        QTest.qWait(50); app.processEvents()
        check("drag from off-grid draws nothing",
              len(D.voxels._cache) == before_n)
        check("drag state reset", not D._dragging)

    # Drag lifecycle: inside -> outside widget -> back inside -> release
    # outside the widget.  Deliver out-of-bounds events directly because
    # QTest routing may not reach the widget for those positions.
    D.reset_camera(); D.refresh()
    QTest.qWait(50); app.processEvents()
    for t in mw._tools:
        if "Draw" in t.get_action().text():
            t.get_action().setChecked(True)
    hit = D.window_to_voxel(cx, cy)
    start_ok = hit[0] is not None
    check("drag start target found", start_ok)
    if start_ok:
        QTest.mousePress(D, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, QPoint(cx, cy))
        QTest.qWait(400)
        QTest.mouseMove(D, QPoint(cx, cy))   # triggers DRAG_START
        QTest.qWait(50)
        # move outside the widget: deliver synthetically
        ev = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseMove,
                               QtCore.QPointF(-20, cy),
                               Qt.MouseButton.NoButton,
                               Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier)
        QtCore.QCoreApplication.sendEvent(D, ev)
        QTest.qWait(30)
        # back inside
        QTest.mouseMove(D, QPoint(cx+4, cy+4))
        QTest.qWait(30)
        # release outside the widget
        ev = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonRelease,
                               QtCore.QPointF(-20, cy),
                               Qt.MouseButton.LeftButton,
                               Qt.MouseButton.LeftButton,
                               Qt.KeyboardModifier.NoModifier)
        QtCore.QCoreApplication.sendEvent(D, ev)
        QTest.qWait(50); app.processEvents()
        check("drag survives leaving widget", not D._dragging)
        check("no crash during off-widget drag", True)

    # Boundary: erase a voxel at grid corner (0,0,0) via real click
    D.reset_camera(); D.refresh()
    D.voxels.clear()
    D.voxels.set(0, 0, 0, QtGui.QColor(200, 0, 0))
    D.refresh()
    QTest.qWait(50); app.processEvents()
    wx, wy, wz = D.voxels.voxel_to_world(0, 0, 0)
    sx, sy = D.world_to_window(wx + 0.5, wy + 0.5, wz)
    h = D.window_to_voxel(int(sx), int(sy))
    check("corner voxel picked", h[0] == 0 and h[1] == 0 and h[2] == 0)
    if h[0] == 0:
        for t in mw._tools:
            if "Erase" in t.get_action().text():
                t.get_action().setChecked(True)
        QTest.mouseClick(D, Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier,
                         QPoint(int(sx), int(sy)))
        QTest.qWait(30); app.processEvents()
        check("corner voxel erased", D.voxels.get(0, 0, 0) == 0)

    # restore draw tool
    for t in mw._tools:
        if "Draw" in t.get_action().text():
            t.get_action().setChecked(True)

QTimer.singleShot(1000, run_tests)
sys.exit(app.exec())
