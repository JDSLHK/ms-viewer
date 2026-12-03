"""test_v15.py - MS2 图形细节 + peak list 导出

用户反馈（2026-12-01 傍晚）：
  1. 二级谱图的棒子跟横坐标轴有距离，没落在轴上
  2. 图上 m/z 要显示 4 位小数
  3. 保存要能存谱图，也要能存 peak list

根因：
  1. _draw_ms2 从没调过 set_ylim，matplotlib 自动缩放留 5% margin，
     y 轴下限变成负数（如 -1e5），谱棒从半空中长出来
  2. annotate 用的是 .3f
  3. 原来只有「导出当前图 PNG」，且只存上图（色谱），根本没导过 MS2

覆盖：
  A. y 轴下限恒为 0、谱棒起点为 0、刻度不含负值
  B. m/z 标注 4 位小数、无 3 位遗留
  C. scan 角标在坐标区上方（不遮挡峰标注）
  D. peak list 四种格式（txt/csv/mgf/msp）内容与格式正确
  E. 单张 vs 全部导出、相对强度、空谱不崩
  F. 导出入口存在（菜单项 / 右键菜单 handler）

注意：本测试切到 JDSLHK_TEST QSettings 命名空间，绝不污染用户真实配置。
"""

import os
import re
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ["QT_API"] = "pyside6"
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings

import msviewer_app as M
import mscore

# --- 隔离 QSettings ---
_REAL_ORG = M.SETTINGS_ORG
_REAL_APP = M.SETTINGS_APP
M.SETTINGS_ORG = _REAL_ORG + "_TEST"
M.SETTINGS_APP = _REAL_APP + "_TEST"

app = QApplication.instance() or QApplication(sys.argv)

PASS = FAIL = 0
FAILED = []
TMP = tempfile.mkdtemp(prefix="msv15_")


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


def make_spec(scan=4627, prec=328.2104, rt=6.842, ce=35.0):
    return mscore.MS2Spectrum(
        rt=rt, precursor_mz=prec,
        mz=np.array([70.06535, 72.04439, 88.02176, 99.05531, 116.07080]),
        intensity=np.array([1.2e5, 8.3e3, 4.1e4, 2.2e4, 6.5e5]),
        scan_num=scan, collision_energy=ce)


# ===========================================================================
section("A. y 轴下限为 0（谱棒落在横坐标轴上）")

w = M.MSViewerWindow()
w.show()
app.processEvents()

spec = make_spec()
w._draw_ms2(spec)
app.processEvents()

ax = w.fig_ms2.axes[0]
y0, y1 = ax.get_ylim()
check("y 轴下限严格等于 0", y0 == 0.0, f"ylim=({y0}, {y1:.0f})")
check("y 轴上限定大于 0", y1 > 0, f"{y1:.0f}")

# 谱棒起点
if ax.collections:
    segs = ax.collections[0].get_segments()
    base_ys = [min(s[0][1], s[1][1]) for s in segs]
    check("所有谱棒起点都在 y=0", all(abs(b) < 1e-9 for b in base_ys),
          f"{len(base_ys)} 根棒，最低 {min(base_ys)}")

# 刻度不含负值
ticks = list(ax.get_yticks())
check("y 轴刻度不含负值", all(t >= 0 for t in ticks), f"{[round(t) for t in ticks]}")

# 关闭对数/自动缩放后仍为 0
ax.relim()
ax.autoscale()
check("autoscale 后下限仍是 0（set_ylim 生效）", ax.get_ylim()[0] == 0.0,
      f"{ax.get_ylim()}")


# ===========================================================================
section("B. m/z 标注 4 位小数")


def mz_labels(axis):
    out = []
    for t in axis.texts:
        s = t.get_text()
        if re.fullmatch(r"\d+\.\d+", s):
            out.append(s)
    return out


w._draw_ms2(make_spec(scan=1001))
app.processEvents()
labels = mz_labels(w.fig_ms2.axes[0])
check("存在 m/z 标注", len(labels) > 0, f"{labels}")
check("全部是 4 位小数",
      all(re.fullmatch(r"\d+\.\d{4}", s) for s in labels), f"{labels}")
check("没有 3 位小数的遗留",
      not any(re.fullmatch(r"\d+\.\d{3}", s) for s in labels), f"{labels}")

# 高精度数据也不能被截断成 3 位
precise = mscore.MS2Spectrum(
    rt=5.0, precursor_mz=500.1234,
    mz=np.array([100.12345, 200.98765, 300.55555]),
    intensity=np.array([1e5, 5e5, 2e5]), scan_num=2002)
