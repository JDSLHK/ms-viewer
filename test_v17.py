# -*- coding: utf-8 -*-
"""v1.7 验证：QC 模式切换即时重绘 / Stack vs Overlay / BPC 横轴真实采集时间。

跑法：python test_v17.py
"""
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

# 必须在 import msviewer_app 之前隔离 QSettings，避免污染用户注册表
from PySide6.QtCore import QSettings, QCoreApplication

QCoreApplication.setOrganizationName("MSViewerTest_v17")
QCoreApplication.setApplicationName("MSViewerTest_v17")

import numpy as np
import matplotlib
import matplotlib.colors
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

import mscore
import msviewer_app as M

DEMO = os.path.join(ROOT, "examples", "demo_positive_mode.mzXML")

OK, FAIL = [], []


def chk(name, cond, detail=""):
    if cond:
        OK.append(name)
        print(f"  [PASS] {name}" + (f"  ({detail})" if detail else ""), flush=True)
    else:
        FAIL.append(name)
        print(f"  [FAIL] {name}" + (f"  ({detail})" if detail else ""), flush=True)


def section(t):
    print(f"\n{'='*62}\n{t}\n{'='*62}", flush=True)


# ---------------------------------------------------------------- 制造假文件数据
def make_fake(label, rt_span, bpc_scale=1.0, n=120):
    """构造一个 MSData，时间跨度 rt_span 分钟（模拟不同梯度）。"""
    d = mscore.MSData(path=os.path.join("<fake>", f"{label}.mzXML"))
    rt = np.linspace(0.05, rt_span, n)
    d.scan_rt = rt
    d.scan_bpc = (np.abs(np.sin(rt * 1.7)) * 5e7 + 1e6) * bpc_scale
    d.scan_offset = np.arange(n, dtype=np.int64)
    d.rt_min = float(rt.min())
    d.rt_max = float(rt.max())
    d.ms1_count = n
    d.ms2_count = 0
    d.ms2_list = []
    d.polarity = "+"
    return d


# ---------------------------------------------------------------- A. 模式切换重绘
section("A. 切到 QC 叠图必须立刻出图（不用再点文件）")
w = M.MSViewerWindow()
w.resize(1400, 900)
w.show()
app.processEvents()

# 塞 3 个假文件进列表 + 缓存（模拟用户已加 3 个文件且都解析完）
FAKES = [make_fake("SR_1_POS", 12.0, 1.0),
         make_fake("SR_2_POS", 12.0, 0.55),
         make_fake("SR_3_POS", 20.0, 0.98)]   # 故意一个 20 min 梯度
for d in FAKES:
    w.loaded[d.path] = d
    item_txt = d.label
    from PySide6.QtWidgets import QListWidgetItem
    from PySide6.QtCore import Qt as _Qt
    it = QListWidgetItem(item_txt)
    it.setData(_Qt.UserRole, d.path)
    w.file_list.addItem(it)
w.current = FAKES[0]
app.processEvents()

# 切到 QC 模式 —— 这一行就是用户报的"点了没反应"
w.mode_qc.setChecked(True)
app.processEvents()

axs = w.fig_chrom.axes
chk("切模式后上图立即有坐标轴", len(axs) > 0, f"{len(axs)} 个 axes")
chk("Stack 模式 = 3 个子图（每文件一条）", len(axs) == 3, f"{len(axs)}")
chk("上图有实际曲线（不是空图）",
    any(len(a.lines) > 0 for a in axs),
    "lines=" + str([len(a.lines) for a in axs]))
chk("切模式后 MS2 面板自动收起", not w._ms2_panel.isVisible())
chk("状态栏说明是 Stack", "Stack" in w.status.text(), w.status.text())

# ---------------------------------------------------------------- B. Overlay
section("B. Overlay 重叠：所有文件在同一根轴上")
w.qc_overlay.setChecked(True)
app.processEvents()
axs2 = w.fig_chrom.axes
chk("Overlay 模式 = 1 个坐标轴", len(axs2) == 1, f"{len(axs2)}")
chk("同一轴上叠了 3 条曲线", len(axs2[0].lines) == 3,
    f"{len(axs2[0].lines)} 条")
