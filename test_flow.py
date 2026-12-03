"""_test_flow.py - 验证「添加文件 / 转换 → 自动加载 → 自动出 BPC」全流程

不弹真实文件对话框（自动化无法点），直接调用内部方法模拟用户操作。
必须用 app.exec() 跑事件循环：解析在 QThread 里做，信号要靠事件循环投递。
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

DEMO = os.path.join(ROOT, "examples", "demo_positive_mode.mzXML")

import msviewer_app
from msviewer_app import MSViewerWindow, _ms_file_is_complete

app = QApplication.instance() or QApplication(sys.argv)
app.setStyle("Fusion")

PASS = FAIL = 0
FAILED = []


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""))
    else:
        FAIL += 1
        FAILED.append(name)
        print(f"  [FAIL] {name}" + (f"  ({detail})" if detail else ""))


def section(t):
    print()
    print("=" * 72)
    print(t)
    print("=" * 72)


# ---------------------------------------------------------------------------
# 测试 1：完整性校验（纯函数，不需要事件循环）
# ---------------------------------------------------------------------------
section("测试 1：完整性校验 _ms_file_is_complete")

ok, why = _ms_file_is_complete(DEMO)
check("完整 mzXML 判定为完整", ok, why)

tmp = tempfile.mkdtemp(prefix="msv_")
src = open(DEMO, "rb").read()

bad = os.path.join(tmp, "truncated.mzXML")
open(bad, "wb").write(src[: len(src) // 2])
ok, why = _ms_file_is_complete(bad)
check("截断文件判定为不完整", not ok, why)

empty = os.path.join(tmp, "empty.mzXML")
open(empty, "wb").close()
ok, why = _ms_file_is_complete(empty)
check("空文件判定为不完整", not ok, why)

ok, why = _ms_file_is_complete(os.path.join(tmp, "nope.mzXML"))
check("不存在的文件判定为不完整", not ok, why)

# mzML 后缀也要能识别
badml = os.path.join(tmp, "truncated.mzML")
open(badml, "wb").write(b"<?xml version='1.0'?><mzML>" + b"<x/>" * 500)
ok, why = _ms_file_is_complete(badml)
check("截断 mzML 判定为不完整", not ok, why)


# ---------------------------------------------------------------------------
# 后面几个测试需要事件循环，用 QTimer 串起来
# ---------------------------------------------------------------------------
state = {}


def stage_add_and_load():
    section("测试 2：添加 mzXML 后自动选中并出 BPC")

    w = MSViewerWindow()
    w.show()
    state["w"] = w

    # 模拟「添加文件」里 direct 分支的行为
    w._add_file_item(DEMO)
    check("文件已加入列表", w.file_list.count() == 1, f"{w.file_list.count()} 项")

    w._select_file(DEMO)
    check("文件已被选中", w.file_list.currentRow() == 0)
    check("选中后进入加载态",
          getattr(w, "_pending_path", None) == DEMO,
          f"pending={getattr(w, '_pending_path', None)}")

    # 等解析完成
    QTimer.singleShot(300, check_loaded)


def check_loaded():
    w = state["w"]
    if w.current is None:
        # 还在解析，再等
        state["tries"] = state.get("tries", 0) + 1
        if state["tries"] < 100:
            QTimer.singleShot(300, check_loaded)
            return
        check("解析在超时前完成", False, "等了 30 秒仍未完成")
        stage_cache()
        return

    check("已自动加载 MSData", True, w.current.label)
    check("已绘制 BPC（有 axes）", len(w.fig_chrom.axes) >= 1,
          f"{len(w.fig_chrom.axes)} axes")

    title = w.fig_chrom.axes[0].get_title(loc="left")
    check("图标题是 BPC", "BPC" in title, f"[{title}]")
    check("RT 范围正常", w.current.rt_max > 1,
          f"{w.current.rt_min:.2f}-{w.current.rt_max:.2f} min")
    check("MS2 覆盖标记已建立", len(w._ms2_markers) > 0,
          f"{len(w._ms2_markers)} 个")
    check("状态栏反映已加载",
          os.path.basename(DEMO) in w.status.text() or "MS1" in w.status.text(),
          f"[{w.status.text()[:60]}]")

    stage_cache()


def stage_cache():
    section("测试 3：重复选中已加载文件命中缓存")
    w = state["w"]
    if w.current is None:
        check("缓存测试（前置未完成）", False, "跳过")
        stage_fail_hint()
        return

    first_id = id(w.current)
    w.file_list.setCurrentRow(-1)
    app.processEvents()
    w._select_file(DEMO)
    app.processEvents()
    check("复用同一个 MSData 对象（未重新解析）",
          id(w.current) == first_id,
          "同一对象" if id(w.current) == first_id else "被重建了")

    stage_fail_hint()


def stage_fail_hint():
    section("测试 4：损坏文件解析失败时给出可操作提示")

    captured = {}
    orig = msviewer_app.QMessageBox.critical

    def fake(parent, title, text):
        captured["title"] = title
        captured["text"] = text
        return 0

    msviewer_app.QMessageBox.critical = staticmethod(fake)
    try:
        state["w"]._on_load_failed(
            "XMLSyntaxError: Extra content at the end of the document, line 178029")
        txt = captured.get("text", "")
        check("提示说明文件不完整", "不完整" in txt)
        check("提示给出解决办法（重新转换）", "转换 raw" in txt)
        check("提示保留原始错误信息", "Extra content" in txt)
    finally:
        msviewer_app.QMessageBox.critical = orig

    stage_convert_loaded()


def stage_convert_loaded():
    section("测试 5：转换成功后的自动加载 _on_convert_loaded")

    w2 = MSViewerWindow()
    w2.show()
    state["w2"] = w2
    check("新窗口初始无当前文件", w2.current is None)

    # 模拟转换产出（用 demo 冒充转换结果）
    w2._on_convert_loaded([DEMO])
    check("转换结果已加入列表", w2.file_list.count() == 1,
          f"{w2.file_list.count()} 项")
    QTimer.singleShot(300, check_convert_loaded)


def check_convert_loaded():
    w2 = state["w2"]
    if w2.current is None:
        state["tries2"] = state.get("tries2", 0) + 1
        if state["tries2"] < 100:
            QTimer.singleShot(300, check_convert_loaded)
            return
        check("转换后自动加载完成", False, "超时")
        finish()
        return

    check("转换后自动加载完成", True, w2.current.label)
    check("转换后自动画 BPC", len(w2.fig_chrom.axes) >= 1)
    finish()


def finish():
    section(f"结果: {PASS} PASS / {FAIL} FAIL  (共 {PASS + FAIL} 项)")
    if FAILED:
        print("失败项:")
        for x in FAILED:
            print(f"  - {x}")
    print("=" * 72)
    for k in ("w", "w2"):
        win = state.get(k)
        if win is not None:
            try:
                win.close()
            except Exception:
                pass
    QTimer.singleShot(200, app.quit)


QTimer.singleShot(50, stage_add_and_load)
app.exec()
sys.exit(0 if FAIL == 0 else 1)
