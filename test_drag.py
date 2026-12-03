"""拖放打开的回归测试：确认 dragEnter/dropEvent 真的生效。

背景：README 写了「把文件拖进窗口」，但代码一直没有实现，
读者照着做会毫无反应。这个测试锁住这条行为。
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication, QMimeData, QUrl, Qt, QPoint
QCoreApplication.setOrganizationName("MSViewerTest")
QCoreApplication.setApplicationName("MSViewerTest")

from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QDragEnterEvent, QDropEvent

import msviewer_app as M

DEMO = os.path.abspath("examples/demo_positive_mode.mzXML")
assert os.path.exists(DEMO), DEMO

fails = []


def check(name, got, want):
    ok = got == want
    print(("  OK  " if ok else "  FAIL") + f"  {name}: {got!r} (want {want!r})")
    if not ok:
        fails.append(name)


_KEEP = []   # QMimeData 必须有人持有，否则被 GC 后 event.mimeData() 退化成 QObject


def make_enter(paths):
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in paths])
    ev = QDragEnterEvent(QPoint(10, 10), Qt.CopyAction, md,
                         Qt.LeftButton, Qt.NoModifier)
    _KEEP.append(md)
    return ev


def make_drop(paths):
    md = QMimeData()
    md.setUrls([QUrl.fromLocalFile(p) for p in paths])
    ev = QDropEvent(QPoint(10, 10), Qt.CopyAction, md,
                    Qt.LeftButton, Qt.NoModifier)
    _KEEP.append(md)
    return ev


def main():
    app = QApplication.instance() or QApplication([])
    w = M.MSViewerWindow()

    print("[A] 窗口开关")
    check("主窗口 acceptDrops", w.acceptDrops(), True)
    check("file_list acceptDrops", w.file_list.acceptDrops(), False)
    check("mz_input acceptDrops", w.mz_input.acceptDrops(), False)

    print("[B] dragEnterEvent 判定")
    ev = make_enter([DEMO])
    w.dragEnterEvent(ev)
    check("有效 mzXML 被接受", ev.isAccepted(), True)

    ev_txt = make_enter([r"C:\temp\readme.txt"])
    ev_txt.setAccepted(True)          # 预置为已接受，验证确实被改回拒绝
    w.dragEnterEvent(ev_txt)
    check("无关 txt 被拒绝", ev_txt.isAccepted(), False)

    print("[C] dropEvent 真的加进列表")
    check("拖放前列表为空", w.file_list.count(), 0)
    de = make_drop([DEMO])
    w.dropEvent(de)
    check("dropEvent 被接受", de.isAccepted(), True)
    check("列表多了一条", w.file_list.count(), 1)
    if w.file_list.count():
        check("列表项路径正确",
              w.file_list.item(0).data(Qt.UserRole), DEMO)

    print("[D] 重复拖同一个文件不重复添加")
    de2 = make_drop([DEMO])
    w.dropEvent(de2)
    check("列表仍是 1 条", w.file_list.count(), 1)

    print("[E] 拖无关文件不进列表")
    de3 = make_drop([r"C:\temp\readme.txt"])
    check("dropEvent 被拒绝", de3.isAccepted(), False)
    check("列表仍是 1 条", w.file_list.count(), 1)

    print()
    if fails:
        print("FAILED: " + ", ".join(fails))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
