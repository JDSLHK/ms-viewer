"""_e2e_v14.py - v1.4 端到端验收（真实 234MB mzXML 数据）

验证用户诉求的实际效果，而不是单元测试的桩数据：
  1. 添加 mzXML -> 自动加载 + 自动画 BPC（无需手动点选）
  2. msconvert 状态标签 + 按钮文案
  3. 输入 m/z -> XIC + MS2 列表填充
  4. 切换 MS2 -> 索引/RT/下拉框/导航同步
  5. 「查看 BPC 图」 -> 清除 XIC 回到 BPC

注意：matplotlib 的 set_title(loc="left") 把标题存进 _left_title，
get_title() 默认读居中标题会返回空串，必须 get_title(loc="left")。
"""

import os
import sys
import traceback

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer

app = QApplication([])
import msviewer_app as M

sys.excepthook = lambda t, v, tb: (
    print("!!! 未捕获异常"), traceback.print_exception(t, v, tb), sys.stdout.flush())

DATA = r"E:\temp_mzxml\RA270_YAS202609280004-1\ZB02145706_POS.mzXML"

print("数据:", os.path.basename(DATA),
      f"{os.path.getsize(DATA)/1024/1024:.0f} MB", flush=True)

w = M.MSViewerWindow()
w.show()
OK = []


def title():
    """上图标题。必须 loc='left' —— 代码用的是 set_title(..., loc='left')。"""
    ax = w.fig_chrom.axes
    return ax[0].get_title(loc="left") if ax else "(无axes)"


def chk(name, cond, detail=""):
    OK.append(bool(cond))
    print(f"  [{'PASS' if cond else 'FAIL'}] {name}"
          + (f"  ({detail})" if detail else ""), flush=True)


def step1():
    print("\n[1] 添加 mzXML -> 自动加载 + 自动画 BPC", flush=True)
    w._add_file_item(DATA)
    w._select_file(DATA)


def wait_loaded():
    if w.current is None:
        QTimer.singleShot(500, wait_loaded)
        return
    step2()


def step2():
    print("\n[2] 加载完成后的状态", flush=True)
    chk("自动加载（无需手动点选）", w.current is not None)
    chk("MS1 扫描 > 0", w.current.ms1_count > 0, f"{w.current.ms1_count}")
    chk("MS2 谱 > 0", w.current.ms2_count > 0, f"{w.current.ms2_count}")
    chk("自动画 BPC（无需手动操作）", "BPC" in title(), title()[:55])
    chk("msconvert 显示已加载", "已加载" in w.msconv_label.text(),
        w.msconv_label.text())
    chk("按钮文案「查看 BPC 图」", w.reset_btn.text() == "查看 BPC 图",
        w.reset_btn.text())
    chk("MS2 覆盖标记已建", len(w._ms2_markers) > 0,
        f"{len(w._ms2_markers)} 个")
    step3()


def step3():
    print("\n[3] 提取 XIC m/z 328.2104", flush=True)
    w.mz_input.setText("328.2104")
    w._on_extract()
    QTimer.singleShot(400, step4)


def step4():
    t = title()
    chk("上图切到 XIC", "XIC" in t, t[:55])
    chk("检测到色谱峰", len(w._peaks) > 0, f"{len(w._peaks)} 个峰")
    if w._ms2_specs:
        chk("MS2 列表已填充", w.ms2_combo.count() > 0,
            f"{w.ms2_combo.count()} 项")
        chk("导航显示 n/N", "/" in w.ms2_idx_label.text(),
            w.ms2_idx_label.text())
        t0 = w.ms2_combo.itemText(0)
        chk("行格式 scan/RT/prec",
            all(k in t0 for k in ("scan", "RT", "prec")), t0[:65])
    else:
        # 这个 m/z 在真实数据里可能没打二级（DDA 正常现象），换一个有谱的再看
        print("    该 m/z 无 MS2（DDA 正常），改试文件中第一个有 MS2 的母离子",
              flush=True)
        specs = M.match_ms2(w.current, float(w.current.ms2_list[0].precursor_mz)) \
            if hasattr(w.current, "ms2_list") else []
        if specs:
            mz = specs[0].precursor_mz
            print(f"    改用 m/z {mz:.4f}", flush=True)
            w.mz_input.setText(f"{mz:.4f}")
            w._on_extract()
            QTimer.singleShot(500, step4b)
            return
        print("    无法找到带 MS2 的 m/z，跳过列表检查", flush=True)
        chk("MS2 列表为空时给出明确提示（非崩）",
            w.ms2_combo.count() == 1 and "无 MS2" in w.ms2_combo.itemText(0),
            w.ms2_combo.itemText(0)[:40])
    step5()


def step4b():
    chk("换 m/z 后 MS2 列表已填充", w.ms2_combo.count() > 0,
        f"{w.ms2_combo.count()} 项")
    chk("导航显示 n/N", "/" in w.ms2_idx_label.text(), w.ms2_idx_label.text())
    t0 = w.ms2_combo.itemText(0)
    chk("行格式 scan/RT/prec",
        all(k in t0 for k in ("scan", "RT", "prec")), t0[:65])
    step5()


def step5():
    print("\n[4] 切换 MS2（红线应跟随）", flush=True)
    n = len(w._ms2_specs)
    if n < 2:
        print(f"    只有 {n} 张，跳过切换检查", flush=True)
        step6()
        return
    rt0 = w._ms2_specs[w._ms2_idx].rt
    w._step_ms2(+1)
    rt1 = w._ms2_specs[w._ms2_idx].rt
    chk("索引前进到 1", w._ms2_idx == 1, f"idx={w._ms2_idx}")
    chk("当前 RT 变了", abs(rt0 - rt1) > 1e-9, f"{rt0:.3f} -> {rt1:.3f}")
    chk("下拉框同步", w.ms2_combo.currentIndex() == w._ms2_idx)
    chk("导航 2 /N", w.ms2_idx_label.text().startswith("2 /"),
        w.ms2_idx_label.text())
    step6()


def step6():
    print("\n[5] 查看 BPC 图（清除 XIC）", flush=True)
    w._on_reset_bpc()
    chk("上图回到 BPC", "BPC" in title(), title()[:55])
    chk("XIC 目标已清空", w._xic_target_mz is None)

    print("\n" + "=" * 62, flush=True)
    p = sum(OK)
    print(f"结果: {p} PASS / {len(OK) - p} FAIL  (共 {len(OK)} 项)", flush=True)
    print("=" * 62, flush=True)
    app.quit()


QTimer.singleShot(100, step1)
QTimer.singleShot(1500, wait_loaded)
app.exec()