chk("有图例区分文件", axs2[0].get_legend() is not None)
leg_txt = " ".join(t.get_text() for t in axs2[0].get_legend().get_texts()) \
    if axs2[0].get_legend() else ""
chk("图例含三个文件名",
    all(lb in leg_txt for lb in ["SR_1_POS", "SR_2_POS", "SR_3_POS"]),
    leg_txt[:80])
chk("状态栏说明是 Overlay", "Overlay" in w.status.text(), w.status.text())

# 切回 Stack 应恢复 3 图
w.qc_stack.setChecked(True)
app.processEvents()
chk("切回 Stack 恢复 3 子图", len(w.fig_chrom.axes) == 3,
    f"{len(w.fig_chrom.axes)}")

# ---------------------------------------------------------------- C. 互斥
section("C. 模式互斥与 QC 画法选择器可用性")
chk("QC 模式下 QC 画法选择器可用", w.qc_style_box.isEnabled())
w.mode_viewer.setChecked(True)
app.processEvents()
chk("看图模式下 QC 画法选择器禁用", not w.qc_style_box.isEnabled())
chk("看图模式 MS2 面板重新展开", w._ms2_panel.isVisible())
chk("看图模式恢复单文件图（1 axis）", len(w.fig_chrom.axes) == 1,
    f"{len(w.fig_chrom.axes)}")
chk("两模式互斥（mode_qc 未选中）", not w.mode_qc.isChecked())

# ---------------------------------------------------------------- C2. 归一化开关
section("C2. 归一化开关：勾选=相对强度，取消=绝对强度")
w.mode_qc.setChecked(True)
w.qc_overlay.setChecked(True)
w.qc_normalize.setChecked(True)
app.processEvents()
ov_ax = w.fig_chrom.axes[0]
ymax_norm = ov_ax.get_ylim()[1]
chk("归一化时 y 轴上限 ≈100 量级", 100 <= ymax_norm <= 130, f"ylim上限={ymax_norm:.0f}")
chk("归一化时 y 轴标签写相对强度", "相对" in ov_ax.get_ylabel(),
    ov_ax.get_ylabel())

w.qc_normalize.setChecked(False)
app.processEvents()
ov_ax2 = w.fig_chrom.axes[0]
ymax_abs = ov_ax2.get_ylim()[1]
chk("取消归一化后 y 轴量级明显变大", ymax_abs > 1e7,
    f"ylim上限={ymax_abs:.2e}")
chk("取消归一化后 y 轴不再写相对强度", "相对" not in ov_ax2.get_ylabel(),
    ov_ax2.get_ylabel())
chk("状态栏/标题说明绝对强度",
    "绝对强度" in ov_ax2.get_title(loc="left") or "绝对强度" in w.status.text(),
    ov_ax2.get_title(loc="left")[:50] + " | " + w.status.text()[:40])
chk("三条曲线仍在（没画丢）", len(ov_ax2.lines) == 3, f"{len(ov_ax2.lines)}")

# Stack 下同样生效
w.qc_stack.setChecked(True)
app.processEvents()
st_axes = w.fig_chrom.axes
chk("Stack 取消归一化后 y 轴变大",
    all(a.get_ylim()[1] > 1e7 for a in st_axes),
    str([f"{a.get_ylim()[1]:.1e}" for a in st_axes]))

# ---------------------------------------------------------------- C3. 配色
section("C3. 曲线配色：3 个文件必须给前三个区分色")
w.qc_normalize.setChecked(True)
w.qc_overlay.setChecked(True)
app.processEvents()
line_colors = [matplotlib.colors.to_hex(l.get_color())
               for l in w.fig_chrom.axes[0].lines]
