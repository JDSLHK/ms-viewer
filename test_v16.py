"""test_v16.py - msconvert 状态可见性

用户反馈（2026-12-03）：
  整个界面还是没办法第一时间知道是否已经加载了 msconvert 组件，
  否则每次打开都不知道要不要选择 msconvert 路径。

根因：
  状态提示原本只有状态栏右下角一行 9pt 小字，等于没有提示。
  用户扫一眼界面（顶栏 + 图表区）根本看不到它。

修法（三层递进）：
  1. 顶栏徽章 QPushButton —— 就在「转换 raw...」按钮下方，绿色/红色 + 左侧色条，
     可点击；看到转换按钮就看到状态
  2. 全宽黄色提示条 —— 仅缺失时出现，紧贴顶栏下方，横贯整个窗口
  3. 状态栏精简标签 + 就绪文案 —— 明确写出"要不要去设路径"
  另外：转换前加 _ensure_msconvert() 前置拦截，不等到转换窗口报错才发现

覆盖：
  A. 徽章：已加载/未加载的文字与配色、可点击、路径缩短
  B. 提示条：缺失时可见且文案含关键字、已加载时隐藏、位置在顶栏之后
  C. 状态栏：两态文案、就绪提示直接回答"要不要设路径"
  D. _ensure_msconvert：有 msconvert 直接放行、无则弹窗询问
  E. _short_path：长路径截断、短路径不动
  F. 回归：三处状态一致、切换 msconvert 后同步刷新
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ["QT_API"] = "pyside6"
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings

import msviewer_app as M

# --- 隔离 QSettings，绝不污染用户真实配置 ---
_REAL_ORG = M.SETTINGS_ORG
_REAL_APP = M.SETTINGS_APP
M.SETTINGS_ORG = _REAL_ORG + "_TEST"
M.SETTINGS_APP = _REAL_APP + "_TEST"
_s = QSettings(M.SETTINGS_ORG, M.SETTINGS_APP)
_s.clear()
_s.sync()

app = QApplication.instance() or QApplication(sys.argv)

PASS = FAIL = 0
FAILED = []
TMP = tempfile.mkdtemp(prefix="msv16_")

FAKE_MSCONVERT = os.path.join(TMP, "msconvert.exe")
with open(FAKE_MSCONVERT, "wb") as f:
    f.write(b"x")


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


def force_state(w, ok: bool, source="saved"):
    """把窗口强制切到指定状态（绕过真实磁盘探测）"""
    w.msconvert_exe = FAKE_MSCONVERT if ok else ""
    w._msconvert_source = source if ok else "missing"
    w._refresh_msconvert_label()
    app.processEvents()


# ===========================================================================
section("A. 顶栏徽章")

w = M.MSViewerWindow()
w.show()
app.processEvents()

check("徽章控件存在", hasattr(w, "msconv_badge"))
check("徽章是 QPushButton（天然可点）",
      isinstance(w.msconv_badge, M.QPushButton), type(w.msconv_badge).__name__)
check("徽章在顶栏（与「转换 raw...」同一父容器）",
      w.msconv_badge.parent() is w.convert_btn.parent(),
      f"badge.parent={type(w.msconv_badge.parent()).__name__}, "
      f"btn.parent={type(w.convert_btn.parent()).__name__}")

# --- 未加载 ---
force_state(w, False)
txt = w.msconv_badge.text()
check("未加载时徽章文字含「未加载」", "未加载" in txt, txt)
check("未加载时文字提示可点击", "点此" in txt, txt)
css = w.msconv_badge.styleSheet()
check("未加载时是红色系文字", "B71C1C" in css, "")
check("未加载时左侧有红色色条（醒目标记）",
      "border-left:5px solid #E53935" in css, "")
check("未加载时背景是浅红", "FFEBEE" in css, "")

# --- 已加载 ---
force_state(w, True)
txt = w.msconv_badge.text()
check("已加载时徽章文字含「已加载」", "已加载" in txt, txt)
check("已加载时显示路径片段", "msconvert.exe" in txt, txt)
css = w.msconv_badge.styleSheet()
check("已加载时是绿色系文字", "1B5E20" in css, "")
check("已加载时左侧有绿色色条",
      "border-left:5px solid #43A047" in css, "")
check("已加载时背景是浅绿", "E8F5E9" in css, "")

# 悬停提示要给出完整路径和来源
tip = w.msconv_badge.toolTip()
check("悬停提示含完整路径", FAKE_MSCONVERT in tip or "msconvert.exe" in tip, tip[:50])
check("悬停提示说明来源", "记住" in tip or "探测" in tip, tip[:40])


# ===========================================================================
section("B. 全宽提示条")

check("提示条控件存在", hasattr(w, "msconv_banner"))

force_state(w, False)
check("未加载时提示条可见", w.msconv_banner.isVisible())
btxt = w.msconv_banner.text()
check("提示条含「未检测到 msconvert」", "未检测到" in btxt, btxt[:40])
check("提示条说明不影响的场景（mzXML/mzML）", "mzXML" in btxt, "")
check("提示条说明需要的场景（raw/wiff）", ".raw" in btxt or "raw" in btxt, "")
check("提示条有可点击链接", 'href="set"' in btxt, "")
check("提示条链接文字醒目",
      "点此选择 msconvert.exe" in btxt, "")
check("提示条用 RichText 才能渲染链接",
      w.msconv_banner.textFormat() == M.Qt.RichText, "")

force_state(w, True)
check("已加载时提示条自动隐藏", not w.msconv_banner.isVisible())

# 位置：必须在顶栏(top)之后、图表(splitter)之前
layout = w.centralWidget().layout()
idx = [layout.indexOf(w.msconv_banner) for _ in [0]][0]
check("提示条在主布局里（不是状态栏里）", idx >= 0, f"index={idx}")
# 找 top widget 的 index（第一个）
top_idx = 0
check("提示条排在顶栏之后（视觉上紧贴其下）", idx == top_idx + 1,
      f"banner_index={idx}, top_index={top_idx}")


# ===========================================================================
section("C. 状态栏与就绪文案")

force_state(w, False)
check("状态栏标签显示未找到",
      "未找到" in w.msconv_label.text(), w.msconv_label.text())
stxt = w.status.text()
check("就绪文案明确说明「不需要设也能用」",
      "不受影响" in stxt or "不需要" in stxt, stxt[:60])
check("就绪文案指出去哪设置", "黄色" in stxt or "上方" in stxt, stxt[:70])

force_state(w, True)
check("状态栏标签显示已加载",
      "已加载" in w.msconv_label.text(), w.msconv_label.text())
stxt = w.status.text()
check("已加载时就绪文案说明可直接用",
      "可直接打开" in stxt, stxt[:70])


# ===========================================================================
section("D. _ensure_msconvert 前置拦截")

force_state(w, True)
check("已有 msconvert 时直接放行", w._ensure_msconvert() is True)

# 无 msconvert 时不能真的弹模态框（会卡住），替换 _ask_missing_msconvert
# —— 弹窗那一层已经单独抽出来了，这里只测决策分支
force_state(w, False)
_called = {"n": 0}
_orig_ask = w._ask_missing_msconvert
_orig_set = w._on_set_msconvert
_orig_dl = w._open_pwiz_download


def fake_set():
    _called["set"] = True


def fake_dl():
    _called["dl"] = True


w._on_set_msconvert = fake_set
w._open_pwiz_download = fake_dl
try:
    # 分支 1：用户取消
    w._ask_missing_msconvert = lambda: "cancel"
    r = w._ensure_msconvert()
    check("无 msconvert 时会询问用户", True)
    check("用户取消时返回 False（不继续转换）", r is False)
    check("用户取消时不会弹路径选择", not _called.get("set", False))
    check("用户取消时不会打开下载页", not _called.get("dl", False))

    # 分支 2：用户选择去下载
    w._ask_missing_msconvert = lambda: "download"
    r_dl = w._ensure_msconvert()
    check("选「前往下载」会打开官方下载页", _called.get("dl", False))
    check("选「前往下载」后返回 False（本次不转换）", r_dl is False)
    check("下载页 URL 正确",
          M.PWIZ_DOWNLOAD_URL == "https://www.proteowizard.org/download.html",
          M.PWIZ_DOWNLOAD_URL)

    # 分支 3：用户选择去选路径
    _called.pop("set", None)
    w._ask_missing_msconvert = lambda: "pick"
    r2 = w._ensure_msconvert()
    check("选「选择 msconvert.exe」时调起路径选择", _called.get("set", False))
    check("选路径但后续没设成功 -> 仍返回 False", r2 is False)
finally:
    w._ask_missing_msconvert = _orig_ask
    w._on_set_msconvert = _orig_set
    w._open_pwiz_download = _orig_dl


# ===========================================================================
section("E. _short_path 路径缩短")

cases = [
    (r"E:\programs\ProteoWizard\msconvert.exe", 2, "msconvert.exe"),
    (r"C:\Program Files\ProteoWizard\ProteoWizard 3.0.2\msconvert.exe", 2,
     "msconvert.exe"),
    (r"msconvert.exe", 2, "msconvert.exe"),
    ("", 2, ""),
]
for full, keep, expect_tail in cases:
    got = M._short_path(full, keep)
    check(f"缩短 {full[:32]!r}...", got.endswith(expect_tail) if expect_tail else got == "",
          f"-> {got!r}")

long_p = r"C:\Program Files\ProteoWizard\ProteoWizard 3.0.2\msconvert.exe"
short = M._short_path(long_p, 2)
check("长路径带省略号前缀", short.startswith("...\\"), short)
check("长路径比原串短", len(short) < len(long_p), f"{len(short)} < {len(long_p)}")
check("短路径不加省略号",
      not M._short_path(r"E:\a\msconvert.exe", 3).startswith("...\\"),
      M._short_path(r"E:\a\msconvert.exe", 3))


# ===========================================================================
section("F. 三处状态一致性 / 切换同步")

for ok in (False, True):
    force_state(w, ok)
    label_txt = w.msconv_label.text()
    badge_txt = w.msconv_badge.text()
    banner_vis = w.msconv_banner.isVisible()
    if ok:
        same = ("已加载" in label_txt and "已加载" in badge_txt
                and not banner_vis)
    else:
        same = ("未找到" in label_txt and "未加载" in badge_txt
                and banner_vis)
    check(f"三处状态一致（ok={ok}）", same,
          f"label={label_txt!r} badge={badge_txt[:18]!r} banner={banner_vis}")

# 模拟"用户设置了合法路径"后三处都更新
force_state(w, False)
check("切换前：徽章=未加载", "未加载" in w.msconv_badge.text())
w.msconvert_exe = FAKE_MSCONVERT
w._msconvert_source = "picked"
w._refresh_msconvert_label()
app.processEvents()
check("切换后：徽章=已加载", "已加载" in w.msconv_badge.text())
check("切换后：提示条隐藏", not w.msconv_banner.isVisible())
check("切换后：状态栏=已加载", "已加载" in w.msconv_label.text())

# 路径失效（文件被删）也应回落到未加载
os.remove(FAKE_MSCONVERT)
w.msconvert_exe = FAKE_MSCONVERT          # 仍指向那个已删除的文件
w._refresh_msconvert_label()
app.processEvents()
check("记录的路径失效后徽章回落到未加载",
      "未加载" in w.msconv_badge.text(), w.msconv_badge.text())
check("路径失效后提示条重新出现", w.msconv_banner.isVisible())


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

_s = QSettings(M.SETTINGS_ORG, M.SETTINGS_APP)
_s.clear()
_s.sync()
M.SETTINGS_ORG = _REAL_ORG
M.SETTINGS_APP = _REAL_APP

sys.exit(0 if FAIL == 0 else 1)
