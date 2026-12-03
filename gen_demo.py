"""
gen_demo.py - 从真实 mzXML 抽取匿名化 demo 数据

用途：跨整个 RT 范围均匀抽样，生成体积小、功能完整、不含任何样品名或
项目编号的演示文件，放进 examples/ 供他人试用。

用法：
    python gen_demo.py <源 mzXML> [输出路径]

例：
    python gen_demo.py D:\\data\\myrun.mzXML examples/demo_positive_mode.mzXML

源路径请从命令行传，不要写死在源码里 —— 硬编码的绝对路径会泄露你的
磁盘结构，文件名里还可能带着真实样品编号。
"""

import argparse
import os
import re
import sys
import zlib
import base64
import struct
import numpy as np
from pyteomics import mzxml

# 抽样策略：跨整个 RT 范围均匀抽，保证 demo 有完整色谱形状
# 每个抽样点保留 1 个 MS1 + 紧随其后的若干 MS2
SAMPLE_TARGET = 150      # 目标 MS1 扫描数
MS2_PER_POINT = 3        # 每个 MS1 后带走几个 MS2


def parse_args():
    ap = argparse.ArgumentParser(
        description="从真实 mzXML 抽取匿名化 demo 子集")
    ap.add_argument("src", help="源 mzXML 文件路径")
    ap.add_argument("dst", nargs="?",
                    default=os.path.join("examples", "demo_positive_mode.mzXML"),
                    help="输出路径（默认 examples/demo_positive_mode.mzXML）")
    return ap.parse_args()


def encode_peaks(mz, intensity):
    """把峰的 m/z 和 intensity 数组编码成 mzXML 的 base64+zlib 格式"""
    arr = np.empty(len(mz) * 2, dtype=">f8")
    arr[0::2] = mz
    arr[1::2] = intensity
    raw = arr.tobytes()
    comp = zlib.compress(raw, 9)
    return base64.b64encode(comp).decode("ascii"), len(comp)