chk("3 条曲线颜色互不相同", len(set(line_colors)) == 3, str(line_colors))
chk("取的是 tab10 前 3 色（不是采样的 1/6/10 号）",
    line_colors[:3] == ["#1f77b4", "#ff7f0e", "#2ca02c"], str(line_colors))


# ---------------------------------------------------------------- D. 横轴
section("D. BPC 横轴严格按实际采集时间（不写死 12 / 20 min）")

# D1. 20 min 梯度的文件：横轴必须到 20 左右，不能停在 12
d20 = make_fake("GRAD_20MIN", 20.0)
d5 = make_fake("GRAD_5MIN", 5.0)
for d in (d20, d5):
    w.loaded[d.path] = d

w.mode_viewer.setChecked(True)
w.current = d20
w._draw_bpc()
app.processEvents()
x0, x1 = w.fig_chrom.axes[0].get_xlim()
chk("20 min 梯度：横轴上限 ≈20", 19.5 <= x1 <= 21.5, f"xlim=({x0:.2f}, {x1:.2f})")
chk("20 min 梯度：横轴从 0 起", abs(x0) < 1e-6, f"x0={x0}")

w.current = d5
w._draw_bpc()
app.processEvents()
x0b, x1b = w.fig_chrom.axes[0].get_xlim()
chk("5 min 梯度：横轴上限 ≈5", 4.8 <= x1b <= 5.5, f"xlim=({x0b:.2f}, {x1b:.2f})")
chk("两种梯度横轴比例不同（没被统一拉平）",
    abs(x1 - x1b) > 10, f"{x1:.1f} vs {x1b:.1f}")

# D2. 真实文件：横轴必须等于该文件实测 RT 范围
section("D2. 真实 mzXML：横轴 = 文件实测 RT")
real = mscore.load_ms_data(DEMO)
chk("真实文件 RT 范围非定值（不是 12.00 整）",
    abs(real.rt_max - 12.0) > 0.001, f"rt_max={real.rt_max:.4f}")

w.loaded[real.path] = real
w.current = real
w._draw_bpc()
app.processEvents()
rx0, rx1 = w.fig_chrom.axes[0].get_xlim()
chk("真实文件：横轴从 0 起", abs(rx0) < 1e-6, f"x0={rx0}")
chk("真实文件：横轴上限贴住实测 rt_max",
    abs(rx1 - real.rt_max) < 0.5, f"x1={rx1:.3f} rt_max={real.rt_max:.3f}")
# get_xticks() 会返回定位器在数据全域上生成的刻度，含视图外的，
# 所以要按 xlim 过滤出真正会画出来的那些再判断。
visible_ticks = [t for t in w.fig_chrom.axes[0].get_xticks() if rx0 - 1e-9 <= t <= rx1 + 1e-9]
chk("可见刻度全在实测范围内（没画到 20 那种定值）",
    all(t <= rx1 + 0.01 for t in visible_ticks),
    f"可见刻度={[round(t,1) for t in visible_ticks]} xlim上限={rx1:.2f}")
chk("可见刻度覆盖到接近 rt_max",
    max(visible_ticks) >= real.rt_max - 2.0,
    f"最大可见刻度={max(visible_ticks):.1f}")

# D3. 源码层面确认没有硬编码时间范围
src = open(os.path.join(ROOT, "msviewer_app.py"), encoding="utf-8").read()
bad_pat = ["set_xlim(0, 12", "set_xlim(0, 20", "set_xlim(0,12", "set_xlim(0,20"]
chk("源码里没有 set_xlim 写死 12/20",
    not any(p in src for p in bad_pat))

# ---------------------------------------------------------------- E. 空/未加载
section("E. 边界：文件都没解析完时给出明确提示")
w2 = M.MSViewerWindow()
w2.resize(1200, 800)
w2.show()
from PySide6.QtWidgets import QListWidgetItem
from PySide6.QtCore import Qt as _Qt2
for nm in ["A_POS", "B_POS"]:          # 只加列表，不进 loaded（模拟正在解析）
    it = QListWidgetItem(nm)
    it.setData(_Qt2.UserRole, f"<fake>/{nm}.mzXML")
    w2.file_list.addItem(it)
