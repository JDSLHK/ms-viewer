"""test_msviewer.py - MS Viewer 回归测试

覆盖：
  A. 数据层（mscore）：加载、BPC、XIC、峰检测、MS2 匹配、scan_num、性能
  B. GUI 层（msviewer_app）：窗口居中、MS2 列表、切换、越界保护、红线、按钮置灰

运行：
  python test_msviewer.py
"""

import os
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.environ.setdefault("QT_API", "pyside6")

DEMO = os.path.join(ROOT, "examples", "demo_positive_mode.mzXML")

PASS = 0
FAIL = 0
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


RED = ("#E53935", "#e53935")


# ---------------------------------------------------------------------------
def test_core():
    section("A. 数据层 mscore")

    import numpy as np
    from mscore import (
        load_ms_data, get_bpc, extract_xic, find_peaks,
        match_ms2, has_ms2_coverage, format_intensity, summarize,
    )

    check("demo 文件存在", os.path.exists(DEMO),
          f"{os.path.getsize(DEMO) / 1e6:.1f} MB")

    t0 = time.time()
    data = load_ms_data(DEMO)
    load_s = time.time() - t0

    check("加载成功", data is not None)
    check("MS1 谱图数 > 100", len(data.scan_rt) > 100, f"{len(data.scan_rt)} 张")
    check("MS1 峰数 > 10万", len(data.ms1_mz) > 100000, f"{len(data.ms1_mz):,} 峰")
    check("加载耗时 < 60s", load_s < 60, f"{load_s:.2f}s")
    check("RT 覆盖 0-12 min",
          data.scan_rt.min() < 1.0 and data.scan_rt.max() > 10.0,
          f"{data.scan_rt.min():.2f} - {data.scan_rt.max():.2f} min")
    check("MS2 谱图数 > 0", len(data.ms2_list) > 0, f"{len(data.ms2_list)} 张")
    check("ms2_count 与 list 一致", data.ms2_count == len(data.ms2_list),
          f"{data.ms2_count}")
    check("ms2_precursors 已建索引",
          len(data.ms2_precursors) == len(data.ms2_list),
          f"{len(data.ms2_precursors)}")

    # scan_num：1 起，与 mzXML num 属性一致
    nums = [s.scan_num for s in data.ms2_list]
    check("scan_num 全部 > 0（1 起）", all(n > 0 for n in nums),
          f"min={min(nums)} max={max(nums)}")
    check("scan_num 无 -1 未解析", all(n != -1 for n in nums))
    check("scan_num 严格递增", all(b > a for a, b in zip(nums, nums[1:])),
          f"{nums[0]} -> {nums[-1]}")

    # BPC
    rt, bpc = get_bpc(data)
    check("BPC 长度 = 谱图数", len(rt) == len(data.scan_rt), f"{len(rt)} 点")
    check("BPC 强度全非负", np.all(bpc >= 0))
    check("BPC 有实质信号", bpc.max() > 0, f"max={bpc.max():.3e}")

    # XIC
    rs = np.random.RandomState(42)
    pick = rs.choice(len(data.ms1_mz), 500, replace=False)
    target = round(float(data.ms1_mz[pick][np.argmax(data.ms1_int[pick])]), 4)

    t0 = time.time()
    xrt, xint = extract_xic(data, target, ppm=10.0)
    xic_ms = (time.time() - t0) * 1000

    check("XIC 长度 = 谱图数", len(xrt) == len(data.scan_rt), f"{len(xrt)} 点")
    check("XIC 有信号", xint.max() > 0, f"m/z={target:.4f} max={xint.max():.3e}")
    check("XIC 提取 < 500ms", xic_ms < 500, f"{xic_ms:.1f} ms")

    # 峰检测
    peaks = find_peaks(xrt, xint)
    check("检测到峰", len(peaks) > 0, f"{len(peaks)} 个")
    if peaks:
        p = peaks[0]
        keys = set(p.keys())
        check("峰含 rt/intensity/start/end",
              {"rt", "intensity", "start", "end"} <= keys, f"{sorted(keys)}")
        check("峰 RT 在数据范围内",
              data.scan_rt.min() <= p["rt"] <= data.scan_rt.max(),
              f"rt={p['rt']:.2f}")

    # MS2 匹配：50 ppm
    tgt_ms2 = target
    ms2 = match_ms2(data, tgt_ms2, ppm=50.0)
    if not ms2 and data.ms2_list:
        tgt_ms2 = round(data.ms2_list[0].precursor_mz, 4)
        ms2 = match_ms2(data, tgt_ms2, ppm=50.0)
        check("用已知母离子匹配到 MS2", len(ms2) > 0,
              f"prec={tgt_ms2} -> {len(ms2)} 张")
    else:
        check("50ppm 匹配到 MS2", len(ms2) > 0, f"{len(ms2)} 张")

    if ms2:
        check("MS2 按 RT 升序",
              all(b.rt >= a.rt for a, b in zip(ms2, ms2[1:])))
        check("MS2 谱 mz/intensity 等长非空",
              len(ms2[0].mz) == len(ms2[0].intensity) and len(ms2[0].mz) > 0,
              f"{len(ms2[0].mz)} 峰")
        check("MS2 谱 scan_num 有效", ms2[0].scan_num > 0, f"scan {ms2[0].scan_num}")

    n10 = len(match_ms2(data, tgt_ms2, ppm=10.0))
    n50 = len(match_ms2(data, tgt_ms2, ppm=50.0))
    check("50ppm 匹配数 >= 10ppm", n50 >= n10, f"10ppm={n10} 50ppm={n50}")

    cov = has_ms2_coverage(data, tgt_ms2, ppm=50.0)
    check("has_ms2_coverage 返回 bool", isinstance(cov, bool), f"{cov}")

    # 工具函数
    big = format_intensity(1.23e9)
    check("format_intensity 大数用科学计数", "e" in big.lower(), big)
    check("format_intensity 小数非空", format_intensity(1234.5) != "")
    sm = summarize(data)
    check("summarize 返回非空字符串", isinstance(sm, str) and len(sm) > 0, sm[:70])

    # 容差边界：不存在的 m/z 应返回 0 张
    none = match_ms2(data, 9999.9999, ppm=50.0)
    check("不存在的 m/z 返回 0 张 MS2", len(none) == 0, f"{len(none)} 张")

    return data, tgt_ms2


