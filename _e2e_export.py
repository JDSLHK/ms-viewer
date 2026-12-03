"""端到端：真实数据下测导出（图 + 四种 peak list）"""
import os, sys
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
app = QApplication([])
import msviewer_app as M
import mscore

DATA = r"E:/temp_mzxml/RA270_YAS202609280004-1/ZB02145706_POS.mzXML"
OUT = os.path.join(ROOT, "docs", "_export_test")
os.makedirs(OUT, exist_ok=True)
w = M.MSViewerWindow(); w.resize(1500, 950); w.show()
OK = []
def chk(n, c, d=""):
    OK.append(bool(c)); print(f"  [{'PASS' if c else 'FAIL'}] {n}" + (f"  ({d})" if d else ""), flush=True)

def s1():
    w._add_file_item(DATA); w._select_file(DATA)
def wait():
    if w.current is None: QTimer.singleShot(500, wait); return
    QTimer.singleShot(800, s2)
def s2():
    w.mz_input.setText("116.0708"); w._on_extract()
    QTimer.singleShot(800, s3)
def s3():
    spec = w._cur_ms2()
    print(f"\n当前谱: scan {spec.scan_num} · prec {spec.precursor_mz:.4f} · {len(spec.mz)} 峰", flush=True)
    print(f"该 m/z 共 {len(w._ms2_specs)} 张 MS2\n", flush=True)

    # --- 存谱图 ---
    p = os.path.join(OUT, "ms2_figure.png")
    w.fig_ms2.savefig(p, dpi=300, bbox_inches="tight")
    chk("MS2 谱图已保存", os.path.getsize(p) > 10000, f"{os.path.getsize(p)//1024} KB")

    p2 = os.path.join(OUT, "chrom_figure.png")
    w.fig_chrom.savefig(p2, dpi=300, bbox_inches="tight")
    chk("色谱图已保存", os.path.getsize(p2) > 10000, f"{os.path.getsize(p2)//1024} KB")

    # --- 单张 peak list 四种格式 ---
    print("", flush=True)
    for fmt in ("txt", "csv", "mgf", "msp"):
        q = os.path.join(OUT, f"scan{spec.scan_num}.{fmt}")
        mscore.save_peaklist(q, spec, fmt=fmt, source=w.current.path)
        sz = os.path.getsize(q)
        chk(f"单张 {fmt}", sz > 0, f"{sz} 字节")
        with open(q, encoding="utf-8") as f:
            head = f.read(300)
        # 验证关键内容
        if fmt == "mgf":
            chk(f"  {fmt} 格式合法", "BEGIN IONS" in head and "END IONS" in open(q,encoding='utf-8').read(), "")
        if fmt == "csv":
            chk(f"  {fmt} 表头正确", head.startswith("scan_num,precursor_mz"), head.split("\n")[0][:50])

    # --- 全部 MS2 ---
    print("", flush=True)
    n = len(w._ms2_specs)
    for fmt in ("csv", "mgf"):
        q = os.path.join(OUT, f"ALL_{n}specs.{fmt}")
        mscore.save_peaklist(q, w._ms2_specs, fmt=fmt, source=w.current.path)
        sz = os.path.getsize(q)
        txt = open(q, encoding="utf-8").read()
        if fmt == "mgf":
            chk(f"全部 {fmt} 含 {n} 个 BEGIN IONS", txt.count("BEGIN IONS") == n,
                f"{sz//1024} KB")
        else:
            rows = len(txt.strip().splitlines()) - 1
            expect = sum(len(s.mz) for s in w._ms2_specs)
            chk(f"全部 {fmt} 行数正确", rows == expect, f"{rows} 行 / {expect} 峰")

    print("\n" + "="*60, flush=True)
    print(f"结果: {sum(OK)} PASS / {len(OK)-sum(OK)} FAIL  (共 {len(OK)} 项)", flush=True)
    print(f"输出目录: {OUT}", flush=True)
    for f in sorted(os.listdir(OUT)):
        sz = os.path.getsize(os.path.join(OUT, f))
        human = f"{sz/1024:.1f} KB" if sz >= 1024 else f"{sz} B"
        print(f"  {f}  ({human})", flush=True)
    app.quit()

QTimer.singleShot(100, s1); QTimer.singleShot(1500, wait)
app.exec()
