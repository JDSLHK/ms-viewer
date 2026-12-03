"""test_v14.py - v1.4 新功能测试

覆盖：
  1. msconvert 转换命令生成（质心化 + -z 压缩）
  2. msconvert 路径持久化（记住 -> 下次自动加载）
  3. reset_geometry 只清几何、不清 msconvert 路径
  4. 按钮文案
  5. 转换选项持久化

注意：本测试**绝不能**读写用户真实的 HKCU\\Software\\JDSLHK\\MSViewer。
做法是把 M.SETTINGS_ORG 换成测试专用组织名，并用 finally 还原。
（曾经没隔离，把临时路径写进了用户注册表，导致软件一打开就指向不存在的 msconvert。）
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
from PySide6.QtCore import QSettings

import msviewer_app as M

app = QApplication.instance() or QApplication(sys.argv)

# --- 关键：切到测试专用 QSettings 命名空间 ---
_REAL_ORG = M.SETTINGS_ORG
M.SETTINGS_ORG = _REAL_ORG + "_TEST"
M.SETTINGS_APP = M.SETTINGS_APP + "_TEST"


def _cleanup_test_settings():
    """测试结束清掉自己的命名空间；用户真实配置一根毛都不碰。"""
    s = QSettings(M.SETTINGS_ORG, M.SETTINGS_APP)
    s.clear()
    s.sync()


_cleanup_test_settings()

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
section("1. 转换命令生成")

captured = {}
tmpdir = tempfile.mkdtemp(prefix="msv14_")


def fake_popen(cmd, **kw):
    """拦截 Popen，记录命令行，并造一个"完整"的假 mzXML"""
    captured["cmd"] = list(cmd)

    class FakeStdout:
        def __iter__(self):
            return iter(["fake msconvert output\n"])

    class P:
        returncode = 0
        stdout = FakeStdout()

        def wait(self):
            return 0

    return P()


orig_popen = M.subprocess.Popen
M.subprocess.Popen = fake_popen
try:
    # 造一个假 msconvert.exe（只需存在即可）
    fake_exe = os.path.join(tmpdir, "msconvert.exe")
    open(fake_exe, "wb").write(b"x")
    fake_raw = os.path.join(tmpdir, "sample.raw")
    open(fake_raw, "wb").write(b"x")

    # 预先放一个"完整"的目标文件，让校验通过
    target = os.path.join(tmpdir, "sample.mzXML")
    with open(target, "w") as f:
        f.write("<?xml version='1.0'?>\n<mzXML>")
        f.write("<x/>" * 500)
        f.write("\n</mzXML>\n")

    # ---- 默认（质心化 + 压缩）----
    M.convert_raw(fake_raw, tmpdir, fake_exe, reuse_existing=False,
                  centroid=True, compress=True)
    cmd = captured["cmd"]
    check("包含 --filter", "--filter" in cmd, str(cmd))
    if "--filter" in cmd:
        i = cmd.index("--filter")
        check("filter 值是 peakPicking vendor",
              cmd[i + 1] == "peakPicking vendor", repr(cmd[i + 1]))
    check("包含 -z 压缩", "-z" in cmd)
    check("包含 --mzXML", "--mzXML" in cmd)
    check("包含 --mz64", "--mz64" in cmd)
    check("包含 --inten64", "--inten64" in cmd)

    # ---- 关闭质心化 ----
    open(target, "w").write("<?xml version='1.0'?>\n<mzXML>" + "<x/>" * 500 + "\n</mzXML>\n")
    M.convert_raw(fake_raw, tmpdir, fake_exe, reuse_existing=False,
                  centroid=False, compress=True)
    check("关闭质心化时不传 --filter", "--filter" not in captured["cmd"],
          str(captured["cmd"]))

    # ---- 关闭压缩 ----
    open(target, "w").write("<?xml version='1.0'?>\n<mzXML>" + "<x/>" * 500 + "\n</mzXML>\n")
    M.convert_raw(fake_raw, tmpdir, fake_exe, reuse_existing=False,
                  centroid=True, compress=False)
    check("关闭压缩时不传 -z", "-z" not in captured["cmd"],
          str(captured["cmd"]))

    # ---- wiff 走 mzML ----
    fake_wiff = os.path.join(tmpdir, "s.wiff")
    open(fake_wiff, "wb").write(b"x")
    open(os.path.join(tmpdir, "s.mzML"), "w").write(
        "<?xml version='1.0'?>\n<mzML>" + "<x/>" * 500 + "\n</mzML>\n")
    M.convert_raw(fake_wiff, tmpdir, fake_exe, reuse_existing=False)
    check("wiff 用 --mzML", "--mzML" in captured["cmd"], str(captured["cmd"]))
    check("wiff 加 --ignoreUnknownInstrumentError",
          "--ignoreUnknownInstrumentError" in captured["cmd"])
finally:
    M.subprocess.Popen = orig_popen


# ---------------------------------------------------------------------------
section("2. msconvert 路径持久化")

st = M._settings()
st.clear()
st.sync()
# 第一次：没有记录，候选路径也不存在 -> missing
path, src = M.find_msconvert()
check("首次无记录时返回空或探测结果",
      src in ("missing", "auto", "saved"), f"src={src}, path={path}")

# 保存一个真实存在的路径
real = os.path.join(tmpdir, "msconvert.exe")
M.save_msconvert(real)
st.sync()
path2, src2 = M.find_msconvert()
check("保存后能读回", path2 == real, f"{path2}")
check("来源标记为 saved", src2 == "saved", src2)

# 保存一个不存在的路径 -> 应回落到探测
M.save_msconvert(os.path.join(tmpdir, "not_exist.exe"))
st.sync()
path3, src3 = M.find_msconvert()
check("记录的路径失效时会重新探测", path3 != os.path.join(tmpdir, "not_exist.exe"),
      f"src={src3}, path={path3}")


# ---------------------------------------------------------------------------
section("3. reset_geometry 只清几何、不清 msconvert 路径")

_cleanup_test_settings()
M.save_msconvert(real)
st = M._settings()
st.setValue("geometry", b"fake-geometry-blob")
st.setValue("windowState", b"fake-state-blob")
st.setValue(M.KEY_CENTROID, False)
st.setValue(M.KEY_COMPRESS, True)
st.sync()

M.reset_geometry()          # 被测函数，不再手写清键逻辑

st3 = M._settings()
check("几何已清除", not st3.contains("geometry"))
check("windowState 已清除", not st3.contains("windowState"))
check("msconvert 路径保留", st3.value(M.KEY_MSCONVERT, "") == real,
      st3.value(M.KEY_MSCONVERT, ""))
check("质心化选项保留",
      st3.value(M.KEY_CENTROID, True, type=bool) is False)
check("压缩选项保留",
      st3.value(M.KEY_COMPRESS, False, type=bool) is True)


# ---------------------------------------------------------------------------
section("4. 界面文案与控件")

w = M.MSViewerWindow()
w.show()
app.processEvents()

check("按钮文案是「查看 BPC 图」", w.reset_btn.text() == "查看 BPC 图",
      w.reset_btn.text())
check("有「转换 raw...」按钮", w.convert_btn.text().startswith("转换 raw"),
      w.convert_btn.text())
check("状态栏有 msconvert 标签", hasattr(w, "msconv_label"))

label_text = w.msconv_label.text()
if os.path.exists(w.msconvert_exe):
    check("已找到 msconvert 时显示「已加载」", "已加载" in label_text, label_text)
    check("已找到时标签是绿色系",
          "#1B5E20" in w.msconv_label.styleSheet(), "")
else:
    check("未找到时提示可点击设置",
          "未找到" in label_text or "点此" in label_text, label_text)

check("转换选项属性存在",
      isinstance(w.opt_centroid, bool) and isinstance(w.opt_compress, bool),
      f"centroid={w.opt_centroid}, compress={w.opt_compress}")

# 菜单项存在
_menu_texts = []
for m in w.menuBar().findChildren(type(w.menuBar().addMenu("x"))):
    for a in m.actions():
        _menu_texts.append(a.text())
check("菜单里有「转换选项」", any("转换选项" in t for t in _menu_texts),
      str(_menu_texts))


# ---------------------------------------------------------------------------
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

# 清理测试命名空间 + 还原真实组织名
_cleanup_test_settings()
M.SETTINGS_ORG = _REAL_ORG

sys.exit(0 if FAIL == 0 else 1)