# ---------------------------------------------------------------------------
def test_gui(data, target_mz):
    section("B. GUI 层 msviewer_app")

    import numpy as np
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QCursor
    import msviewer_app

    app = QApplication.instance() or QApplication(sys.argv)
    w = msviewer_app.MSViewerWindow()
    w.show()
    for _ in range(3):
        app.processEvents()

    # ---------- 窗口位置 ----------
    # 用 primaryScreen 判定，不能用 screenAt(QCursor.pos())：
    # 本机是双屏，鼠标常常停在副屏上（x≈2800），
    # 拿副屏的边界去比对主屏上的窗口会误报"出界"。
    # 软件本身的设计就是"始终开在主屏"，测试也必须按主屏校验。
    scr = QApplication.primaryScreen()
    geo = scr.availableGeometry()
    g = w.frameGeometry()
    check("窗口可见", w.isVisible())
    check("窗口在主屏内（左右）",
          g.x() >= geo.x() - 20
          and g.x() + g.width() <= geo.x() + geo.width() + 20,
          f"x={g.x()}..{g.x() + g.width()} screen={geo.x()}..{geo.x() + geo.width()}")
    check("窗口在主屏内（上下）",
          g.y() >= geo.y() - 40
          and g.y() + g.height() <= geo.y() + geo.height() + 60,
          f"y={g.y()}..{g.y() + g.height()} screen={geo.y()}..{geo.y() + geo.height()}")
    check("窗口不小于最小尺寸", g.width() >= 1100 and g.height() >= 700,
          f"{g.width()}x{g.height()}")

    # ---------- 加载数据 ----------
    # 走真实路径：_after_load() 里会建 _ms2_markers（图上灰色标记依赖它），
    # 直接赋 self.current 会绕过这一步，导致灰色标记为空。
    w.loaded["demo"] = data
    w.current = data
    if hasattr(w, "_populate_file_list"):
        w._populate_file_list()
    w._after_load(data)
    for _ in range(3):
        app.processEvents()
    check("GUI 接受 MSData", w.current is data)
    check("BPC 绘制后有 axes", len(w.fig_chrom.axes) >= 1,
          f"{len(w.fig_chrom.axes)} axes")
    check("_after_load 建立了 MS2 RT 标记",
          len(w._ms2_markers) > 0, f"{len(w._ms2_markers)} 个 RT")

    # ---------- XIC ----------
    # 注意：_draw_xic() 只负责画图，_xic_target_mz 由上层 _on_extract() 记录。
    # 这里按真实调用路径先记录再画，否则 _redraw_current_chrom() 会误判成 BPC。
    w._xic_target_mz = target_mz
    w._xic_tol_ppm = 10.0
    w._xic_tol_width = None
    w._draw_xic(target_mz, 10.0, None)
    app.processEvents()
    check("XIC 绘制后有数据",
          w._xic_rt is not None and len(w._xic_rt) > 0,
          f"{len(w._xic_rt) if w._xic_rt is not None else 0} 点")
    check("记录了目标 m/z",
          w._xic_target_mz is not None and abs(w._xic_target_mz - target_mz) < 1e-6,
          f"{w._xic_target_mz}")

    # ---------- MS2 列表 ----------
    w._refresh_ms2_list(target_mz, None, None, auto_widen=True)
    app.processEvents()
    n = len(w._ms2_specs)
    check("MS2 列表已填充", n > 0, f"{n} 张")
    check("下拉框条目数 = MS2 张数", w.ms2_combo.count() == n,
          f"combo={w.ms2_combo.count()} specs={n}")

    if n == 0:
        print("  !! 无 MS2，切换类测试跳过")
        return w, app, n

    check("默认选中第 1 张", w._ms2_idx == 0, f"idx={w._ms2_idx}")

    # ---------- 切换 ----------
    if n >= 2:
        w._step_ms2(1)
        app.processEvents()
        check("下一张 -> idx=1", w._ms2_idx == 1, f"idx={w._ms2_idx}")

        w._step_ms2(-1)
        app.processEvents()
        check("上一张 -> idx=0", w._ms2_idx == 0, f"idx={w._ms2_idx}")

    # ---------- 越界保护 ----------
    w._show_ms2_at(0)
    app.processEvents()
    w._step_ms2(-1)
    app.processEvents()
    check("第 1 张按上一张不越界", w._ms2_idx == 0, f"idx={w._ms2_idx}")

    w._show_ms2_at(n - 1)
    app.processEvents()
    w._step_ms2(1)
    app.processEvents()
    check("最后一张按下一张不越界", w._ms2_idx == n - 1,
          f"idx={w._ms2_idx} n={n}")

    try:
        w._show_ms2_at(999)
        w._show_ms2_at(-5)
        ok = True
    except Exception as e:
        ok = False
        print(f"    异常: {type(e).__name__}: {e}")
    check("_show_ms2_at 越界不崩溃", ok)

    # ---------- 红线 ----------
    w._show_ms2_at(0)
    app.processEvents()
    ax = w.fig_chrom.axes[0]
    dashed = [ln for ln in ax.lines if ln.get_linestyle() in ("--", "dashed")]
    check("上图有虚线标记", len(dashed) >= 1, f"{len(dashed)} 条")

    cur = w._ms2_specs[0]
    hit = False
    for ln in dashed:
        xd = ln.get_xdata()
        if len(xd) and abs(float(xd[0]) - cur.rt) < 1e-6:
            hit = True
            break
    check("虚线位置 = 当前 MS2 的 RT", hit,
          f"spec.rt={cur.rt:.3f}")

    # 切到第 2 张，红线应跟着移动
    if n >= 2:
        w._show_ms2_at(1)
        app.processEvents()
        ax = w.fig_chrom.axes[0]
        dashed = [ln for ln in ax.lines if ln.get_linestyle() in ("--", "dashed")]
        cur2 = w._ms2_specs[1]
        moved = any(len(ln.get_xdata()) and abs(float(ln.get_xdata()[0]) - cur2.rt) < 1e-6
                    for ln in dashed)
        check("切到第 2 张后红线跟着移动", moved, f"spec2.rt={cur2.rt:.3f}")

    # ---------- 灰色标记 ----------
    # ax.vlines 生成的是 LineCollection，进 ax.collections 而不是 ax.lines
    w._show_ms2_at(0)
    app.processEvents()
    ax = w.fig_chrom.axes[0]
    check("上图有 MS2 位置标记（vlines -> collections）",
          len(ax.collections) >= 1, f"{len(ax.collections)} collections")

    # ---------- 导航 ----------
    nav = w.ms2_idx_label.text()
    check("导航显示 n/N", "/" in nav, f"[{nav}]")

    w._show_ms2_at(0)
    app.processEvents()
    check("第 1 张：上一张按钮置灰", w.ms2_prev_btn.isEnabled() is False)
    check("第 1 张：下一张按钮可用", w.ms2_next_btn.isEnabled() is True)

    w._show_ms2_at(n - 1)
    app.processEvents()
    check("最后一张：下一张按钮置灰", w.ms2_next_btn.isEnabled() is False)
    check("最后一张：上一张按钮可用", w.ms2_prev_btn.isEnabled() is True)

    # ---------- MS2 图标题 ----------
    w._show_ms2_at(0)
    app.processEvents()
    # 标题用 loc="left" 设置的左对齐标题，get_title() 默认取居中标题会读到空串
    title = w.fig_ms2.axes[0].get_title(loc="left")
    sn = w._ms2_specs[0].scan_num
    check("MS2 标题含 scan 号", "scan" in title.lower() and str(sn) in title,
          f"[{title}]")
    check("MS2 面板标题栏含 scan 号", str(sn) in w.ms2_title.text(),
          f"[{w.ms2_title.text()}]")

    # ---------- 无 MS2 的 m/z 分支 ----------
    try:
        w._refresh_ms2_list(9999.9999, None, None, auto_widen=True)
        app.processEvents()
        check("无 MS2 的 m/z 不崩溃", True,
              f"combo=[{w.ms2_combo.itemText(0) if w.ms2_combo.count() else ''}]")
        check("无 MS2 时导航显示 — / —", "—" in w.ms2_idx_label.text(),
              f"[{w.ms2_idx_label.text()}]")
        check("无 MS2 时按钮全置灰",
              not w.ms2_prev_btn.isEnabled() and not w.ms2_next_btn.isEnabled())
    except Exception as e:
        check("无 MS2 的 m/z 不崩溃", False, f"{type(e).__name__}: {e}")

    return w, app, n


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("MS Viewer v1.1 回归测试")
    n_ms2 = 0
    try:
        data, target = test_core()
        _, _, n_ms2 = test_gui(data, target)
    except Exception:
        print()
        print("!! 测试抛异常：")
        traceback.print_exc()
        FAIL += 1

    print()
    print("=" * 72)
    print(f"结果: {PASS} PASS / {FAIL} FAIL  (共 {PASS + FAIL} 项)")
    if FAILED:
        print("失败项:")
        for x in FAILED:
            print(f"  - {x}")
    print("=" * 72)
    sys.exit(0 if FAIL == 0 else 1)