def main():
    args = parse_args()
    src, dst = args.src, args.dst
    if not os.path.exists(src):
        raise SystemExit(f"[ERROR] 源文件不存在：{src}")

    print(f"读取 {src} ...")
    all_scans = []
    with mzxml.read(src) as r:
        for s in r:
            all_scans.append(s)

    total = len(all_scans)
    ms1_all = [i for i, s in enumerate(all_scans) if s.get("msLevel", 1) == 1]
    print(f"源文件共 {total} 个扫描，其中 MS1 {len(ms1_all)} 个")

    # 跨整个 RT 均匀抽样 MS1
    n_pick = min(SAMPLE_TARGET, len(ms1_all))
    pick_idx = np.linspace(0, len(ms1_all) - 1, n_pick).astype(int)
    chosen_ms1 = {ms1_all[i] for i in pick_idx}

    # 每个选中的 MS1 后面带走 MS2_PER_POINT 个 MS2
    keep = set()
    for i in sorted(chosen_ms1):
        keep.add(i)
        added = 0
        j = i + 1
        while j < total and added < MS2_PER_POINT:
            if all_scans[j].get("msLevel", 1) == 2:
                keep.add(j)
                added += 1
            elif all_scans[j].get("msLevel", 1) == 1:
                break
            j += 1

    scans = [all_scans[i] for i in sorted(keep)]

    print(f"抽取 {len(scans)} 个扫描（MS1 {sum(1 for s in scans if s.get('msLevel',1)==1)}）")

    ms1_n = sum(1 for s in scans if s.get("msLevel", 1) == 1)
    ms2_n = sum(1 for s in scans if s.get("msLevel", 2) == 2)
    print(f"  MS1={ms1_n}  MS2={ms2_n}")

    # 抽出元信息
    first = scans[0]
    polarity = first.get("polarity", "-")
    low_mz = first.get("lowMz", 70.0)
    high_mz = first.get("highMz", 1000.0)

    lines = []
    lines.append('<?xml version="1.0" encoding="ISO-8859-1"?>')
    lines.append('<mzXML xmlns="http://sashimi.sourceforge.net/schema_revision/mzXML_3.2"')
    lines.append('       xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"')
    lines.append('       xsi:schemaLocation="http://sashimi.sourceforge.net/schema_revision/mzXML_3.2 http://sashimi.sourceforge.net/schema_revision/mzXML_3.2/mzXML_idx_3.2.xsd">')
    lines.append(f'  <msRun scanCount="{len(scans)}" startTime="PT0S" endTime="PT720S">')
    lines.append('    <parentFile fileName="file:///demo_positive_mode.raw"')
    lines.append('                fileType="RAWData"/>')
    lines.append('    <msInstrument msInstrumentID="1">')
    lines.append('      <msManufacturer category="msManufacturer" value="Demo Instrument"/>')
    lines.append('      <msModel category="msModel" value="Demo Model"/>')
    lines.append('    </msInstrument>')
    lines.append('    <dataProcessing>')
    lines.append('      <software type="conversion" name="Anonymized demo subset" version="1.0"/>')
    lines.append('    </dataProcessing>')

    for idx, s in enumerate(scans, start=1):
        lvl = s.get("msLevel", 1)
        # pyteomics 读出的 retentionTime 单位是「分钟」，而 mzXML 规范要求写「秒」
        rt_min = float(s.get("retentionTime", 0))
        rt_sec = rt_min * 60.0
        mz = np.asarray(s.get("m/z array", []), dtype=np.float64)
        inten = np.asarray(s.get("intensity array", []), dtype=np.float64)

        if len(mz) == 0:
            continue

        b64, comp_len = encode_peaks(mz, inten)
        bp_idx = int(np.argmax(inten))
        base_peak_mz = float(mz[bp_idx])
        base_peak_int = float(inten[bp_idx])
        tic = float(inten.sum())

        # 保留 m/z 4 位小数精度（真实值不动，只做格式输出）
        attrs = [
            f'num="{idx}"',
            f'scanType="{"Full" if lvl == 1 else "MSn"}"',
            'centroided="1"',
            f'msLevel="{lvl}"',
            f'peaksCount="{len(mz)}"',
            f'polarity="{polarity}"',
            f'retentionTime="PT{rt_sec:.4f}S"',
            f'lowMz="{mz.min():.6f}"',
            f'highMz="{mz.max():.6f}"',
            f'basePeakMz="{base_peak_mz:.6f}"',
            f'basePeakIntensity="{base_peak_int:.6g}"',
            f'totIonCurrent="{tic:.6g}"',
            'msInstrumentID="1"',
        ]

        # MS2 加 precursorMz
        inner = ""
        prec = s.get("precursorMz")
        if lvl == 2 and prec:
            p0 = prec[0]
            pmz = float(p0.get("precursorMz", 0))
            attrs.append(f'collisionEnergy="{(float(p0.get("collisionEnergy") or 0)):.1f}"')
            inner = f'\n        <precursorMz precursorScanNum="0">{pmz:.6f}</precursorMz>'

        lines.append(f'    <scan {" ".join(attrs)}>{inner}')
        lines.append(f'      <peaks compressionType="zlib" compressedLen="{comp_len}" '
                     f'precision="64" byteOrder="network" contentType="m/z-int">{b64}</peaks>')
        lines.append('    </scan>')

    lines.append('  </msRun>')
    lines.append('</mzXML>')

    with open(dst, "w", encoding="ISO-8859-1") as f:
        f.write("\n".join(lines))

    size_mb = os.path.getsize(dst) / 1e6
    print(f"\n✓ 已生成 {dst}  ({size_mb:.2f} MB)")

    # 回读验证
    print("\n回读验证...")
    with mzxml.read(dst) as r:
        n1 = n2 = 0
        sample_ms2 = None
        for s in r:
            if s.get("msLevel", 1) == 1:
                n1 += 1
            else:
                n2 += 1
                if sample_ms2 is None and len(s.get("m/z array", [])) > 10:
                    sample_ms2 = s
        print(f"  回读 MS1={n1} MS2={n2}")
        if sample_ms2:
            prec = sample_ms2.get("precursorMz")
            pmz = prec[0].get("precursorMz") if prec else "?"
            print(f"  样例 MS2: prec={pmz} 碎片={len(sample_ms2.get('m/z array',[]))}")


if __name__ == "__main__":
    main()
