"""端到端：真实数据下 msconvert 状态始终可见"""
import os, sys
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
app = QApplication([])
import msviewer_app as M

DATA = r"E:/temp_mzxml/RA270_YAS202609280004-1/SR_1_POS.mzXML"
# 别写进 docs/screenshots（文档配图目录），写进被 .gitignore 忽略的临时目录
OUT = os.path.join(ROOT, "docs", "_e2e_out")
os.makedirs(OUT, exist_ok=True)
w = M.MSViewerWindow(); w.resize(1500, 900); w.show()
OK = []
def chk(n, c, d=""):
    OK.append(bool(c)); print(f"  [{'PASS' if c else 'FAIL'}] {n}" + (f"  ({d})" if d else ""), flush=True)

def s1():
    print("\n[1] 启动态（真实磁盘探测）", flush=True)
    ok = bool(w.msconvert_exe) and os.path.exists(w.msconvert_exe)
    print(f"    探测结果: {w._msconvert_source}  {w.msconvert_exe}", flush=True)
    chk("徽章可见", w.msconv_badge.isVisible())
    chk("徽章文字反映真实状态",
        ("已加载" in w.msconv_badge.text()) == ok,
        w.msconv_badge.text()[:40])
    chk("提示条与状态一致", w.msconv_banner.isVisible() == (not ok))
    chk("状态栏一致", ("已加载" in w.msconv_label.text()) == ok)
    w._add_file_item(DATA); w._select_file(DATA)

def wait():
    if w.current is None: QTimer.singleShot(500, wait); return
    QTimer.singleShot(800, s2)

def s2():
    print("\n[2] 加载文件后徽章是否还在（不能被图表挤掉）", flush=True)
    chk("BPC 已画出", "BPC" in (w.fig_chrom.axes[0].get_title(loc="left") if w.fig_chrom.axes else ""))
    chk("加载后徽章仍可见", w.msconv_badge.isVisible())
    chk("加载后徽章文字未变",
        ("已加载" in w.msconv_badge.text()) == bool(w.msconvert_exe and os.path.exists(w.msconvert_exe)),
        w.msconv_badge.text()[:40])
    p = os.path.join(OUT, "08_msconvert_loaded.png")
    w.grab().save(p)
    print(f"    已存图: {p}", flush=True)

    print("\n[3] 模拟 msconvert 丢失（换机器场景）", flush=True)
    saved_exe, saved_src = w.msconvert_exe, w._msconvert_source
    w.msconvert_exe = r"D:/nonexistent/msconvert.exe"
    w._refresh_msconvert_label(); app.processEvents()
    chk("徽章转红", "未加载" in w.msconv_badge.text(), w.msconv_badge.text())
    chk("黄色提示条出现", w.msconv_banner.isVisible())
    p2 = os.path.join(OUT, "09_msconvert_missing.png")
    w.grab().save(p2)
    print(f"    已存图: {p2}", flush=True)

    print("\n[4] 恢复后提示条收起", flush=True)
    w.msconvert_exe, w._msconvert_source = saved_exe, saved_src
    w._refresh_msconvert_label(); app.processEvents()
    chk("徽章恢复绿色", ("已加载" in w.msconv_badge.text()) == bool(saved_exe and os.path.exists(saved_exe)))
    chk("提示条收起", not w.msconv_banner.isVisible())

    print("\n" + "="*60, flush=True)
    print(f"结果: {sum(OK)} PASS / {len(OK)-sum(OK)} FAIL  (共 {len(OK)} 项)", flush=True)
    app.quit()

QTimer.singleShot(100, s1); QTimer.singleShot(1500, wait)
app.exec()
