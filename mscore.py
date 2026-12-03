"""
mscore.py - 质谱数据核心引擎

设计目标：
    一次全量解析 -> 内存索引 -> 之后换 m/z 是毫秒级响应

支持：
    - BPC/TIC 总离子流
    - XIC/EIC 指定 m/z 提取（ppm 容差）
    - MS2 谱图按 precursor m/z 匹配
    - mzXML / mzML 双格式

作者: JDSLHK
协议: MIT
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from pyteomics import mzxml, mzml


# ----------------------------------------------------------------------------
# 数据结构
# ----------------------------------------------------------------------------

@dataclass
class MS2Spectrum:
    """一个 MS2 二级谱"""
    rt: float                      # 保留时间 min
    precursor_mz: float            # 母离子 m/z
    mz: np.ndarray                 # 碎片 m/z 数组
    intensity: np.ndarray          # 碎片强度数组
    scan_num: int = -1             # 扫描号（= mzXML 的 num 属性 / mzML 的 index+1，用于回查原始数据）
    collision_energy: Optional[float] = None

    @property
    def base_peak_mz(self) -> float:
        if len(self.intensity) == 0:
            return float("nan")
        return float(self.mz[int(np.argmax(self.intensity))])


@dataclass
class MSData:
    """
    单个文件的完整质谱数据（已解析进内存）

    MS1 数据为「扁平化」存储：把所有 MS1 扫描的峰首尾相接放在两个大数组里，
    另用 scan_rt（每扫描的 RT）和 scan_offset（每扫描在扁平数组中的起始下标）索引。
    这样 XIC 提取可以用 numpy 向量化，几百万峰也是毫秒级。
    """
    path: str
    # --- MS1 扁平数组 ---
    ms1_mz: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float32))
    ms1_int: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float32))
    scan_rt: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    scan_offset: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.int64))
    scan_bpc: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    # --- MS2 ---
    ms2_list: list[MS2Spectrum] = field(default_factory=list)
    ms2_precursors: np.ndarray = field(default_factory=lambda: np.array([], dtype=np.float64))
    # --- 元信息 ---
    ms1_count: int = 0
    ms2_count: int = 0
    rt_min: float = 0.0
    rt_max: float = 0.0
    polarity: str = ""
    ms2_ce_available: bool = False

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def label(self) -> str:
        return os.path.splitext(self.name)[0]


# ----------------------------------------------------------------------------
# 解析
# ----------------------------------------------------------------------------

def _detect_polarity(spec: dict) -> str:
    """从扫描元信息猜极性"""
    for key in ("polarity", "polarityType", "positiveScan"):
        val = spec.get(key)
        if val is not None:
            s = str(val).lower()
            if s.startswith("+") or s in ("positive", "true", "1"):
                return "+"
            if s.startswith("-") or s in ("negative", "false", "0"):
                return "-"
    return ""


def _resolve_scan_num(spec: dict, fallback_idx: int, is_mzml: bool) -> int:
    """
    取扫描号。

    - mzXML: <scan num="123"> -> pyteomics 给出 spec['id']
    - mzML : <spectrum index="122"> -> pyteomics 给出 spec['index']（0 起），
             对外统一用 1 起编号，与仪器软件（Xcalibur/PeakView）显示一致。

    取不到就退化为迭代序号 + 1，保证界面上永远有号可看。
    """
    sid = spec.get("id")
    if sid is not None:
        try:
            v = int(str(sid).strip())
            # mzML 的 id 常见形式 "scan=123" / "index=122"
            return v
        except (TypeError, ValueError):
            s = str(sid)
            for token in s.replace("=", " ").split():
                if token.isdigit():
                    return int(token)
    idx = spec.get("index")
    if idx is not None:
        try:
            return int(idx) + 1
        except (TypeError, ValueError):
            pass
    return fallback_idx + 1


def load_ms_data(path: str, progress_cb=None) -> MSData:
    """
    解析一个 mzXML/mzML 文件，全部装进内存。

    Args:
        path: 文件路径
        progress_cb: 可选回调 fn(scans_done)，用于 GUI 显示进度

    Returns:
        MSData
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"文件不存在: {path}")

    is_mzml = path.lower().endswith(".mzml")
    data = MSData(path=path)

    mz_chunks: list[np.ndarray] = []
    int_chunks: list[np.ndarray] = []
    rt_list: list[float] = []
    offset_list: list[int] = []
    bpc_list: list[float] = []
    cursor = 0
    polarity = ""

    reader_ctx = mzml.read(path, use_index=True) if is_mzml else mzxml.read(path)

    with reader_ctx as reader:
        for idx, spec in enumerate(reader):
            lvl = spec.get("msLevel", spec.get("ms level", 1))
            try:
                lvl = int(lvl)
            except (TypeError, ValueError):
                lvl = 1

            if lvl == 1:
                rt = spec.get("retentionTime")
                if rt is None:
                    scan_list = spec.get("scanList", {}).get("scan", [{}])
                    rt = scan_list[0].get("scan start time", 0) if scan_list else 0
                rt = float(rt or 0)
                if is_mzml:
                    # mzML 的 RT 单位可能是分钟
                    rt = float(rt)

                mz_arr = np.asarray(spec.get("m/z array", []), dtype=np.float32)
                int_arr = np.asarray(spec.get("intensity array", []), dtype=np.float32)

                if not polarity:
                    polarity = _detect_polarity(spec)

                rt_list.append(rt)
                offset_list.append(cursor)
                n = len(mz_arr)
                cursor += n
                if n > 0:
                    mz_chunks.append(mz_arr)
                    int_chunks.append(int_arr)
                    bpc_list.append(float(int_arr.max()))
                else:
                    bpc_list.append(0.0)

                data.ms1_count += 1

            elif lvl == 2:
                prec = spec.get("precursorMz")
                prec_mz = float("nan")
                ce = None
                if prec:
                    p0 = prec[0] if isinstance(prec, (list, tuple)) else prec
                    if isinstance(p0, dict):
                        prec_mz = float(p0.get("precursorMz", float("nan")))
                        ce_val = p0.get("collisionEnergy")
                        if ce_val is not None:
                            ce = float(ce_val)
                            data.ms2_ce_available = True
                rt = spec.get("retentionTime")
                if rt is None:
                    scan_list = spec.get("scanList", {}).get("scan", [{}])
                    rt = scan_list[0].get("scan start time", 0) if scan_list else 0

                mz_arr = np.asarray(spec.get("m/z array", []), dtype=np.float32)
                int_arr = np.asarray(spec.get("intensity array", []), dtype=np.float32)

                sp = MS2Spectrum(
                    rt=float(rt or 0),
                    precursor_mz=prec_mz,
                    mz=mz_arr,
                    intensity=int_arr,
                    scan_num=_resolve_scan_num(spec, idx, is_mzml),
                    collision_energy=ce,
                )
                data.ms2_list.append(sp)
                data.ms2_count += 1

            if progress_cb and idx % 500 == 0:
                progress_cb(idx)

    # 拼装扁平数组
    if mz_chunks:
        data.ms1_mz = np.concatenate(mz_chunks)
        data.ms1_int = np.concatenate(int_chunks)
    data.scan_rt = np.asarray(rt_list, dtype=np.float64)
    data.scan_offset = np.asarray(offset_list, dtype=np.int64)
    data.scan_bpc = np.asarray(bpc_list, dtype=np.float64)

    if len(data.ms2_list) > 0:
        data.ms2_precursors = np.asarray(
            [s.precursor_mz for s in data.ms2_list], dtype=np.float64
        )

    if len(data.scan_rt) > 0:
        data.rt_min = float(np.nanmin(data.scan_rt))
        data.rt_max = float(np.nanmax(data.scan_rt))
    data.polarity = polarity
    return data