w._draw_ms2(precise)
app.processEvents()
lab2 = mz_labels(w.fig_ms2.axes[0])
check("4 位小数正确舍入",
      "100.1235" in lab2 or "100.1234" in lab2, f"{lab2}")
check("5 位原始数据不丢精度", any(len(s.split(".")[1]) == 4 for s in lab2), f"{lab2}")


# ===========================================================================
section("C. scan 角标位置（不遮挡峰标注）")

w._draw_ms2(make_spec())
app.processEvents()
ax = w.fig_ms2.axes[0]
scan_texts = [t for t in ax.texts if t.get_text().startswith("scan ")]
check("有 scan 角标", len(scan_texts) == 1,
      scan_texts[0].get_text() if scan_texts else "无")
if scan_texts:
    tx, ty = scan_texts[0].get_position()
    check("角标放在坐标区上边界之外（ty > 1.0）", ty > 1.0, f"position=({tx}, {ty})")
    check("角标贴右侧", tx > 0.95, f"x={tx}")
    check("角标不裁剪（clip_on=False）", scan_texts[0].get_clip_on() is False)


# ===========================================================================
section("D. peak list 四种格式")

sp = make_spec()
stems = {}
for fmt in ("txt", "csv", "mgf", "msp"):
    p = os.path.join(TMP, f"single.{fmt}")
    mscore.save_peaklist(p, sp, fmt=fmt, source=r"D:\data\sample.mzXML")
    stems[fmt] = open(p, encoding="utf-8").read()
    check(f"{fmt} 文件已生成且非空", os.path.getsize(p) > 0,
          f"{os.path.getsize(p)} 字节")

# TXT
txt = stems["txt"]
check("TXT 含 scan 号", "scan: 4627" in txt)
check("TXT 含 precursor 6 位小数", "328.210400" in txt)
check("TXT 含 source 路径", "sample.mzXML" in txt)
check("TXT 含表头 m/z / intensity / relative",
      "m/z" in txt and "intensity" in txt and "relative" in txt)
check("TXT 峰数与实际一致", txt.count("\n") >= 5 + len(sp.mz), "")
data_lines = [l for l in txt.splitlines()
              if l.strip() and not l.startswith("#")]
check("TXT 数据行数 = 峰数", len(data_lines) == len(sp.mz),
      f"{len(data_lines)} vs {len(sp.mz)}")
first = data_lines[0].split()
check("TXT m/z 6 位小数", re.fullmatch(r"\d+\.\d{6}", first[0]), first[0])

# CSV
csv = stems["csv"]
lines = csv.strip().splitlines()
check("CSV 表头字段齐全",
      lines[0] == "scan_num,precursor_mz,rt_min,collision_energy,mz,intensity,relative_pct",
      lines[0])
check("CSV 行数 = 峰数 + 1", len(lines) == len(sp.mz) + 1, f"{len(lines)}")
check("CSV 每行 7 列", all(len(l.split(",")) == 7 for l in lines), "")
check("CSV 含 scan 号", lines[1].startswith("4627,"), lines[1][:40])

# MGF
mgf = stems["mgf"]
check("MGF 有 BEGIN IONS", "BEGIN IONS" in mgf)
check("MGF 有 END IONS", "END IONS" in mgf)
check("MGF 含 PEPMASS", "PEPMASS=328.210400" in mgf)
check("MGF 含 CHARGE", "CHARGE=1" in mgf)
check("MGF 含 RTINSECONDS（秒）", "RTINSECONDS=410.520" in mgf)
check("MGF 含 SCANS", "SCANS=4627" in mgf)
check("MGF TITLE 含源文件名", "sample" in mgf.lower(), "")

# MGF 用相对强度，基峰必须是 100
peak_lines = [l for l in mgf.splitlines()
              if re.fullmatch(r"\d+\.\d+ \d+\.\d+", l.strip())]
check("MGF 峰行数 = 峰数", len(peak_lines) == len(sp.mz), f"{len(peak_lines)}")
if peak_lines:
    rels = [float(l.split()[1]) for l in peak_lines]
    check("MGF 基峰相对强度 = 100", abs(max(rels) - 100.0) < 1e-6, f"{max(rels)}")

# MSP
msp = stems["msp"]
check("MSP 含 Name", "Name: " in msp)
check("MSP 含 Num Peaks", f"Num Peaks: {len(sp.mz)}" in msp)
check("MSP 含 PrecursorMZ", "PrecursorMZ: 328.210400" in msp)
check("MSP 峰行用 tab 分隔",
      any("\t" in l for l in msp.splitlines() if re.match(r"\d", l)))


# ===========================================================================
section("E. 单张 / 全部 / 边界")