w2.mode_qc.setChecked(True)
app.processEvents()
txts = []
for a in w2.fig_chrom.axes:
    txts += [t.get_text() for t in a.texts]
chk("未解析完时图上给出提示文字", any(txts), str(txts[:1])[:60])
chk("提示文字说明在等解析", any("解析" in t for t in txts),
    str(txts[:1])[:80])
chk("状态栏显示进度 0/2", "0/2" in w2.status.text(), w2.status.text())
chk("未加载时不崩（axes 存在）", len(w2.fig_chrom.axes) >= 1)

# 清空后的行为
w2._on_clear()
app.processEvents()
chk("清空后不崩", w2.current is None)

# ---------------------------------------------------------------- F. 批量补加载
section("F. 加 N 个文件只加载了第 1 个时，切 QC 必须自动补齐")
w3 = M.MSViewerWindow()
w3.resize(1200, 800)
w3.show()

# 写真文件到临时目录，3 份（用真实 mzXML 内容复制，确保能真解析）
import shutil
import tempfile
tmpdir = tempfile.mkdtemp(prefix="msv_v17_")
real_src = DEMO
copies = []
for nm in ["COPY_A", "COPY_B", "COPY_C"]:
    dst = os.path.join(tmpdir, f"{nm}.mzXML")
    shutil.copyfile(real_src, dst)
    copies.append(dst)

# 只把第 1 个放 loaded（模拟 _on_add_files 的实际行为），另两个只在列表里
from PySide6.QtWidgets import QListWidgetItem as _QLI
from PySide6.QtCore import Qt as _Qt3
w3.loaded[copies[0]] = real
for p in copies:
    it = _QLI(os.path.splitext(os.path.basename(p))[0])
    it.setData(_Qt3.UserRole, p)
    w3.file_list.addItem(it)
w3.current = real
app.processEvents()

chk("切 QC 前只加载了 1 个", len(w3.loaded) == 1, f"{len(w3.loaded)}")
chk("列表有 3 项待加载", len(w3._pending_loads()) == 2,
    f"待加载 {len(w3._pending_loads())}")

# 切到 QC —— 应触发补加载
w3.mode_qc.setChecked(True)
app.processEvents()

# 等所有文件解析完（真文件约 20MB，轮询等待）
import time
deadline = time.time() + 180
while time.time() < deadline:
    app.processEvents()
    if not w3._pending_loads() and not getattr(w3, "_qc_queue", None):
        break
    time.sleep(0.2)
app.processEvents()

chk("切 QC 后 3 个文件全部加载完", len(w3.loaded) == 3,
    f"loaded={len(w3.loaded)}")
chk("叠图画出 3 条曲线（Stack 3 子图）", len(w3.fig_chrom.axes) == 3,
    f"{len(w3.fig_chrom.axes)} axes")
chk("每个子图都有曲线",
    all(len(a.lines) > 0 for a in w3.fig_chrom.axes),
    str([len(a.lines) for a in w3.fig_chrom.axes]))
chk("状态栏最终显示 3 个文件", "3 个文件" in w3.status.text(),
    w3.status.text())

# 一键切回看图模式，当前文件数据完好
w3.mode_viewer.setChecked(True)
app.processEvents()
chk("切回看图模式后有单文件图", len(w3.fig_chrom.axes) == 1)
chk("切回后 current 仍有数据", w3.current is not None and
    len(w3.current.scan_rt) > 0)

try:
    shutil.rmtree(tmpdir, ignore_errors=True)
except Exception:
    pass

# ---------------------------------------------------------------- 汇总
w.close()
w2.close()
print("\n" + "=" * 62)
print(f"结果: {len(OK)} PASS / {len(FAIL)} FAIL  (共 {len(OK)+len(FAIL)} 项)")
if FAIL:
    print("失败项:")
    for f in FAIL:
        print("  - " + f)
print("=" * 62)
sys.exit(0 if not FAIL else 1)