# ----------------------------------------------------------------------------
# BPC / TIC
# ----------------------------------------------------------------------------

def get_bpc(data: MSData) -> tuple[np.ndarray, np.ndarray]:
    """返回 (rt, bpc_intensity)，BPC = 每个 MS1 扫描的最高峰强度"""
    return data.scan_rt.copy(), data.scan_bpc.copy()


# ----------------------------------------------------------------------------
# XIC 提取（核心）
# ----------------------------------------------------------------------------

def extract_xic(
    data: MSData,
    target_mz: float,
    ppm: float = 10.0,
    rt_range: Optional[tuple[float, float]] = None,
    mz_width: Optional[float] = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    提取指定 m/z 的 XIC（提取离子流色谱）。

    算法：对每个 MS1 扫描，取落在 [target-delta, target+delta] 内的峰，
    用该窗口内的最大强度作为该扫描的信号值。窗口内无峰则记 0。

    向量化实现：整个 ms1_mz 一次布尔筛选 + np.maximum.reduceat，
    1190 万峰也是毫秒级。

    Args:
        data: MSData
        target_mz: 目标 m/z（支持 4 位小数）
        ppm: 质量容差（ppm），默认 10
        rt_range: 可选 RT 过滤 (min, max)
        mz_width: 若指定则用绝对质量窗口 ±mz_width，忽略 ppm

    Returns:
        (rt_array, intensity_array)
    """
    if data.ms1_mz.size == 0:
        return np.array([]), np.array([])

    delta = mz_width if mz_width is not None else target_mz * ppm / 1e6
    lo, hi = target_mz - delta, target_mz + delta

    mz = data.ms1_mz
    hit = (mz >= lo) & (mz <= hi)
    if not hit.any():
        return data.scan_rt.copy(), np.zeros(len(data.scan_rt), dtype=np.float64)

    hit_idx = np.flatnonzero(hit)
    # 每个命中峰属于哪个扫描（searchsorted 定位）
    scan_of_peak = np.searchsorted(data.scan_offset, hit_idx, side="right") - 1

    # 按扫描归组，取每组最大强度
    out_int = np.zeros(len(data.scan_rt), dtype=np.float64)
    np.maximum.at(out_int, scan_of_peak, data.ms1_int[hit_idx].astype(np.float64))

    rt_out = data.scan_rt.copy()
    if rt_range is not None:
        r0, r1 = rt_range
        m = (rt_out >= r0) & (rt_out <= r1)
        return rt_out[m], out_int[m]
    return rt_out, out_int


def find_peaks(
    rt: np.ndarray,
    intensity: np.ndarray,
    min_height_frac: float = 0.02,
    min_prominence_frac: float = 0.02,
) -> list[dict]:
    """
    在色谱曲线上做简单峰检测（供"点峰跳转 MS2"用）。

    Returns:
        [{'rt': 峰顶RT, 'intensity': 峰高, 'start': 起始RT, 'end': 结束RT,
          'area': 面积}, ...]
    """
    if len(rt) < 3:
        return []
    try:
        from scipy.signal import find_peaks as sp_find_peaks, peak_widths
    except ImportError:
        return []

    y = intensity.astype(np.float64)
    ymax = y.max()
    if ymax <= 0:
        return []

    idx, props = sp_find_peaks(
        y,
        height=ymax * min_height_frac,
        prominence=ymax * min_prominence_frac,
    )
    if len(idx) == 0:
        return []

    widths = peak_widths(y, idx, rel_height=0.5)[0]
    dx = float(np.median(np.diff(rt))) if len(rt) > 1 else 0.01

    peaks = []
    for i, pi in enumerate(idx):
        half_w = widths[i] * dx / 2
        peaks.append({
            "rt": float(rt[pi]),
            "intensity": float(y[pi]),
            "start": float(max(rt[0], rt[pi] - half_w)),
            "end": float(min(rt[-1], rt[pi] + half_w)),
            "area": float(np.trapz(
                y[max(0, pi - int(widths[i])):pi + int(widths[i]) + 1],
                rt[max(0, pi - int(widths[i])):pi + int(widths[i]) + 1],
            )) if widths[i] > 0 else 0.0,
        })
    peaks.sort(key=lambda p: -p["intensity"])
    return peaks


# ----------------------------------------------------------------------------
# Peak list 导出
# ----------------------------------------------------------------------------

PEAKLIST_HEADER = (
    "# MS Viewer peak list\n"
    "# generated by MS Viewer (MIT License)\n"
)

# .mgf 的固定头字段（Mascot Generic Format，第三方谱库工具通用）
MGF_HEADER = """BEGIN IONS
TITLE={title}
PEPMASS={precursor:.6f}
CHARGE={charge}
RTINSECONDS={rt_sec:.3f}
SCANS={scan}
"""


def peaklist_rows(spec: MS2Spectrum, min_frac: float = 0.0):
    """
    把一张 MS2 谱拆成 (mz, intensity, relative) 三元组列表。

    relative = 相对强度（占该谱基峰的百分比），这是谱库比对最常用的量，
    MGF 标准也是用相对强度，所以导出时一并给出。
    """
    mz = np.asarray(spec.mz, dtype=np.float64)
    inten = np.asarray(spec.intensity, dtype=np.float64)
    if len(mz) == 0:
        return []
    imax = float(inten.max()) if inten.max() > 0 else 1.0
    rel = inten / imax * 100.0
    out = []
    for m, i, r in zip(mz, inten, rel):
        if r < min_frac * 100.0:
            continue
        out.append((float(m), float(i), float(r)))
    return out


def format_peaklist_txt(spec: MS2Spectrum, source: str = "",
                        min_frac: float = 0.0) -> str:
    """单张 MS2 的可读文本 peak list（带注释头，便于人工核对）"""
    charge = "1" if not spec.precursor_mz else "1"
    lines = [PEAKLIST_HEADER.rstrip()]
    if source:
        lines.append(f"# source: {source}")
    lines += [
        f"# scan: {spec.scan_num}",
        f"# precursor_mz: {spec.precursor_mz:.6f}",
        f"# rt_min: {spec.rt:.4f}",
        f"# charge: {charge}",
    ]
    if spec.collision_energy:
        lines.append(f"# collision_energy: {spec.collision_energy:g}")
    lines += [
        f"# peaks: {len(spec.mz)}",
        "#",
        "#        m/z          intensity     relative(%)",
    ]
    for m, i, r in peaklist_rows(spec, min_frac=min_frac):
        lines.append(f"{m:14.6f}  {i:16.2f}  {r:12.4f}")
    return "\n".join(lines) + "\n"


def format_peaklist_csv(specs: "list[MS2Spectrum] | MS2Spectrum",
                        source: str = "", min_frac: float = 0.0) -> str:
    """
    CSV peak list。支持传单张或列表 —— 列表时用 scan_num 区分是哪张谱，
    这样一个文件的全部 MS2 能存进一个文件，方便后续批量处理。
    """
    if isinstance(specs, MS2Spectrum):
        specs = [specs]
    head = "scan_num,precursor_mz,rt_min,collision_energy,mz,intensity,relative_pct"
    lines = [head]
    for spec in specs:
        ce = f"{spec.collision_energy:g}" if spec.collision_energy else ""
        for m, i, r in peaklist_rows(spec, min_frac=min_frac):
            lines.append(
                f"{spec.scan_num},{spec.precursor_mz:.6f},{spec.rt:.4f},"
                f"{ce},{m:.6f},{i:.2f},{r:.4f}")
    return "\n".join(lines) + "\n"


def format_peaklist_mgf(specs: "list[MS2Spectrum] | MS2Spectrum",
                        source: str = "", min_frac: float = 0.0,
                        charge: str = "1") -> str:
    """
    MGF 格式，可直接导入 GNPS / MS-DIAL / Sirius / NIST 等谱库工具。
    MGF 用相对强度（基峰 = 100），所以这里按相对强度输出。
    """
    if isinstance(specs, MS2Spectrum):
        specs = [specs]
    blocks = []
    for spec in specs:
        title = f"scan{spec.scan_num}_prec{spec.precursor_mz:.4f}"
        if source:
            title = f"{os.path.splitext(os.path.basename(source))[0]}_{title}"
        blocks.append(MGF_HEADER.format(
            title=title, precursor=spec.precursor_mz,
            charge=charge, rt_sec=spec.rt * 60.0, scan=spec.scan_num))
        for m, _i, r in peaklist_rows(spec, min_frac=min_frac):
            blocks.append(f"{m:.6f} {r:.4f}")
        blocks.append("END IONS\n")
    return "\n".join(blocks)


def save_peaklist(path: str, specs, fmt: str = "txt", source: str = "",
                  min_frac: float = 0.0, charge: str = "1") -> str:
    """
    把 peak list 写到文件。fmt 由调用方按扩展名决定：txt / csv / mgf / msp。

    返回实际写入的路径。
    """
    fmt = (fmt or "txt").lower().lstrip(".")
    if fmt == "csv":
        text = format_peaklist_csv(specs, source=source, min_frac=min_frac)
    elif fmt in ("mgf",):
        text = format_peaklist_mgf(specs, source=source, min_frac=min_frac,
                                   charge=charge)
    elif fmt in ("msp",):
        text = format_peaklist_msp(specs, source=source, min_frac=min_frac)
    else:
        # txt：单张时带完整注释头；多张时退化成 csv 风格的表
        if isinstance(specs, MS2Spectrum):
            text = format_peaklist_txt(specs, source=source, min_frac=min_frac)
        else:
            text = format_peaklist_csv(specs, source=source, min_frac=min_frac)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return path


def format_peaklist_msp(specs, source: str = "", min_frac: float = 0.0) -> str:
    """MSP 格式（NIST MS Search 通用）"""
    if isinstance(specs, MS2Spectrum):
        specs = [specs]
    out = []
    for spec in specs:
        name = f"scan {spec.scan_num} prec {spec.precursor_mz:.4f}"
        out.append(f"Name: {name}")
        out.append(f"PrecursorMZ: {spec.precursor_mz:.6f}")
        out.append(f"Precursor_type: [M+H]+")
        out.append(f"RT: {spec.rt * 60.0:.3f}")
        out.append(f"Num Peaks: {len(spec.mz)}")
        if spec.collision_energy:
            out.append(f"CollisionEnergy: {spec.collision_energy:g}")
        for m, _i, r in peaklist_rows(spec, min_frac=min_frac):
            out.append(f"{m:.6f}\t{r:.4f}")
        out.append("")
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------
# MS2 匹配
# ----------------------------------------------------------------------------

def match_ms2(
    data: MSData,
    target_mz: float,
    ppm: float = 20.0,
    rt_tolerance: Optional[float] = None,
    target_rt: Optional[float] = None,
) -> list[MS2Spectrum]:
    """
    找出 precursor m/z 匹配的所有 MS2 谱。

    重要：这是 DDA 数据，MS2 不是全采的。匹配不到就返回空列表，
    这不是 bug，是采集策略决定的事实。

    Args:
        data: MSData
        target_mz: 母离子 m/z
        ppm: precursor 容差 ppm（DDA 母离子选择有偏差，默认给宽些 20ppm）
        rt_tolerance: 若指定，只返回 RT 在 target_rt ± rt_tolerance 内的
        target_rt: 目标 RT

    Returns:
        MS2Spectrum 列表，按 RT 排序
    """
    if not data.ms2_list:
        return []

    delta = target_mz * ppm / 1e6
    lo, hi = target_mz - delta, target_mz + delta

    result = []
    for sp in data.ms2_list:
        if np.isnan(sp.precursor_mz):
            continue
        if not (lo <= sp.precursor_mz <= hi):
            continue
        if target_rt is not None and rt_tolerance is not None:
            if abs(sp.rt - target_rt) > rt_tolerance:
                continue
        result.append(sp)

    result.sort(key=lambda s: s.rt)
    return result


def has_ms2_coverage(data: MSData, target_mz: float, ppm: float = 20.0) -> bool:
    """判断该 m/z 是否有任何 MS2 采集记录"""
    if data.ms2_precursors.size == 0:
        return False
    delta = target_mz * ppm / 1e6
    return bool(np.any(np.abs(data.ms2_precursors - target_mz) <= delta))


# ----------------------------------------------------------------------------
# 工具
# ----------------------------------------------------------------------------

def format_intensity(value: float) -> str:
    """把强度格式化成 9.03E9 这种科学校验格式"""
    if not value:
        return "0"
    return f"{value:.2E}"


def summarize(data: MSData) -> str:
    """生成一行文件摘要，供 GUI 显示"""
    return (
        f"{data.label} | MS1 {data.ms1_count} | MS2 {data.ms2_count} | "
        f"RT {data.rt_min:.2f}-{data.rt_max:.2f} min | {data.polarity or '?'}"
    )
