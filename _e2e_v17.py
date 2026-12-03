# -*- coding: utf-8 -*-
"""v1.7 端到端：像用户那样加 3 个真实文件 -> 只加载第1个 -> 切 QC 叠图。

这是用户报的场景复现：3 个文件都在列表里，但只有第一份被解析，
切 QC 后应当自动把其余 2 个补齐并画出完整的 3 条曲线。
"""
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from PySide6.QtCore import QCoreApplication, Qt
QCoreApplication.setOrganizationName("MSViewerE2E_v17")
QCoreApplication.setApplicationName("MSViewerE2E_v17")

from PySide6.QtWidgets import QApplication, QListWidgetItem

app = QApplication.instance() or QApplication([])
import mscore
import msviewer_app as M

DEMO = os.path.join(ROOT, "examples", "demo_positive_mode.mzXML")
# 测试产物别写进 docs/screenshots —— 那是要提交的文档配图目录。
# 之前就是这里把一堆孤儿截图塞进仓库的。docs/_e2e_out 已被 .gitignore 忽略。
OUT = os.path.join(ROOT, "docs", "_e2e_out")
os.makedirs(OUT, exist_ok=True)

OK, FAIL = [], []


def chk(n, c, d=""):
    (OK if c else FAIL).append(n)
    print(("  [PASS] " if c else "  [FAIL] ") + n + (f"  ({d})" if d else ""),
          flush=True)


# 造 3 份真实可解析的文件
tmpdir = tempfile.mkdtemp(prefix="msv17_e2e_")
names = ["SR_1_POS", "SR_2_POS", "SR_3_POS"]
paths = []
for nm in names:
    p = os.path.join(tmpdir, f"{nm}.mzXML")
    shutil.copyfile(DEMO, p)
    paths.append(p)
print(f"准备 3 份副本于 {tmpdir}", flush=True)

w = M.MSViewerWindow()
w.resize(1420, 900)
w.show()
app.processEvents()

# 模拟 _on_add_files：全部加进列表，但只加载第一个
first = mscore.load_ms_data(paths[0])
w.loaded[paths[0]] = first
for p in paths:
    it = QListWidgetItem(os.path.splitext(os.path.basename(p))[0])
    it.setData(Qt.UserRole, p)
    w.file_list.addItem(it)
w.file_list.setCurrentRow(0)
w.current = first
w._after_load(first)
app.processEvents()

print("\n--- 用户场景：3 个文件只解析了 1 个 ---", flush=True)
chk("列表 3 项", w.file_list.count() == 3, f"{w.file_list.count()}")
chk("只解析了 1 个", len(w.loaded) == 1, f"{len(w.loaded)}")
chk("待补加载 2 个", len(w._pending_loads()) == 2,
    f"{len(w._pending_loads())}")

print("\n--- 点「QC 叠图」 ---", flush=True)
t0 = time.time()
w.mode_qc.setChecked(True)
app.processEvents()

# 等队列跑完
deadline = time.time() + 300
while time.time() < deadline:
    app.processEvents()
    if not getattr(w, "_qc_queue", None) and not w._pending_loads():
        break
    time.sleep(0.2)
app.processEvents()
elapsed = time.time() - t0

chk("3 个文件全部补齐", len(w.loaded) == 3, f"loaded={len(w.loaded)}")
chk("画出 3 个子图", len(w.fig_chrom.axes) == 3,
    f"{len(w.fig_chrom.axes)} axes")
chk("每条都有曲线", all(len(a.lines) > 0 for a in w.fig_chrom.axes),
    str([len(a.lines) for a in w.fig_chrom.axes]))
chk("横轴按真实采集时间（≈12min，不是定值 20）",
    11.0 < w.fig_chrom.axes[0].get_xlim()[1] < 13.0,
    f"xlim上限={w.fig_chrom.axes[0].get_xlim()[1]:.2f}")
chk("补加载耗时合理（<120s）", elapsed < 120, f"{elapsed:.1f}s")
print(f"  状态栏: {w.status.text()!r}", flush=True)

# 截图 Stack
app.processEvents()
w.grab().save(os.path.join(OUT, "14_qc_stack_3files_real.png"))
print("  saved 14_qc_stack_3files_real.png", flush=True)

# 切 Overlay 截图
w.qc_overlay.setChecked(True)
app.processEvents()
time.sleep(0.3)
app.processEvents()
chk("Overlay 3 条线", len(w.fig_chrom.axes[0].lines) == 3,
    f"{len(w.fig_chrom.axes[0].lines)}")
w.grab().save(os.path.join(OUT, "15_qc_overlay_3files_real.png"))
print("  saved 15_qc_overlay_3files_real.png", flush=True)

# 切回看图
w.mode_viewer.setChecked(True)
app.processEvents()
chk("切回看图模式正常", len(w.fig_chrom.axes) == 1)

w.close()
shutil.rmtree(tmpdir, ignore_errors=True)

print("\n" + "=" * 62)
print(f"结果: {len(OK)} PASS / {len(FAIL)} FAIL  (共 {len(OK)+len(FAIL)} 项)")
print("=" * 62)
sys.exit(0 if not FAIL else 1)