# 多张 -> 一个文件，靠 scan_num 区分
multi = [make_spec(scan=1, rt=1.0), make_spec(scan=2, rt=2.0)]
p = os.path.join(TMP, "multi.csv")
mscore.save_peaklist(p, multi, fmt="csv")
mm = open(p, encoding="utf-8").read()
check("多张 CSV 行数 = 两倍峰数 + 1",
      len(mm.strip().splitlines()) == len(sp.mz) * 2 + 1, "")
check("多张 CSV 含两个 scan 号",
      any(l.startswith("1,") for l in mm.splitlines())
      and any(l.startswith("2,") for l in mm.splitlines()),
      f"{sorted({l.split(',')[0] for l in mm.strip().splitlines()[1:]})}")

p = os.path.join(TMP, "multi.mgf")
mscore.save_peaklist(p, multi, fmt="mgf")
mg = open(p, encoding="utf-8").read()
check("多张 MGF 有两个 BEGIN IONS", mg.count("BEGIN IONS") == 2, "")
check("多张 MGF 有两个 END IONS", mg.count("END IONS") == 2, "")

# 空谱不能崩
empty = mscore.MS2Spectrum(rt=0.0, precursor_mz=100.0,
                          mz=np.array([]), intensity=np.array([]), scan_num=9)
check("空谱 peaklist_rows 返回空", mscore.peaklist_rows(empty) == [])
for fmt in ("txt", "csv", "mgf", "msp"):
    try:
        q = os.path.join(TMP, f"empty.{fmt}")
        mscore.save_peaklist(q, empty, fmt=fmt)
        ok = os.path.exists(q)
    except Exception:
        ok = False
    check(f"空谱导出 {fmt} 不崩", ok)

# 相对强度计算
rows = mscore.peaklist_rows(sp)
check("相对强度最大值 = 100", abs(max(r[2] for r in rows) - 100.0) < 1e-6,
      f"{max(r[2] for r in rows):.4f}")
check("相对强度与强度成比例",
      abs(rows[0][2] / rows[4][2] - rows[0][1] / rows[4][1]) < 1e-6, "")

# min_frac 过滤
filt = mscore.peaklist_rows(sp, min_frac=0.05)     # 低于基峰 5% 的丢掉
check("min_frac 能过滤小峰", len(filt) < len(rows),
      f"{len(rows)} -> {len(filt)}")
check("过滤后基峰仍在", any(abs(r[2] - 100.0) < 1e-9 for r in filt), "")


# ===========================================================================
section("F. 导出入口")

# 菜单项
menus = []
for m in w.menuBar().findChildren(type(w.menuBar().addMenu("x"))):
    for a in m.actions():
        menus.append(a.text())
check("菜单有「导出 peak list（当前 MS2 谱）」",
      any("peak list（当前 MS2" in t for t in menus), f"{menus[-4:]}")
check("菜单有「导出 peak list（该 m/z 全部 MS2）」",
      any("全部 MS2" in t for t in menus), "")
check("菜单有「导出图片」", any("导出图片" in t for t in menus), "")

# 方法存在
for meth in ("_on_export_peaklist_current", "_on_export_peaklist_all",
             "_save_ms2_figure", "_on_ms2_context_menu", "_cur_ms2"):
    check(f"方法 {meth} 存在", hasattr(w, meth))

# 右键菜单已挂到 MS2 画布
check("MS2 画布启用了自定义右键菜单",
      w.canvas_ms2.contextMenuPolicy() == M.Qt.CustomContextMenu, "")

# _cur_ms2 状态
w._ms2_specs = []
w._ms2_idx = -1
check("无 MS2 时 _cur_ms2 返回 None", w._cur_ms2() is None)
w._ms2_specs = [spec, make_spec(scan=2)]
w._ms2_idx = 1
check("有 MS2 时 _cur_ms2 返回当前张", w._cur_ms2().scan_num == 2)
w._ms2_idx = 99
check("索引越界时 _cur_ms2 安全返回 None", w._cur_ms2() is None)


# ===========================================================================
section(f"结果: {PASS} PASS / {FAIL} FAIL  (共 {PASS + FAIL} 项)")
if FAILED:
    print("失败项:")
    for x in FAILED:
        print(f"  - {x}")
print("=" * 72)

try:
    w.close()
except Exception:
    pass

# 清理测试命名空间
_s = QSettings(M.SETTINGS_ORG, M.SETTINGS_APP)
_s.clear()
_s.sync()
M.SETTINGS_ORG = _REAL_ORG
M.SETTINGS_APP = _REAL_APP

sys.exit(0 if FAIL == 0 else 1)
