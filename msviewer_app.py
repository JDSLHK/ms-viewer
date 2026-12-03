"""
msviewer_app.py - MS Viewer 主界面

双模式：
    模式 A「QC 叠图」：多个 QC 文件 BPC/TIC 叠图，出报告用（原 QCBPCPlot 功能）
    模式 B「看图提取」：BPC -> 输入 m/z 提 XIC -> 点峰看 MS2

作者: JDSLHK
协议: MIT
"""

from __future__ import annotations

import os
import subprocess
import sys
import traceback

# ---- 必须在 import matplotlib 之前锁定 Qt 绑定为 PySide6 ----
# 本机同时装了 PyQt5/PyQt6/PySide6，matplotlib 默认可能选到 PyQt6，
# 导致 NavigationToolbar 类型与 PySide6 控件不兼容（addWidget 报类型错误）。
os.environ.setdefault("QT_API", "pyside6")

import numpy as np

import matplotlib
matplotlib.use("QtAgg")
# 中文字体配置：避免图上中文显示成方块
matplotlib.rcParams["font.sans-serif"] = [
    "Microsoft YaHei", "SimHei", "DengXian", "Arial Unicode MS", "DejaVu Sans",
]
matplotlib.rcParams["axes.unicode_minus"] = False   # 负号正常显示
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure
from matplotlib.ticker import AutoMinorLocator

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QFileDialog, QMessageBox, QGroupBox, QListWidget,
    QListWidgetItem, QRadioButton, QDialog, QLineEdit, QDoubleSpinBox,
    QSpinBox, QComboBox, QSplitter, QTableWidget, QTableWidgetItem,
    QHeaderView, QCheckBox, QTextEdit, QProgressBar, QButtonGroup,
)

from mscore import (
    MSData, MS2Spectrum, load_ms_data, get_bpc, extract_xic, find_peaks,
    match_ms2, has_ms2_coverage, format_intensity, summarize, save_peaklist,
)


MSCONVERT_DEFAULT = r"E:\programs\ProteoWizard\msconvert.exe"

# ProteoWizard 官方下载页。本程序不打包 msconvert —— 它依赖 Thermo/SCIEX/Bruker
# 等厂商专有 SDK，许可证不允许我们二次分发（详见 README「为什么不自带」）。
# 用户自己下载安装即是条款里的 end-user，只需同意厂商条款。
PWIZ_DOWNLOAD_URL = "https://www.proteowizard.org/download.html"

# MS2 母离子匹配容差（ppm）
# 为什么比 XIC 的 10 ppm 宽得多：
#   XIC 提取是「从 MS1 原始谱里按精确质量找峰」，10 ppm 足够且必须严格；
#   MS2 匹配是「找当初被挑去打二级的那个母离子」，而 DDA 母离子选择窗
#   通常 ±0.5~1 Da，加上用户往往只输 4 位小数（如 89.0200 实际 89.0232，
#   差 36 ppm），用 20 ppm 会大面积漏匹配。50 ppm 兼顾找回率和特异性。
MS2_MATCH_PPM = 50.0

# 配色（与 QCBPCPlot 保持一致，蓝主色）
COLOR_PRIMARY = "#2196F3"
COLOR_SUCCESS = "#4CAF50"
COLOR_WARN = "#FF9800"
COLOR_DANGER = "#F44336"
COLOR_MS2_BAND = "#B0BEC5"      # MS2 覆盖条底色
COLOR_MS2_MARK = "#546E7A"      # MS2 覆盖条里的竖线


def _si_formatter():
    """把 1.0e9 / 750000 这类刻度换成 1.0G / 750k。

    为什么不用 matplotlib 默认的科学计数：它会在 y 轴左上角写一个
    "1e7" 偏移量，正好压在刻度标签和曲线上，读图时很碍事。
    SI 前缀直接写进刻度本身，不需要偏移量。
    """
    from matplotlib.ticker import FuncFormatter

    units = ((1e12, "T"), (1e9, "G"), (1e6, "M"), (1e3, "k"))

    def fmt(x, _pos):
        if x == 0:
            return "0"
        ax = abs(x)
        for scale, suf in units:
            if ax >= scale:
                v = x / scale
                return f"{v:.1f}{suf}" if abs(v) < 100 else f"{v:.0f}{suf}"
        return f"{x:.0f}"

    return FuncFormatter(fmt)


def _series_colors(n: int):
    """给 n 条曲线分配区分度高的颜色。

    不要写 matplotlib.cm.tab10(np.linspace(0, 1, n)) —— tab10 是**离散**色标，
    这样取到的是分布在整个 0~1 上的采样点，n=3 时拿到的是第 1、6、10 号色
    （蓝、棕、青），蓝和青几乎分不清。必须按下标逐个取，才拿到相邻的前 n 色。
    超过 10 个文件时循环用色，并用不同线型区分（见 _QC_LINESTYLES）。
    """
    return [matplotlib.cm.tab10(i % 10) for i in range(n)]


_QC_LINESTYLES = ["-", "--", "-.", ":"]


def _apply_rt_axis(ax, rt_lo: float, rt_hi: float, pad_frac: float = 0.02):
    """按数据实测 RT 范围设定横轴，统一所有图的规则。

    规则：左端固定 0（色谱都是进样后从 0 开始采集，不从 0 起会显得截断），
    右端 = 实测最大 RT + 少量余量。绝不写死 12 / 20 min ——
    不同梯度的图横轴比例必须是真实的，否则比较 RT 位置没有意义。

    返回 (x0, x1) 方便调用方断言。
    """
    hi = float(rt_hi)
    lo = float(rt_lo)
    pad = (hi - lo) * pad_frac if hi > lo else 0.1
    ax.set_xlim(0.0, hi + pad)
    return 0.0, hi + pad


def _qc_linestyle(i: int) -> str:
    """超过 10 个文件后颜色开始复用，靠线型再拉开一层区分。"""
    return _QC_LINESTYLES[(i // 10) % len(_QC_LINESTYLES)]


# ---------------------------------------------------------------------------
# 后台解析线程
# ---------------------------------------------------------------------------

class LoadWorker(QThread):
    """后台加载 mzXML/mzML，避免界面卡死"""
    progress = Signal(str)
    finished_ok = Signal(object)   # MSData
    failed = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def run(self):
        try:
            self.progress.emit(f"正在解析 {os.path.basename(self.path)} ...")

            def cb(n):
                self.progress.emit(f"正在解析 {os.path.basename(self.path)} ... 已读 {n} 个扫描")

            data = load_ms_data(self.path, progress_cb=cb)
            self.finished_ok.emit(data)
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


class ConvertWorker(QThread):
    """raw/wiff -> mzXML/mzML 转换线程

    msconvert 对单个 raw 文件通常要跑几十秒到几分钟，期间如果界面没有任何
    反馈，用户会以为程序卡死。这里把 msconvert 的输出按行实时 emit 出去，
    主窗口直接显示进度。
    """
    log = Signal(str)            # 一行进度文本
    progress = Signal(int, int)  # (当前第几个, 总数)
    finished_ok = Signal(list)   # 转换成功且校验通过的 mzXML/mzML 路径
    failed = Signal(str)

    def __init__(self, raw_paths, out_dir, msconvert_exe, reuse_existing=True,
                 centroid=True, compress=True):
        super().__init__()
        self.raw_paths = raw_paths
        self.out_dir = out_dir
        self.msconvert_exe = msconvert_exe
        self.reuse_existing = reuse_existing
        self.centroid = centroid
        self.compress = compress
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            outputs = []
            total = len(self.raw_paths)
            for i, path in enumerate(self.raw_paths, 1):
                if self._cancel:
                    self.failed.emit("已取消转换")
                    return
                name = os.path.basename(path)
                self.progress.emit(i, total)
                self.log.emit(f"[{i}/{total}] 转换 {name} ...")
                out = convert_raw(
                    path, self.out_dir, self.msconvert_exe,
                    reuse_existing=self.reuse_existing,
                    on_log=self.log.emit,
                    centroid=self.centroid,
                    compress=self.compress,
                )
                outputs.append(out)
                self.log.emit(f"[{i}/{total}] 完成 {os.path.basename(out)}")
            self.finished_ok.emit(outputs)
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc()}")


def _ms_file_is_complete(path: str) -> tuple[bool, str]:
    """检查 mzML/mzXML 是否完整写完。

    为什么需要这个检查：
      msconvert 被中断（关软件、断电、Ctrl+C）时会留下一个**截断的**文件。
      旧版 convert_raw 只判断 os.path.exists()，于是这个半截文件会被当成
      "已转换过"永久复用，之后每次打开都报
      "Extra content at the end of the document"（用户本次遇到的就是这个）。
    做法：读文件尾部 8KB，确认有闭合标签。够便宜，也够可靠。
    """
    if not os.path.exists(path):
        return False, "文件不存在"
    size = os.path.getsize(path)
    if size < 1024:
        return False, f"文件过小（{size} 字节），疑似未写入"
    try:
        with open(path, "rb") as f:
            f.seek(max(0, size - 8192))
            tail = f.read()
    except OSError as e:
        return False, f"读取失败: {e}"
    low = tail.lower()
    ok = (b"</mzml>" in low) if path.lower().endswith(".mzml") else (b"</mzxml>" in low)
    if not ok:
        return False, "文件尾部没有闭合标签，疑似转换中断（文件不完整）"
    return True, ""


def convert_raw(path: str, out_dir: str, msconvert_exe: str,
                reuse_existing: bool = True, on_log=None,
                centroid: bool = True, compress: bool = True,
                extra_filters: str = "") -> str:
    """调用 ProteoWizard msconvert 把 raw/wiff 转成 mzXML/mzML

    体积控制的两个关键参数（缺一个体积就翻倍）：
      1. --filter "peakPicking vendor"  质心化
         profile 谱每个峰占十几个点，质心化后压成一个点。
         **不做这步体积会大 10 倍以上，比原始 raw 还大。**
      2. -z                             对 m/z-int 数组做 zlib 压缩
         再省 30~40%（base64 + zlib）。

    Args:
        reuse_existing: 输出已存在且**完整**时是否直接复用。
                        完整性校验不通过时会自动删掉重转。
        on_log: 接收进度文本的回调（逐行）
        centroid: 是否做质心化（peakPicking）
        compress: 是否开 -z 压缩
        extra_filters: 追加的 msconvert filter 表达式（如 "scanSum 1-"）
    """
    def log(msg):
        if on_log:
            on_log(msg)

    base = os.path.splitext(os.path.basename(path))[0]
    is_wiff = path.lower().endswith(".wiff")
    ext = ".mzML" if is_wiff else ".mzXML"
    out_path = os.path.join(out_dir, base + ext)

    if reuse_existing and os.path.exists(out_path):
        ok, why = _ms_file_is_complete(out_path)
        if ok:
            log(f"复用已存在的完整文件：{os.path.basename(out_path)}")
            return out_path
        log(f"已有文件不完整（{why}），重新转换")
        try:
            os.remove(out_path)
        except OSError as e:
            raise RuntimeError(
                f"无法删除损坏的旧文件（可能被其他程序占用）：\n{out_path}\n{e}")

    if not os.path.exists(msconvert_exe):
        raise FileNotFoundError(
            f"找不到 msconvert.exe：{msconvert_exe}\n"
            "请从 ProteoWizard 官网安装，或用菜单「文件 → 设置 msconvert 路径」指定。"
        )

    cmd = [msconvert_exe, path, "-o", out_dir,
           "--mzML" if is_wiff else "--mzXML",
           "--mz64", "--inten64"]

    # ---- 体积控制（顺序有讲究：先质心化，再压缩）----
    filters = []
    if centroid:
        # vendor 表示用仪器厂商自带的质心算法（比通用算法准），
        # 注意这个参数是单个参数值，必须整体加引号传给 msconvert
        filters.append("peakPicking vendor")
    if extra_filters.strip():
        filters.append(extra_filters.strip())
    for f in filters:
        cmd += ["--filter", f]

    if compress:
        cmd.append("-z")
    if is_wiff:
        cmd.append("--ignoreUnknownInstrumentError")

    log(f"调用 msconvert 转换 {os.path.basename(path)}")
    log(f"  {'质心化 peakPicking vendor' if centroid else '不质心化（体积会大 10 倍以上）'}"
        f" · {'zlib 压缩 -z' if compress else '不压缩'}")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    # 用 Popen 而不是 run：run 会阻塞到结束才返回，
    # 期间拿不到任何输出，无法做进度反馈。
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", bufsize=1, creationflags=flags,
    )
    last_lines: list[str] = []
    for line in proc.stdout:
        line = line.rstrip()
        if not line:
            continue
        last_lines.append(line)
        if len(last_lines) > 40:
            last_lines.pop(0)
        log(line)
    proc.wait()

    if proc.returncode != 0:
        raise RuntimeError(
            f"msconvert 转换失败（退出码 {proc.returncode}）：\n"
            + "\n".join(last_lines[-15:]))

    # 转换"成功"也要校验：msconvert 可能正常退出但文件没写完
    ok, why = _ms_file_is_complete(out_path)
    if not ok:
        raise RuntimeError(
            f"转换结束后文件仍不完整：{why}\n输出：{out_path}\n"
            "最后几行输出：\n" + "\n".join(last_lines[-10:]))
    return out_path


# ---------------------------------------------------------------------------
# 转换进度对话框
# ---------------------------------------------------------------------------

class ConvertDialog(QDialog):
    """raw/wiff 转换进度窗口

    为什么单独做窗口而不是只用状态栏：
      msconvert 一次要跑几十秒到几分钟，状态栏文字容易被忽略，
      用户不知道到底在动还是卡死了。这里给一个可见的进度条 + 实时日志，
      并且提供「在后台继续」——转换不阻塞主界面。
    """

    def __init__(self, parent, raw_paths, out_dir, msconvert_exe,
                 centroid=True, compress=True):
        super().__init__(parent)
        self.setWindowTitle("转换原始文件 → mzXML")
        self.setMinimumSize(720, 420)
        self.setModal(False)          # 非模态：转换期间主界面仍可操作
        self.outputs: list[str] = []
        self._ok = False

        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        self.head = QLabel(f"共 {len(raw_paths)} 个文件，输出目录：{out_dir}")
        self.head.setWordWrap(True)
        lay.addWidget(self.head)

        self.bar = QProgressBar()
        self.bar.setRange(0, len(raw_paths))
        self.bar.setValue(0)
        lay.addWidget(self.bar)

        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setStyleSheet(
            "font-family:Consolas,monospace; font-size:9pt; background:#1E1E1E; color:#D4D4D4;")
        lay.addWidget(self.log_view, 1)

        row = QHBoxLayout()
        row.addStretch()
        self.hide_btn = QPushButton("在后台继续")
        self.hide_btn.clicked.connect(self.hide)
        row.addWidget(self.hide_btn)
        self.cancel_btn = QPushButton("取消转换")
        self.cancel_btn.clicked.connect(self._on_cancel)
        row.addWidget(self.cancel_btn)
        self.close_btn = QPushButton("关闭")
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.close_btn)
        lay.addLayout(row)

        self._worker = ConvertWorker(
            raw_paths, out_dir, msconvert_exe,
            centroid=centroid, compress=compress)
        self._worker.log.connect(self._append)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)
        self._worker.start()

    def _append(self, line: str):
        self.log_view.append(line)
        sb = self.log_view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_progress(self, i, total):
        self.bar.setMaximum(total)
        self.bar.setValue(i - 1)
        self.head.setText(f"正在转换第 {i}/{total} 个文件 ...")

    def _on_ok(self, outputs):
        self._ok = True
        self.outputs = list(outputs)
        self.bar.setValue(self.bar.maximum())
        self.head.setText(f"转换完成，共 {len(outputs)} 个文件，正在加载...")
        self._append("\n=== 全部转换完成 ===")
        self.cancel_btn.setEnabled(False)
        self.hide_btn.setEnabled(False)
        self.close_btn.setEnabled(True)
        # 只在窗口仍然可见时自动关闭；用户已点「在后台继续」就不要硬弹回来
        if self.isVisible():
            QTimer.singleShot(800, self.accept)

    def _on_fail(self, msg):
        self._append("\n=== 转换失败 ===")
        self._append(msg)
        self.head.setText("转换失败，详见下方日志")
        self.bar.setStyleSheet("QProgressBar::chunk { background:#E53935; }")
        self.cancel_btn.setEnabled(False)
        self.hide_btn.setEnabled(False)     # 已失败，无需「后台继续」
        self.close_btn.setEnabled(True)
        self.close_btn.setDefault(True)

    def _on_cancel(self):
        if self._worker.isRunning():
            self._worker.cancel()
            self._append("已请求取消，等待当前文件收尾...")
            self.cancel_btn.setEnabled(False)

    def results(self):
        return self._ok, self.outputs


# ---------------------------------------------------------------------------
# msconvert 路径管理（持久化 + 自动探测）
# ---------------------------------------------------------------------------

SETTINGS_ORG = "JDSLHK"
SETTINGS_APP = "MSViewer"
KEY_MSCONVERT = "msconvert/path"
KEY_CENTROID = "convert/centroid"
KEY_COMPRESS = "convert/compress"

# 常见安装位置，按命中概率排序
MSCONVERT_CANDIDATES = [
    r"E:\programs\ProteoWizard\msconvert.exe",
    r"C:\Program Files\ProteoWizard\ProteoWizard 3.0.2\msconvert.exe",
    r"C:\Program Files\ProteoWizard\ProteoWizard 3.0.1\msconvert.exe",
    r"C:\Program Files\ProteoWizard\ProteoWizard 3.0.0\msconvert.exe",
    r"C:\Program Files (x86)\ProteoWizard\msconvert.exe",
    r"D:\Program Files\ProteoWizard\msconvert.exe",
    r"D:\proteowizard\msconvert.exe",
    r"C:\ProteoWizard\msconvert.exe",
]


def _settings():
    from PySide6.QtCore import QSettings
    return QSettings(SETTINGS_ORG, SETTINGS_APP)


def find_msconvert() -> tuple[str, str]:
    """找一个可用的 msconvert.exe。

    Returns:
        (path, source)  source 取值：
          "saved"   —— 上次用户手动指定/自动探测过并已记住
          "auto"    —— 本次在常见安装位置自动探测到
          "missing" —— 都没找到
    """
    st = _settings()

    saved = st.value(KEY_MSCONVERT, "", type=str)
    if saved and os.path.exists(saved):
        return saved, "saved"

    # 上次记住的路径失效了（换机器/卸载重装），继续往下探测
    for cand in MSCONVERT_CANDIDATES:
        if os.path.exists(cand):
            st.setValue(KEY_MSCONVERT, cand)
            return cand, "auto"

    # 兜底：在 PATH 里找
    import shutil as _sh
    which = _sh.which("msconvert")
    if which:
        st.setValue(KEY_MSCONVERT, which)
        return which, "auto"

    return "", "missing"


def save_msconvert(path: str):
    _settings().setValue(KEY_MSCONVERT, path)


# 窗口几何相关的键。**只允许清这些**——
# QSettings.clear() 是全局核弹，会把 msconvert 路径和转换选项一起清掉。
GEOMETRY_KEYS = ("geometry", "windowState", "window/geometry", "window/state")


def reset_geometry(settings=None):
    """只清窗口几何，保留 msconvert 路径与转换选项。

    v1.2 为了修「窗口跑到副屏」曾用 QSettings.clear()，结果连带清掉了
    msconvert 路径，导致「记住路径」永远不会生效。这里收窄到最小集合。
    """
    st = settings if settings is not None else _settings()
    for k in GEOMETRY_KEYS:
        if st.contains(k):
            st.remove(k)
    st.sync()


# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------

class MsconvertBadge(QPushButton):
    """
    顶栏的 msconvert 状态徽章。

    为什么要做成按钮而不是 QLabel：
      用户看到"没加载"的第一反应就是想点它去设置。用 QPushButton 天然可点、
      有按下反馈，比给 QLabel 装 eventFilter 更可靠，也不用担心点到别的控件。

    为什么放在顶栏而不是状态栏右下角：
      状态栏右下角那 9pt 小字，用户扫一眼根本注意不到 —— 之前就是这样，
      每次开软件都要去菜单里翻一遍才知道要不要设路径。
      放到顶栏、跟「转换 raw...」按钮挨着，看到按钮就看到状态。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(30)
        self.setFocusPolicy(Qt.NoFocus)
        self._ok = False

    def set_state(self, ok: bool, path: str = "", source: str = ""):
        self._ok = ok
        if ok:
            # 只显示文件名，不显示目录 —— 目录太占地方，会把左栏撑宽、
            # 挤压文件列表。完整路径在悬停提示里。
            self.setText(f"msconvert 已加载　{os.path.basename(path)}")
            self.setStyleSheet(
                "QPushButton {"
                "  color:#1B5E20; background:#E8F5E9;"
                "  border:1px solid #66BB6A; border-left:5px solid #43A047;"
                "  border-radius:4px;"
                "  padding:4px 10px; font-size:9pt; font-weight:bold;"
                "  text-align:left;"
                "}"
                "QPushButton:hover { background:#C8E6C9; }")
            src = {"saved": "上次记住的路径", "auto": "自动探测到的",
                   "picked": "刚手动指定的"}.get(source, "")
            self.setToolTip(f"{src}\n{path}\n\n点击可更换 msconvert 路径")
        else:
            self.setText("未加载 msconvert　点此设置")
            self.setStyleSheet(
                "QPushButton {"
                "  color:#B71C1C; background:#FFEBEE;"
                "  border:1px solid #E57373; border-left:5px solid #E53935;"
                "  border-radius:4px;"
                "  padding:4px 10px; font-size:9pt; font-weight:bold;"
                "  text-align:left;"
                "}"
                "QPushButton:hover { background:#FFCDD2; }")
            self.setToolTip(
                "转换 .raw / .wiff 需要 ProteoWizard 的 msconvert.exe\n"
                "没加载也不影响直接打开 mzXML / mzML\n\n点击选择路径")


def _short_path(path: str, keep: int = 2) -> str:
    """路径只显示末几级，太长会把整个顶栏挤歪。"""
    if not path:
        return ""
    parts = os.path.normpath(path).split(os.sep)
    tail = parts[-keep:] if len(parts) > keep else parts
    return "...\\" + "\\".join(tail) if len(parts) > keep else "\\".join(tail)


class MSViewerWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle("MS Viewer - BPC / XIC / MS2 查看器")
        # 最小尺寸不能太大：1920x1080 屏扣掉任务栏后只有 1040 高，
        # 之前设 1400x900 会被窗口边框撑到 1416x939，几乎顶满屏幕，
        # 在 1366x768 的笔记本上则直接溢出屏幕。
        self.setMinimumSize(1100, 700)

        self.msconvert_exe = MSCONVERT_DEFAULT
        # 启动时自动找 msconvert：优先读上次记住的路径，其次探测常见安装位置
        self._msconvert_source = "missing"
        self.msconvert_exe, self._msconvert_source = find_msconvert()

        # 转换选项（持久化）：质心化 + zlib 压缩，两个都开才能把体积压下来
        st = _settings()
        self.opt_centroid = st.value(KEY_CENTROID, True, type=bool)
        self.opt_compress = st.value(KEY_COMPRESS, True, type=bool)

        self.loaded: dict[str, MSData] = {}     # label -> MSData
        self.current: MSData | None = None
        self._worker = None
        self._xic_rt = None
        self._xic_int = None
        self._peaks: list[dict] = []
        self._ms2_markers = []                  # 当前文件 MS2 覆盖的 RT 列表

        # --- MS2 切换状态（同一 m/z 常有多张二级谱）---
        self._ms2_specs: list = []              # 当前 m/z 匹配到的所有 MS2 谱
        self._ms2_idx: int = -1                 # 当前正在看第几张（0 基）
        self._xic_target_mz: float | None = None   # 上图当前 XIC 的 m/z
        self._xic_tol_ppm: float = 10.0
        self._xic_tol_width: float | None = None

        self._build_ui()
        self._build_menu()
        self._setup_shortcuts()
        self.setAcceptDrops(True)   # 拖文件进窗口直接打开，见 dropEvent
        self._center_on_screen()

    def _setup_shortcuts(self):
        """MS2 谱快速切换快捷键"""
        from PySide6.QtGui import QShortcut, QKeySequence
        for keys, step in (
            ("Ctrl+Left", -1), ("Up", -1),
            ("Ctrl+Right", 1), ("Down", 1),
        ):
            sc = QShortcut(QKeySequence(keys), self)
            sc.activated.connect(lambda s=step: self._step_ms2(s))

    def _center_on_screen(self):
        """把窗口放到主屏中央，并硬性限制在可用区域内。

        为什么要这么保守：
          1. 本机是双屏（主屏 DELL E2422HS @(0,0)，副屏 DELL E2216H @(1920,-56)），
             exe 启动瞬间用 screenAt(QCursor.pos()) 判断屏幕并不可靠
             ——实测打过包的 exe 会把窗口丢到 x=2172 的副屏上，用户盯主屏看不见。
          2. Qt 本身在多屏/远程桌面下也会把窗口恢复到屏幕外坐标。
        所以这里不再猜"用户想看哪块屏"，直接用 primaryScreen()，
        再把位置 clamp 进该屏的 availableGeometry，保证一定可见。
        """
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()

        # 尺寸：不超过屏幕可用区域，也不小于一个能用的下限
        w = min(1400, max(geo.width() - 80, 640))
        h = min(900, max(geo.height() - 80, 480))
        w = min(w, geo.width())
        h = min(h, geo.height())

        x = geo.x() + max(0, (geo.width() - w) // 2)
        y = geo.y() + max(0, (geo.height() - h) // 2)

        # 硬 clamp：确保左右上下都不出界（防 DPI 缩放/边框带来的偏差）
        x = max(geo.x(), min(x, geo.x() + geo.width() - w))
        y = max(geo.y(), min(y, geo.y() + geo.height() - h))

        self.resize(w, h)
        self.move(x, y)

    def showEvent(self, event):
        """show() 之后再做一次位置校正。

        原因：__init__ 里的 _center_on_screen() 执行时窗口还没显示，
        布局尚未展开（实际尺寸会被 setMinimumSize 和控件撑大），
        窗口管理器随后会用自己算的位置覆盖 move() 的结果。
        在 showEvent 里强制校正才能保证最终位置正确。
        """
        super().showEvent(event)
        if not getattr(self, "_placed", False):
            self._placed = True
            self._center_on_screen()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(10, 8, 10, 8)
        root.setSpacing(8)

        # ---------- 顶部：文件 + 参数 ----------
        top = QWidget()
        top_layout = QHBoxLayout(top)
        top_layout.setContentsMargins(0, 0, 0, 0)
        top_layout.setSpacing(8)

        # 文件组
        file_group = QGroupBox("文件")
        fl = QVBoxLayout(file_group)
        fl.setSpacing(5)
        btns = QHBoxLayout()
        self.add_btn = QPushButton("添加文件...")
        self.add_btn.setToolTip("添加 mzXML/mzML 直接打开；raw/wiff 会自动提示选择输出目录并转换")
        self.add_btn.clicked.connect(self._on_add_files)
        self.convert_btn = QPushButton("转换 raw...")
        self.convert_btn.setToolTip("只转换 .raw/.wiff 为 mzXML（不打开），转换完成后自动加载")
        self.convert_btn.clicked.connect(self._on_convert_only)
        self.clear_btn = QPushButton("清空")
        self.clear_btn.clicked.connect(self._on_clear)
        btns.addWidget(self.add_btn)
        btns.addWidget(self.convert_btn)
        btns.addWidget(self.clear_btn)
        btns.addStretch()
        fl.addLayout(btns)

        # msconvert 状态徽章：紧挨在转换按钮下方，一眼可见且可点击
        self.msconv_badge = MsconvertBadge()
        self.msconv_badge.clicked.connect(self._on_badge_clicked)
        fl.addWidget(self.msconv_badge)

        self.file_list = QListWidget()
        self.file_list.setMaximumHeight(110)
        self.file_list.setMinimumWidth(320)
        # 列表和输入框默认会自己吃掉拖放（QLineEdit 会把文件路径当文本插进去），
        # 关掉它们才能让拖放冒泡到主窗口的 dropEvent。
        self.file_list.setAcceptDrops(False)
        self.file_list.setStyleSheet(f"""
            QListWidget {{ border:1px solid #ccc; background:white; outline:none; }}
            QListWidget::item {{ padding:4px 8px; border-bottom:1px solid #eee; }}
            QListWidget::item:selected {{ background:{COLOR_PRIMARY}; color:white; }}
        """)
        self.file_list.currentItemChanged.connect(self._on_file_changed)
        fl.addWidget(self.file_list)
        top_layout.addWidget(file_group, stretch=2)

        # 参数组
        param_group = QGroupBox("提取参数")
        pg = QGridLayout(param_group)
        pg.setSpacing(6)

        pg.addWidget(QLabel("目标 m/z"), 0, 0)
        self.mz_input = QLineEdit()
        self.mz_input.setPlaceholderText("如 146.9651（4 位小数）")
        self.mz_input.setMinimumWidth(150)
        # QLineEdit 默认接受拖放，会把文件路径当文本粘进来（变成一个 m/z 错误值）。
        # 关掉，让拖放交给主窗口处理成「打开文件」。
        self.mz_input.setAcceptDrops(False)
        self.mz_input.returnPressed.connect(self._on_extract)
        pg.addWidget(self.mz_input, 0, 1)

        pg.addWidget(QLabel("质量容差"), 0, 2)
        tol_row = QHBoxLayout()
        self.tol_value = QDoubleSpinBox()
        self.tol_value.setRange(0.1, 500)
        self.tol_value.setValue(10.0)
        self.tol_value.setDecimals(1)
        self.tol_value.setSingleStep(5)
        self.tol_unit = QComboBox()
        self.tol_unit.addItems(["ppm", "Da"])
        tol_row.addWidget(self.tol_value)
        tol_row.addWidget(self.tol_unit)
        pg.addLayout(tol_row, 0, 3)

        self.extract_btn = QPushButton("提取 XIC")
        self.extract_btn.setStyleSheet(
            f"background:{COLOR_SUCCESS}; color:white; font-weight:bold;")
        self.extract_btn.setMinimumHeight(30)
        self.extract_btn.clicked.connect(self._on_extract)
        pg.addWidget(self.extract_btn, 1, 0, 1, 2)

        self.reset_btn = QPushButton("查看 BPC 图")
        self.reset_btn.setToolTip("清除 XIC 提取，回到该文件的基峰色谱（BPC）全貌")
        self.reset_btn.clicked.connect(self._on_reset_bpc)
        pg.addWidget(self.reset_btn, 1, 2, 1, 2)

        pg.setColumnStretch(1, 1)
        pg.setColumnStretch(3, 1)
        top_layout.addWidget(param_group, stretch=3)

        # 模式切换
        mode_group = QGroupBox("模式")
        mg = QVBoxLayout(mode_group)
        self.mode_viewer = QRadioButton("看图提取")
        self.mode_qc = QRadioButton("QC 叠图")
        self.mode_viewer.setChecked(True)
        mg.addWidget(self.mode_viewer)
        mg.addWidget(self.mode_qc)

        # QC 叠图的两种画法。默认 Stack（上下堆叠、各自归一化），
        # 这是出 QC 报告最常用的——因为不同样品绝对强度差几倍，
        # 叠在一根轴上必然有一条被压成平线。
        self.qc_style_box = QGroupBox("叠图方式")
        qg = QVBoxLayout(self.qc_style_box)
        qg.setContentsMargins(8, 6, 8, 6)
        qg.setSpacing(2)
        self.qc_stack = QRadioButton("Stack 堆叠")
        self.qc_stack.setToolTip("每个文件一条独立子图，各自归一化到 100%，上下排列")
        self.qc_overlay = QRadioButton("Overlay 重叠")
        self.qc_overlay.setToolTip("所有文件画在同一根坐标轴上，色标区分")
        self.qc_stack.setChecked(True)
        qg.addWidget(self.qc_stack)
        qg.addWidget(self.qc_overlay)

        # 归一化开关：默认开。关掉后按绝对强度画，用来比较样品间信号量差异
        # （QC 响应是否衰减、不同批次进样量是否一致，这时看的就是绝对强度）。
        self.qc_normalize = QCheckBox("归一化到基峰 100%")
        self.qc_normalize.setChecked(True)
        self.qc_normalize.setToolTip(
            "勾选：每条曲线各自缩放到基峰=100%，看峰形和 RT 是否对齐\n"
            "取消：按绝对强度画，用来看样品间信号量差异")
        self.qc_normalize.toggled.connect(self._on_qc_style_changed)
        qg.addWidget(self.qc_normalize)

        # 三种模式必须互斥，所以建立一个按钮组；叠图方式单独一组
        self.mode_grp = QButtonGroup(self)
        self.mode_grp.addButton(self.mode_viewer)
        self.mode_grp.addButton(self.mode_qc)
        self.qc_style_grp = QButtonGroup(self)
        self.qc_style_grp.addButton(self.qc_stack)
        self.qc_style_grp.addButton(self.qc_overlay)

        mg.addWidget(self.qc_style_box)
        # 只连 mode_qc 的 toggled：一次切换这个信号只会发一次。
        # 若把 mode_viewer 也连上，两个 radio 的 toggled 都会进来
        # （一个变 false、一个变 true），同一次操作跑两遍逻辑。
        self.mode_qc.toggled.connect(self._on_mode_changed)
        self.qc_stack.toggled.connect(self._on_qc_style_changed)
        self.qc_overlay.toggled.connect(self._on_qc_style_changed)
        top_layout.addWidget(mode_group)

        root.addWidget(top)

        # ---------- 全宽提示条：紧贴顶栏下方，只在 msconvert 缺失时出现 ----------
        # 位置很关键：徽章在左上角，提示条就压在它下面，视线一路往下扫，
        # 不可能漏。放在窗口最底部（原先放在 splitter 之后）就白做了 ——
        # 底部那条跟状态栏挤在一起，用户根本不会往那儿看。
        self.msconv_banner = QLabel()
        self.msconv_banner.setWordWrap(True)
        self.msconv_banner.setStyleSheet(
            "background:#FFF8E1; color:#6D4C00;"
            " border:1px solid #FFC107; border-left:6px solid #FF8F00;"
            " border-radius:4px; padding:8px 12px; font-size:10pt;")
        self.msconv_banner.setTextFormat(Qt.RichText)
        self.msconv_banner.setOpenExternalLinks(False)
        self.msconv_banner.linkActivated.connect(self._on_banner_link)
        self.msconv_banner.hide()
        root.addWidget(self.msconv_banner)

        # ---------- 中部：上下两栏图 ----------
        splitter = QSplitter(Qt.Vertical)
        self.splitter = splitter

        # 上图：BPC / XIC
        upper = QWidget()
        ul = QVBoxLayout(upper)
        ul.setContentsMargins(0, 0, 0, 0)
        ul.setSpacing(2)
        self.fig_chrom = Figure(figsize=(12, 4), dpi=100)
        self.canvas_chrom = FigureCanvas(self.fig_chrom)
        self.toolbar_chrom = NavigationToolbar(self.canvas_chrom, "色谱图工具栏")
        ul.addWidget(self.toolbar_chrom)
        ul.addWidget(self.canvas_chrom)
        # 图表点击 -> 找 MS2
        self.canvas_chrom.mpl_connect("button_press_event", self._on_chrom_click)
        splitter.addWidget(upper)

        # 下图：MS2
        lower = QWidget()
        self._ms2_panel = lower
        ll = QVBoxLayout(lower)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(2)
        ms2_header = QHBoxLayout()
        self.ms2_title = QLabel("MS2 谱（在 XIC 图上点击峰，或直接输入 m/z 后选谱）")
        self.ms2_title.setStyleSheet("font-weight:bold; color:#333;")
        ms2_header.addWidget(self.ms2_title)
        ms2_header.addStretch()

        # 上一张 / 下一张 切换按钮（同一 m/z 常有多张 MS2）
        self.ms2_prev_btn = QPushButton("◀ 上一张")
        self.ms2_prev_btn.setToolTip("上一张 MS2 谱（Ctrl+← / ↑）")
        self.ms2_prev_btn.setFixedWidth(88)
        self.ms2_prev_btn.clicked.connect(lambda: self._step_ms2(-1))
        ms2_header.addWidget(self.ms2_prev_btn)

        self.ms2_idx_label = QLabel("— / —")
        self.ms2_idx_label.setStyleSheet(
            "color:#2196F3; font-weight:bold; padding:0 6px; min-width:56px;")
        self.ms2_idx_label.setAlignment(Qt.AlignCenter)
        ms2_header.addWidget(self.ms2_idx_label)

        self.ms2_next_btn = QPushButton("下一张 ▶")
        self.ms2_next_btn.setToolTip("下一张 MS2 谱（Ctrl+→ / ↓）")
        self.ms2_next_btn.setFixedWidth(88)
        self.ms2_next_btn.clicked.connect(lambda: self._step_ms2(1))
        ms2_header.addWidget(self.ms2_next_btn)

        ms2_header.addWidget(QLabel("MS2 列表:"))
        self.ms2_combo = QComboBox()
        self.ms2_combo.setMinimumWidth(300)
        self.ms2_combo.currentIndexChanged.connect(self._on_ms2_selected)
        ms2_header.addWidget(self.ms2_combo)
        ll.addLayout(ms2_header)

        self.fig_ms2 = Figure(figsize=(12, 3), dpi=100)
        self.canvas_ms2 = FigureCanvas(self.fig_ms2)
        self.toolbar_ms2 = NavigationToolbar(self.canvas_ms2, "MS2工具栏")
        # 右键菜单：图区和 peak list 一起存，看谱时最常用
        self.canvas_ms2.setContextMenuPolicy(Qt.CustomContextMenu)
        self.canvas_ms2.customContextMenuRequested.connect(
            self._on_ms2_context_menu)
        ll.addWidget(self.toolbar_ms2)
        ll.addWidget(self.canvas_ms2)
        splitter.addWidget(lower)

        splitter.setSizes([420, 320])
        root.addWidget(splitter, stretch=1)

        # ---------- 底部：状态 ----------
        self.status = QLabel("就绪 · 请添加 mzXML / mzML / raw / wiff 文件")
        self.status.setStyleSheet("color:#555; padding:2px;")
        self.statusBar().addWidget(self.status, 1)

        # 状态栏右下角保留一份精简状态（看明细/悬停看完整路径用）。
        # 它不是主要提示，主要提示已经上移到顶栏徽章了。
        self.msconv_label = QLabel()
        self.msconv_label.setStyleSheet(
            "padding:2px 8px; font-size:8pt; border-radius:3px;")
        self.statusBar().addPermanentWidget(self.msconv_label)
        self.msconv_label.setCursor(Qt.PointingHandCursor)
        self.msconv_label.setToolTip("点击设置 msconvert 路径")
        self.msconv_label.installEventFilter(self)
        self._refresh_msconvert_label()

        # 初始状态：看图提取模式，QC 画法选择器不可用、MS2 面板展开
        if hasattr(self, "qc_style_box"):
            self.qc_style_box.setEnabled(False)
        self._draw_placeholder()

    def _refresh_msconvert_label(self):
        """刷新三处 msconvert 状态：顶栏徽章（主）+ 全宽提示条 + 状态栏（辅）。

        为什么这么较真地摆三处：
          用户的原话是"每次打开都不知道要不要选择 msconvert 路径"。
          原来只有状态栏右下角一行 9pt 小字，等于没提示。
          现在主提示做成顶栏按钮（看到「转换 raw...」就看到它），
          缺失时再压一条全宽黄条，加载成功后自动收起。
        """
        path = self.msconvert_exe
        ok = bool(path) and os.path.exists(path)

        # ---- 1. 顶栏徽章 ----
        if hasattr(self, "msconv_badge"):
            self.msconv_badge.set_state(
                ok, path, self._msconvert_source if ok else "")

        # ---- 2. 全宽提示条（仅缺失时显示）----
        if hasattr(self, "msconv_banner"):
            if ok:
                self.msconv_banner.hide()
            else:
                self.msconv_banner.setText(
                    "<b>未检测到 msconvert</b> —— "
                    "打开 mzXML / mzML <b>完全不受影响</b>；"
                    "只有要转 .raw / .wiff 时才需要它。"
                    "　<a href=\"set\" style=\"color:#C62828;"
                    " text-decoration:underline;\">"
                    "<b>① 已装好，点此选择 msconvert.exe</b></a>"
                    "　<span style=\"color:#8D6E00;\">｜</span>"
                    "　<a href=\"download\" style=\"color:#0D47A1;"
                    " text-decoration:underline;\">"
                    "<b>② 还没装，前往下载 ProteoWizard →</b></a>")
                self.msconv_banner.show()

        # ---- 3. 状态栏精简标签 ----
        if not hasattr(self, "msconv_label"):
            return
        if ok:
            src = {"saved": "已记住", "auto": "自动找到",
                   "picked": "刚指定"}.get(self._msconvert_source, "")
            tag = f" · {src}" if src else ""
            self.msconv_label.setText("● msconvert 已加载")
            self.msconv_label.setStyleSheet(
                "color:#1B5E20; background:#E8F5E9; padding:2px 8px;"
                " font-size:8pt; border-radius:3px;")
            self.msconv_label.setToolTip(f"{path}{tag}\n点击可重新设置")
        else:
            self.msconv_label.setText("● 未找到 msconvert")
            self.msconv_label.setStyleSheet(
                "color:#B71C1C; background:#FFEBEE; padding:2px 8px;"
                " font-size:8pt; border-radius:3px;")
            self.msconv_label.setToolTip(
                "转换 .raw/.wiff 需要 ProteoWizard 的 msconvert.exe\n点击选择路径")

        # ---- 4. 启动时的就绪提示：直接说清楚"要不要去设路径" ----
        if hasattr(self, "status"):
            if ok:
                self.status.setText(
                    f"就绪 · msconvert 已加载（{_short_path(path, 1)}）"
                    "，可直接打开 mzXML / mzML，或拖入 raw / wiff 转换")
            else:
                self.status.setText(
                    "就绪 · 未加载 msconvert：打开 mzXML / mzML 不受影响，"
                    "转 raw / wiff 请点上方黄色提示条设置路径")

    def _on_badge_clicked(self):
        """徽章点击：已加载时给个'更换/继续用'的选择，未加载时直接选路径"""
        if self.msconvert_exe and os.path.exists(self.msconvert_exe):
            box = QMessageBox(self)
            box.setWindowTitle("msconvert 已加载")
            box.setText("当前 msconvert 路径：")
            box.setInformativeText(self.msconvert_exe)
            box.setDetailedText(
                "状态："
                + {"saved": "上次记住的路径", "auto": "自动探测到的",
                   "picked": "刚手动指定的"}.get(self._msconvert_source, "")
                + "\n\n已经可以直接转换 .raw / .wiff 了，无需再做任何设置。\n"
                  "只有想换一个 msconvert 版本时才需要重新选择。")
            b_keep = box.addButton("继续使用", QMessageBox.AcceptRole)
            b_change = box.addButton("更换路径...", QMessageBox.ActionRole)
            box.addButton("打开所在文件夹", QMessageBox.ActionRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_change:
                self._on_set_msconvert()
            elif clicked is not b_keep and clicked is not None:
                try:
                    os.startfile(os.path.dirname(self.msconvert_exe))
                except Exception:
                    pass
        else:
            # 未加载：直接弹选择框会很尴尬 —— 用户可能压根还没装。
            # 先给两条路：去下载 / 已装好去选路径。
            box = QMessageBox(self)
            box.setWindowTitle("还没有 msconvert")
            box.setText(
                "打开 mzXML / mzML <b>不需要</b> msconvert，"
                "只有要读 .raw / .wiff 时才需要。")
            box.setInformativeText(
                "已经装过 ProteoWizard？选「选择 msconvert.exe」。\n"
                "还没装？选「前往下载」。")
            b_pick = box.addButton("选择 msconvert.exe", QMessageBox.AcceptRole)
            b_dl = box.addButton("前往下载 ProteoWizard", QMessageBox.ActionRole)
            box.addButton("以后再说", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_pick:
                self._on_set_msconvert()
            elif clicked is b_dl:
                self._open_pwiz_download()

    def eventFilter(self, obj, event):
        """点击状态栏的 msconvert 标签 -> 打开路径设置"""
        from PySide6.QtCore import QEvent
        if obj is self.msconv_label and event.type() == QEvent.MouseButtonRelease:
            self._on_set_msconvert()
            return True
        return super().eventFilter(obj, event)

    def _build_menu(self):
        m = self.menuBar()
        fm = m.addMenu("文件(&F)")

        a = QAction("添加文件...", self)
        a.triggered.connect(self._on_add_files)
        fm.addAction(a)

        a = QAction("设置 msconvert 路径...", self)
        a.triggered.connect(self._on_set_msconvert)
        fm.addAction(a)

        a = QAction("下载 ProteoWizard（msconvert）...", self)
        a.setToolTip("打开官方下载页。只在需要读 .raw / .wiff 时才用得上；"
                     "打开 mzXML / mzML 不需要 msconvert")
        a.triggered.connect(self._open_pwiz_download)
        fm.addAction(a)

        a = QAction("转换选项（质心化 / 压缩）...", self)
        a.triggered.connect(self._on_set_convert_options)
        fm.addAction(a)

        fm.addSeparator()
        a = QAction("导出图片（当前图 / MS2 谱）...", self)
        a.triggered.connect(self._on_export_png)
        fm.addAction(a)

        a = QAction("导出 peak list（当前 MS2 谱）...", self)
        a.triggered.connect(self._on_export_peaklist_current)
        fm.addAction(a)

        a = QAction("导出 peak list（该 m/z 全部 MS2）...", self)
        a.triggered.connect(self._on_export_peaklist_all)
        fm.addAction(a)

        fm.addSeparator()
        a = QAction("退出", self)
        a.triggered.connect(self.close)
        fm.addAction(a)

        hm = m.addMenu("帮助(&H)")
        a = QAction("关于", self)
        a.triggered.connect(self._on_about)
        hm.addAction(a)

    def _draw_placeholder(self):
        self.fig_chrom.clear()
        ax = self.fig_chrom.add_subplot(111)
        ax.text(0.5, 0.5, "① 添加文件  →  ② 选一个文件  →  ③ 输入 m/z 提取",
                ha="center", va="center", fontsize=13, color="#999",
                transform=ax.transAxes)
        ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        self.canvas_chrom.draw_idle()

        self.fig_ms2.clear()
        ax2 = self.fig_ms2.add_subplot(111)
        ax2.text(0.5, 0.5, "MS2 谱图区", ha="center", va="center",
                 fontsize=12, color="#bbb", transform=ax2.transAxes)
        ax2.set_xticks([]); ax2.set_yticks([])
        for s in ax2.spines.values():
            s.set_visible(False)
        self.canvas_ms2.draw_idle()

    # ------------------------------------------------------------- 文件操作
    def _on_banner_link(self, link: str):
        """黄色横幅上的两个链接。

        set      → 已装好，去选 msconvert.exe
        download → 还没装，打开 ProteoWizard 官方下载页

        分成两个链接而不是一个"去设置"：用户第一次遇到这事时往往
        连 msconvert 是什么都不知道，只给"选择路径"等于让他去选一个
        还不存在的文件。
        """
        if link == "download":
            self._open_pwiz_download()
        else:
            self._on_set_msconvert()

    def _open_pwiz_download(self):
        """打开 ProteoWizard 官方下载页。

        直接给个链接，而不是在程序里塞一个"下载器"：
        用户自己去官网下，他就是许可条款里的 end-user，只需同意厂商条款；
        我们代下/代打包就变成再分发方，要独自扛 Thermo/SCIEX/Bruker 六家的条款。
        """
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        ok = QDesktopServices.openUrl(QUrl(PWIZ_DOWNLOAD_URL))
        if ok:
            self.status.setText(
                f"已在浏览器打开 ProteoWizard 下载页（{PWIZ_DOWNLOAD_URL}）"
                " · 安装后回到本程序点红色徽章指定 msconvert.exe")
        else:
            QMessageBox.information(
                self, "下载 ProteoWizard",
                "没能自动打开浏览器，请手动访问：\n\n"
                f"{PWIZ_DOWNLOAD_URL}\n\n"
                "选 Windows 64-bit 的 .msi 安装包，装完回到本程序，"
                "点左上角红色徽章指定 msconvert.exe。\n\n"
                "提示：打开 mzXML / mzML 不需要 msconvert，"
                "只有要读 .raw / .wiff 时才需要。")

    def _on_set_msconvert(self):
        start_dir = ""
        if self.msconvert_exe and os.path.exists(self.msconvert_exe):
            start_dir = os.path.dirname(self.msconvert_exe)
        p, _ = QFileDialog.getOpenFileName(
            self, "选择 msconvert.exe（ProteoWizard）", start_dir,
            "msconvert (msconvert.exe);;可执行文件 (*.exe);;所有文件 (*.*)")
        if not p:
            return
        if os.path.basename(p).lower() != "msconvert.exe":
            r = QMessageBox.question(
                self, "确认路径",
                f"选中的不是 msconvert.exe：\n{p}\n\n仍然使用这个文件吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        self.msconvert_exe = p
        self._msconvert_source = "picked"
        save_msconvert(p)                    # 持久化：下次打开自动加载
        self._refresh_msconvert_label()
        self.status.setText(f"msconvert 已记住：{p}")

    def _on_set_convert_options(self):
        """转换选项对话框：质心化 / zlib 压缩"""
        dlg = QDialog(self)
        dlg.setWindowTitle("转换选项")
        dlg.setMinimumWidth(460)
        v = QVBoxLayout(dlg)
        v.setSpacing(10)

        info = QLabel(
            "体积控制的两个关键参数。<b>两个都开</b>才能把 mzXML 压到最小。")
        info.setWordWrap(True)
        v.addWidget(info)

        cb1 = QCheckBox("质心化 --filter \"peakPicking vendor\"")
        cb1.setChecked(self.opt_centroid)
        cb1.setToolTip("profile 谱每个峰占十几个点，质心化后压成一个点。\n"
                       "不做这步体积会大 10 倍以上，比 raw 还大。")
        v.addWidget(cb1)

        cb2 = QCheckBox("zlib 压缩 -z")
        cb2.setChecked(self.opt_compress)
        cb2.setToolTip("对 m/z-int 数组做 zlib 压缩（base64+zlib），再省 30~40%")
        v.addWidget(cb2)

        tip = QLabel("提示：质心化会改变峰形（每个峰只剩一个点），\n"
                     "但如果只做 BPC/XIC/MS2 查看，质心化数据完全够用且更快。")
        tip.setStyleSheet("color:#666; font-size:9pt;")
        tip.setWordWrap(True)
        v.addWidget(tip)

        row = QHBoxLayout()
        row.addStretch()
        ok = QPushButton("确定")
        ok.setDefault(True)
        ok.clicked.connect(dlg.accept)
        cancel = QPushButton("取消")
        cancel.clicked.connect(dlg.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        v.addLayout(row)

        if dlg.exec() == QDialog.Accepted:
            self.opt_centroid = cb1.isChecked()
            self.opt_compress = cb2.isChecked()
            st = _settings()
            st.setValue(KEY_CENTROID, self.opt_centroid)
            st.setValue(KEY_COMPRESS, self.opt_compress)
            parts = []
            parts.append("质心化" if self.opt_centroid else "不质心化")
            parts.append("zlib 压缩" if self.opt_compress else "不压缩")
            self.status.setText("转换选项已保存：" + " · ".join(parts))

    def _on_add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择质谱数据文件", "",
            "质谱数据 (*.mzXML *.mzML *.raw *.wiff);;"
            "mzXML (*.mzXML);;mzML (*.mzML);;"
            "Thermo raw (*.raw);;SCIEX wiff (*.wiff);;所有文件 (*.*)"
        )
        if not paths:
            return
        self.add_paths(paths)

    # ---------------------------------------------------------- 拖拽打开
    # README 上写了「直接把文件拖进窗口」，但之前并没有实现——用户照着做
    # 会发现窗口毫无反应。Qt 的默认行为是忽略拖放，必须显式打开 acceptDrops
    # 并实现 dragEnterEvent / dropEvent，两者缺一都会静默失败。
    DRAG_EXTS = (".mzxml", ".mzml", ".raw", ".wiff")

    def dragEnterEvent(self, event):
        """只接受含质谱文件的拖放；其他类型直接拒绝，以免鼠标变成"可放下"却无反应。"""
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(self.DRAG_EXTS):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragMoveEvent(self, event):
        # 不给这个实现，某些平台（Windows 上拖过子控件时）会在 enter 之后又收回。
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        paths = [p for p in paths if p.lower().endswith(self.DRAG_EXTS)]
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        self.add_paths(paths)

    def add_paths(self, paths: list[str]):
        """把一批文件路径加进列表并决定先看哪个。

        从「添加文件…」和拖放两条路共用，逻辑只写一遍——否则两边迟早不一致
        （比如一边处理了 raw、另一边忘了）。

        进来先 normpath：QFileDialog 给的是反斜杠，拖放给的 toLocalFile()
        是正斜杠。_add_file_item 按字符串判重，不统一的话同一个文件
        用两种方式各加一次，列表里会出现两条一模一样的。
        """
        paths = [os.path.normpath(p) for p in paths]

        raw_like = [p for p in paths if p.lower().endswith((".raw", ".wiff"))]
        direct = [p for p in paths if p.lower().endswith((".mzxml", ".mzml"))]

        # 先加可直接读的，并立刻选中第一个 -> 自动出 BPC
        first_direct = None
        for p in direct:
            self._add_file_item(p)
            if first_direct is None:
                first_direct = p

        if first_direct is not None:
            # 选中即触发 _on_file_changed -> 后台加载 -> _after_load -> 画 BPC
            self._select_file(first_direct)
            self.status.setText(
                f"已添加 {len(direct)} 个文件，正在加载 {os.path.basename(first_direct)} ...")

        # raw/wiff 走转换流程
        if raw_like:
            if not self._ensure_msconvert():
                return
            out_dir = QFileDialog.getExistingDirectory(
                self, "选择转换输出目录（raw/wiff 需要先转 mzXML）")
            if not out_dir:
                self.status.setText("已取消转换，raw/wiff 文件未添加")
                return
            # 本次已经有可看的 mzXML 时，转换完只加列表、不抢当前画面，
            # 否则会把用户正在看的图切走。只有"纯 raw 添加"才自动加载。
            self._convert_and_add(raw_like, out_dir, auto_load=not direct)

    def _select_file(self, path: str):
        """在列表里选中指定路径的文件"""
        for i in range(self.file_list.count()):
            if self.file_list.item(i).data(Qt.UserRole) == path:
                self.file_list.setCurrentRow(i)
                return

    def _on_convert_only(self):
        """「转换 raw...」按钮：只转换，转完自动加载第一个并展示 BPC。"""
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择要转换的原始文件", "",
            "Thermo raw (*.raw);;SCIEX wiff (*.wiff);;所有文件 (*.*)")
        if not paths:
            return
        raw_like = [p for p in paths if p.lower().endswith((".raw", ".wiff"))]
        if not raw_like:
            QMessageBox.information(
                self, "无需转换",
                "选中的文件已经是 mzXML/mzML，请直接用「添加文件...」打开。")
            return
        if not self._ensure_msconvert():
            return
        # 默认输出到源文件同级的 mzXML 子目录，省掉每次手选
        default_dir = os.path.join(os.path.dirname(raw_like[0]), "mzXML")
        out_dir = QFileDialog.getExistingDirectory(
            self, f"选择转换输出目录（默认建议 {default_dir}）",
            default_dir if os.path.isdir(default_dir) else os.path.dirname(raw_like[0]))
        if not out_dir:
            self.status.setText("已取消转换")
            return
        self._convert_and_add(raw_like, out_dir)

    def _add_file_item(self, path: str):
        label = os.path.splitext(os.path.basename(path))[0]
        for i in range(self.file_list.count()):
            if self.file_list.item(i).data(Qt.UserRole) == path:
                return
        item = QListWidgetItem(label)
        item.setData(Qt.UserRole, path)
        item.setToolTip(path)
        self.file_list.addItem(item)

    def _ask_missing_msconvert(self) -> str:
        """缺 msconvert 时问用户怎么办，返回 'pick' / 'download' / 'cancel'。

        单独抽出来是为了可测：QMessageBox.exec() 是模态阻塞，
        测试里没法点按钮，只能把这一层替换掉（见 test_v16.py D 段）。
        把弹窗逻辑和决策逻辑混在一起，测试要么卡死、要么只能测到一半。
        """
        box = QMessageBox(self)
        box.setWindowTitle("转换需要 msconvert")
        box.setText(
            "转换 .raw / .wiff 需要 ProteoWizard 的 msconvert.exe，当前还没找到。")
        box.setInformativeText(
            "已经装过？选「选择 msconvert.exe」。\n"
            "还没装？选「前往下载」（官方页，Windows 64-bit 的 .msi）。")
        b_pick = box.addButton("选择 msconvert.exe", QMessageBox.AcceptRole)
        b_dl = box.addButton("前往下载 ProteoWizard", QMessageBox.ActionRole)
        box.addButton("取消转换", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is b_pick:
            return "pick"
        if clicked is b_dl:
            return "download"
        return "cancel"

    def _ensure_msconvert(self) -> bool:
        """
        转换前的前置检查：没有 msconvert 就先让用户设好。

        放在"选完 raw 文件、还没选输出目录"这一步拦截，而不是等转换窗口
        弹出来才报错 —— 后者用户白选了一次输出目录，体验很差。

        Returns:
            True 可以直接转；False 用户放弃
        """
        if self.msconvert_exe and os.path.exists(self.msconvert_exe):
            return True

        choice = self._ask_missing_msconvert()
        if choice == "download":
            self._open_pwiz_download()
            self.status.setText("已打开 ProteoWizard 下载页，装好后重新转换")
            return False
        if choice != "pick":
            self.status.setText("已取消：没有 msconvert，无法转换 raw/wiff")
            return False

        self._on_set_msconvert()
        if self.msconvert_exe and os.path.exists(self.msconvert_exe):
            return True

        self.status.setText("仍未设置有效的 msconvert，无法转换 raw/wiff")
        return False

    def _convert_and_add(self, raw_paths, out_dir, auto_load=True):
        """弹转换进度窗口；转完自动加载第一个 mzXML 并展示 BPC。

        用非模态 + 信号驱动，而不是 exec() 后读 results()：
        用户可能点「在后台继续」把窗口藏起来继续看别的图，
        此时 exec() 会一直阻塞，转换完了也不会自动加载。

        Args:
            auto_load: 转换完是否自动选中并加载第一个结果。
                       用户本次只加 raw 时为 True（他要看的就是这个）；
                       同时加了 mzXML 时为 False（别把正在看的图切走）。
        """
        dlg = ConvertDialog(self, raw_paths, out_dir, self.msconvert_exe,
                            centroid=self.opt_centroid,
                            compress=self.opt_compress)
        self._convert_dlg = dlg
        if auto_load:
            dlg._worker.finished_ok.connect(self._on_convert_loaded)
        else:
            dlg._worker.finished_ok.connect(self._on_convert_added_only)
        dlg._worker.failed.connect(
            lambda e: self.status.setText("转换失败，详见日志窗口"))
        dlg.show()

    def _on_convert_added_only(self, outputs):
        """只加入列表，不切换当前画面（用户已经在看别的文件了）。"""
        if not outputs:
            return
        for p in outputs:
            self._add_file_item(p)
        self.status.setText(
            f"转换完成（{len(outputs)} 个），已加入文件列表，可从左侧切换查看")

    def _on_convert_loaded(self, outputs):
        """转换成功的统一收口：加入列表并自动加载第一个。"""
        if not outputs:
            self.status.setText("转换未产出文件")
            return
        for p in outputs:
            self._add_file_item(p)
        first = outputs[0]
        self.status.setText(
            f"转换完成（{len(outputs)} 个），正在加载 {os.path.basename(first)} ...")

        # 选中即触发 _on_file_changed（currentItemChanged 信号）
        before = getattr(self, "_pending_path", None)
        self._select_file(first)
        app = QApplication.instance()
        if app is not None:
            app.processEvents()      # 让信号同步派发出去

        # 兜底：若列表原本为空、setCurrentRow 没触发信号（currentRow 已等于目标行），
        # 则显式调一次。不加这个判断会导致同一文件启动两个 LoadWorker 互相覆盖。
        if getattr(self, "_pending_path", None) == before:
            self._on_file_changed(self.file_list.currentItem(), None)

    def _on_convert_done(self, outputs):
        """兼容旧调用路径（保留）"""
        for p in outputs:
            self._add_file_item(p)
        if outputs:
            self._select_file(outputs[0])
        self.status.setText(f"转换完成，已添加 {len(outputs)} 个文件")

    def _on_clear(self):
        self.file_list.clear()
        self.loaded.clear()
        self.current = None
        self.ms2_combo.clear()
        self._draw_placeholder()
        self.status.setText("已清空")
    def _on_file_changed(self, cur, prev):
        if cur is None:
            return
        path = cur.data(Qt.UserRole)
        if not path:
            return

        # 已加载过直接切换
        if path in self.loaded:
            self.current = self.loaded[path]
            self._after_load(self.current)
            return

        # 后台加载
        self.status.setText(f"正在加载 {os.path.basename(path)} ...（大文件约需 5-20 秒）")
        self._pending_path = path
        self._loader = LoadWorker(path)
        self._loader.progress.connect(lambda s: self.status.setText(s))
        self._loader.finished_ok.connect(self._on_load_done)
        self._loader.failed.connect(self._on_load_failed)
        self._loader.start()

    def _on_load_done(self, data: MSData):
        self.loaded[data.path] = data
        # 用户可能在解析期间又切了别的文件。只有仍选中这个文件时才切图，
        # 否则会把用户刚点开的另一个文件覆盖掉。
        pending = getattr(self, "_pending_path", None)
        if pending is not None and pending != data.path:
            self.status.setText(f"{os.path.basename(data.path)} 已解析并缓存")
            # 缓存下来的文件在 QC 叠图里同样有意义：重刷一次，
            # 用户批量加文件时能看到图逐渐变全，而不是一动不动。
            self._on_files_settled()
            return
        self.current = data
        self._after_load(data)
        # 批量添加时 _after_load 只画最后完成的那个文件，
        # QC 模式下要再把全集叠一遍
        self._on_files_settled()
        # QC 队列里还有就继续加载下一个
        if getattr(self, "_qc_queue", None):
            self._pending_path = None
            self._load_next_in_queue()
    def _on_load_failed(self, msg):
        # 队列里一个文件坏了不能卡住整个 QC 叠图，跳过继续
        if getattr(self, "_qc_queue", None):
            self._pending_path = None
            self._load_next_in_queue()
        # 给出可操作的建议，而不是只把 traceback 甩给用户
        hint = ""
        low = msg.lower()
        if "extra content at the end" in low or "syntaxerror" in low:
            hint = (
                "\n\n可能原因：这个 mzXML/mzML 文件不完整。\n"
                "常见于 raw→mzXML 转换被中断（关软件、断电、取消）。\n"
                "解决办法：用「转换 raw...」重新转换一次，"
                "本版会自动识别并删除不完整的旧文件。"
            )
        elif "no such file" in low or "filenotfound" in low:
            hint = "\n\n文件不存在或已被移动/删除。"
        QMessageBox.critical(self, "解析失败", msg + hint)
        self.status.setText("解析失败")

    def _after_load(self, data: MSData):
        """文件加载完成后的统一收口：建标记 + 清空上一个文件的残留状态 + 画图。

        必须清空 XIC / MS2 状态：切文件后如果还留着上一个文件的 m/z 和 MS2 列表，
        _redraw_current_chrom() 会用**旧文件**的 MS2 列表在新图上画红线，
        出现"红线指向不存在的位置"这种鬼故事。
        """
        self._ms2_markers = sorted({s.rt for s in data.ms2_list}) if data.ms2_list else []

        # 清空上一个文件的提取状态
        self._xic_rt = None
        self._xic_int = None
        self._peaks = []
        self._xic_target_mz = None
        self._ms2_specs = []
        self._ms2_idx = -1
        self._pending_path = None
        self.ms2_combo.blockSignals(True)
        self.ms2_combo.clear()
        self.ms2_combo.blockSignals(False)
        self._update_ms2_nav()
        self._clear_ms2()
        try:
            self.mz_input.clear()
        except Exception:
            pass

        self.status.setText(
            f"{data.label} · MS1 {data.ms1_count} 扫描 · MS2 {data.ms2_count} 谱 · "
            f"RT {data.rt_min:.2f}-{data.rt_max:.2f} min · 极性 {data.polarity or '?'}"
        )
        if self.mode_qc.isChecked():
            # QC 模式下状态栏要显示叠图信息，不能被单文件摘要覆盖，
            # 所以先画叠图（它会自己写状态栏），单文件摘要只在看图模式下用。
            self._draw_qc()
        else:
            self._draw_bpc()

    # --------------------------------------------------------------- 绘图
    def _draw_ms2_band(self, ax, rt_min, rt_max):
        """在色谱图底部画一条「MS2 覆盖条」。

        为什么不用「每张谱画一条竖线顶到天花板」：
        一张 DDA 文件常有几百上千张 MS2，等间距铺满画布就变成一排栅栏，
        把 XIC 曲线整片盖住（第一版就踩了这个坑）。
        改成底部一条窄带 + 半透明填充，既能看出哪段 RT 有二级采集、
        密集程度如何，又完全不碰曲线上方的主体区域。
        """
        if not self._ms2_markers:
            return
        y0, y1 = -0.085, -0.035          # axes 坐标（负值 = 轴下方）
        ax.axhspan(y0, y1, color=COLOR_MS2_BAND, alpha=0.35,
                   transform=ax.get_xaxis_transform(), zorder=1, lw=0)
        ax.vlines(self._ms2_markers, y0, y1,
                  color=COLOR_MS2_MARK, linewidth=0.35, alpha=0.75,
                  transform=ax.get_xaxis_transform(), zorder=2)
        ax.text(rt_min, (y0 + y1) / 2, " MS2 ", fontsize=7,
                color="#37474F", va="center", ha="left",
                transform=ax.get_xaxis_transform(), zorder=3,
                bbox=dict(boxstyle="round,pad=0.15", facecolor="white",
                          edgecolor="none", alpha=0.85))

    def _draw_current_ms2_line(self, ax, ymax):
        """红线标出当前正在看的那张 MS2 的 RT（上图与下图左右对应）。"""
        if not (0 <= self._ms2_idx < len(self._ms2_specs)):
            return
        spec = self._ms2_specs[self._ms2_idx]
        ax.axvline(spec.rt, color="#E53935", linewidth=2.0,
                   linestyle="--", alpha=0.95, zorder=5)
        ax.annotate(
            f"scan {spec.scan_num}", xy=(spec.rt, ymax * 0.86),
            xytext=(6, 0), textcoords="offset points",
            fontsize=9, fontweight="bold", color="#E53935",
            ha="left", va="center", zorder=7,
            bbox=dict(boxstyle="round,pad=0.25", facecolor="white",
                      edgecolor="#E53935", linewidth=1.0, alpha=0.95),
        )

    def _draw_bpc(self):
        if self.current is None:
            return
        rt, bpc = get_bpc(self.current)
        if len(rt) == 0:
            return

        self.fig_chrom.clear()
        ax = self.fig_chrom.add_subplot(111)
        ax.plot(rt, bpc, color=COLOR_PRIMARY, linewidth=0.9)
        ax.fill_between(rt, bpc, color=COLOR_PRIMARY, alpha=0.15)

        ax.set_xlabel("Retention Time (min)", fontsize=10)
        ax.set_ylabel("Intensity", fontsize=10)
        ax.set_title(f"BPC · {self.current.label}", fontsize=11, loc="left")
        # 横轴严格按这个文件的实际采集时间范围，不写死 12 / 20 min。
        # 从 0 起、到最后一个扫描点略留余量：这样不同梯度（5 min 小分子、
        # 60 min 蛋白组）的图横轴比例才是真实的，不会被统一拉成同一条轴。
        _apply_rt_axis(ax, float(rt.min()), float(rt.max()))
        ax.text(1.0, 1.015,
                f"采集 {self.current.rt_min:.2f} – {self.current.rt_max:.2f} min"
                f" · {len(rt)} 个 MS1 扫描",
                transform=ax.transAxes, ha="right", va="bottom",
                fontsize=8, color="#78909C")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.yaxis.set_major_formatter(_si_formatter())
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        ax.grid(axis="y", linestyle=":", alpha=0.4)

        ymax = float(bpc.max()) if bpc.max() > 0 else 1.0
        ax.set_ylim(0, ymax * 1.08)       # 顶部留白，红线标签不压曲线峰

        self._draw_ms2_band(ax, float(rt.min()), float(rt.max()))
        self._draw_current_ms2_line(ax, ymax)

        self.fig_chrom.tight_layout()
        self.canvas_chrom.draw_idle()
        self._xic_rt, self._xic_int = rt, bpc
        self._peaks = []
        # BPC 状态：清掉 XIC 上下文，避免点图误触发 MS2 查找
        self._xic_target_mz = None

    def _draw_qc(self):
        """QC 叠图模式：按当前选择的画法渲染（Stack 堆叠 / Overlay 重叠）。"""
        files = [self.loaded[self.file_list.item(i).data(Qt.UserRole)]
                 for i in range(self.file_list.count())
                 if self.file_list.item(i).data(Qt.UserRole) in self.loaded]
        if not files:
            self.fig_chrom.clear()
            ax = self.fig_chrom.add_subplot(111)
            msg = ("QC 叠图：还没有加载完的文件\n"
                   "请先「添加文件…」，等解析完成后再切到 QC 叠图")
            if self.file_list.count() > len(files):
                msg = (f"QC 叠图：{self.file_list.count()} 个文件里只有 "
                       f"{len(files)} 个解析完成，正在等其余文件…")
            ax.text(0.5, 0.5, msg, ha="center", va="center", fontsize=11,
                    color="#888", transform=ax.transAxes)
            ax.set_xticks([]); ax.set_yticks([])
            for s in ax.spines.values():
                s.set_visible(False)
            self.canvas_chrom.draw_idle()
            self.status.setText(f"QC 叠图：等待文件解析完成（{len(files)}/"
                                f"{self.file_list.count()}）")
            return

        if self.qc_overlay.isChecked():
            self._draw_qc_overlay(files)
        else:
            self._draw_qc_stack(files)

    def _draw_qc_stack(self, files):
        """Stack：每个文件一条独立子图。归一化时各自到 100%。"""
        n = len(files)
        norm_on = self._qc_norm_on()
        self.fig_chrom.clear()
        axes = self.fig_chrom.subplots(n, 1, sharex=True)
        if n == 1:
            axes = [axes]
        colors = _series_colors(n)

        rt_max = 0.0
        for i, d in enumerate(files):
            rt, bpc = get_bpc(d)
            if len(rt) == 0:
                continue
            rt_max = max(rt_max, rt.max())
            local_max = bpc.max()
            if norm_on:
                y = bpc / local_max * 100 if local_max > 0 else bpc
            else:
                y = bpc

            ax = axes[i]
            ax.plot(rt, y, color=colors[i], linewidth=0.7)
            if norm_on:
                ax.set_ylim(0, 110)
                ax.set_yticks([0, 50, 100])
                ax.set_ylabel("%", fontsize=8)
            else:
                ymax = float(y.max()) if len(y) and y.max() > 0 else 1.0
                ax.set_ylim(0, ymax * 1.08)
                ax.yaxis.set_major_formatter(_si_formatter())
                ax.set_ylabel("Intensity", fontsize=8)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.text(1.01, 0.95, f"NL: {format_intensity(local_max)}\n{d.label}",
                    transform=ax.transAxes, fontsize=7, va="top", ha="left",
                    color=colors[i])

        if rt_max > 0:
            _apply_rt_axis(axes[-1], 0.0, rt_max, pad_frac=0.05)
        axes[-1].set_xlabel("Time (min)", fontsize=10)
        self.fig_chrom.tight_layout(rect=[0, 0, 0.85, 1])
        self.canvas_chrom.draw_idle()
        tail = "各自归一化到基峰 100%" if norm_on else "绝对强度"
        self.status.setText(f"QC 叠图 · Stack：{n} 个文件（{tail}）")

    def _draw_qc_overlay(self, files):
        """Overlay：所有文件画在同一根轴上，色标 + 线型区分。"""
        n = len(files)
        norm_on = self._qc_norm_on()
        self.fig_chrom.clear()
        ax = self.fig_chrom.add_subplot(111)
        colors = _series_colors(n)

        rt_max = 0.0
        plotted = 0
        global_max = 0.0
        sim_pairs = 0          # 曲线高度重合的对数
        prev_y = None
        prev_n = 0
        for i, d in enumerate(files):
            rt, bpc = get_bpc(d)
            if len(rt) == 0:
                continue
            plotted += 1
            rt_max = max(rt_max, rt.max())
            local_max = bpc.max()
            global_max = max(global_max, local_max)
            if norm_on:
                y = bpc / local_max * 100 if local_max > 0 else bpc
            else:
                y = bpc
            # 判断是否与上一条几乎完全重合（长度一致且逐点差异极小）。
            # 用于提示"看起来只有一条线其实叠了好几条"，避免误判成画丢了。
            if prev_y is not None and len(y) == prev_n and prev_n > 0:
                diff = np.abs(np.asarray(y, float) - np.asarray(prev_y, float))
                if diff.max() < 0.5:
                    sim_pairs += 1
            prev_y, prev_n = y, len(y)
            # alpha 不能太实：多条曲线在峰顶必然高度重合，
            # 不透明的话后画的会整条盖住先画的，看起来像只有一条线。
            ax.plot(rt, y, color=colors[i], linewidth=0.9, alpha=0.7,
                    linestyle=_qc_linestyle(i),
                    label=f"{d.label}  (NL {format_intensity(local_max)})")

        ax.set_xlabel("Time (min)", fontsize=10)
        if norm_on:
            ax.set_ylabel("相对强度 (%)", fontsize=10)
            ax.set_ylim(0, 118)
            ax.set_yticks([0, 50, 100])
            sub = "各自归一化到基峰 100%"
        else:
            ax.set_ylabel("Intensity", fontsize=10)
            ax.set_ylim(0, (global_max or 1.0) * 1.18)
            ax.yaxis.set_major_formatter(_si_formatter())
            sub = "绝对强度"
        ax.set_title(f"QC 叠图 · Overlay（{plotted} 个文件，{sub}）",
                     fontsize=11, loc="left")
        # 曲线完全重合时补一句说明，否则用户会以为"只画了一条"
        if sim_pairs:
            ax.text(0.0, -0.155,
                    f"注：其中 {sim_pairs} 条曲线与相邻曲线几乎完全重合，"
                    "视觉上重叠成一条（可在上方取消归一化看出差异）",
                    transform=ax.transAxes, fontsize=8, color="#FF8F00",
                    ha="left", va="top")
        if rt_max > 0:
            _apply_rt_axis(ax, 0.0, rt_max, pad_frac=0.05)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.xaxis.set_minor_locator(AutoMinorLocator())
        ax.grid(axis="y", linestyle=":", alpha=0.4)
        ax.legend(fontsize=8, frameon=False, loc="upper right",
                  bbox_to_anchor=(1.0, 1.0))
        self.fig_chrom.tight_layout()
        self.canvas_chrom.draw_idle()
        self.status.setText(
            f"QC 叠图 · Overlay：{plotted} 个文件（{sub}）")
    # --------------------------------------------------------- 模式切换响应
    def _on_mode_changed(self, _checked=None):
        """模式切换后立刻重画。

        没有这个槽函数时，切到「QC 叠图」界面不会有任何反应 ——
        用户必须再去点一下文件列表才触发重绘，看起来就像点了没生效。
        """
        in_qc = self.mode_qc.isChecked()
        # QC 模式下 QC 画法才有意义，看图模式下灰掉
        if hasattr(self, "qc_style_box"):
            self.qc_style_box.setEnabled(in_qc)
        # QC 叠图是全文件概览，下图（单张 MS2）没有意义，收起来腾地方
        if hasattr(self, "splitter"):
            self._set_ms2_panel_visible(not in_qc)

        if in_qc:
            # 只加载了第一个文件时，叠图只有一条曲线，用户会以为没反应。
            # 进 QC 模式先把剩余文件补加载上（串行），边加载边刷图。
            self._ensure_all_loaded()
            self._draw_qc()
        elif self.current is not None:
            self._redraw_current_chrom()
        else:
            self._draw_placeholder()

    def _on_qc_style_changed(self, _checked=None):
        """Stack / Overlay 切换后重画（仅 QC 模式下生效）。"""
        if self.mode_qc.isChecked():
            self._draw_qc()

    def _qc_norm_on(self) -> bool:
        """归一化开关状态。老版本没有这个控件时默认归一化，保持行为不变。"""
        cb = getattr(self, "qc_normalize", None)
        return True if cb is None else cb.isChecked()

    def _set_ms2_panel_visible(self, visible: bool):
        """收起/展开下栏 MS2 面板。

        QSplitter 只能 setVisible，收起后上栏自动占满；再展开时
        QSplitter 会记住原先的比例，不用手工恢复 sizes。
        """
        if not hasattr(self, "_ms2_panel"):
            return
        self._ms2_panel.setVisible(visible)

    def _on_files_settled(self):
        """文件列表发生变化（新增/解析完成/清空）后的统一收口。

        QC 叠图需要「所有文件都解析完」才画得全，所以每有一个文件解析完成
        都要重刷一次；否则用户会看到只画了第一个文件的叠图。
        """
        if self.mode_qc.isChecked():
            self._draw_qc()

    # ------------------------------------------------- QC 批量补加载
    def _pending_loads(self) -> list:
        """列表里还没解析的文件路径（保持列表顺序）。

        只收真实存在的文件：文件被删/被移走后如果不滤掉，
        进入 QC 模式会对着一个不存在的路径起 LoadWorker，
        未捕获异常落在 Qt 线程里会直接崩进程（不是弹个错误框那么温和）。
        """
        out = []
        for i in range(self.file_list.count()):
            p = self.file_list.item(i).data(Qt.UserRole)
            if p and p not in self.loaded and os.path.exists(p):
                out.append(p)
        return out

    def _ensure_all_loaded(self):
        """QC 叠图前把列表里所有未解析的文件依次加载出来。

        为什么必须有这步：`_on_add_files` 只自动加载**第一个**文件，
        其余文件只进列表等着被点。用户加 3 个文件后直接切 QC 叠图，
        此时 loaded 里只有 1 个，叠图就只有一条曲线 ——
        看起来像"点了没反应"。

        为什么要串行而不是并发：每个文件解析要占上百 MB 内存，
        3 个 200MB 的 mzXML 同时解析容易把内存打满；而且 LoadWorker
        是单个引用（self._loader），并发会互相覆盖。
        """
        todo = self._pending_loads()
        if not todo:
            return
        # 幂等：队列已在跑就直接返回。
        # 不加这句会出事：mode_viewer / mode_qc 两个 toggled 都连着
        # _on_mode_changed，一次切换会进来两次，于是起两个队列互相覆盖
        # self._loader，最后 worker 被 GC 掉、信号收不到，整个卡住。
        if getattr(self, "_qc_queue", None):
            return
        self._qc_queue = todo
        self.status.setText(
            f"QC 叠图：正在加载剩余 {len(todo)} 个文件…")
        self._load_next_in_queue()

    def _load_next_in_queue(self):
        """取队列里下一个文件开一个 LoadWorker（一次只跑一个）。"""
        q = getattr(self, "_qc_queue", None) or []
        # 跳过已加载/已失效的路径，避免对不存在的文件起线程
        while q and (q[0] in self.loaded or not os.path.exists(q[0])):
            q.pop(0)
        if not q:
            self._qc_queue = []
            self._pending_path = None
            return
        path = q.pop(0)
        self._qc_queue = q
        self._pending_path = path          # 让 _on_load_done 走"当前文件"分支
        self._loader = LoadWorker(path)
        self._loader.progress.connect(lambda s: self.status.setText(s))
        self._loader.finished_ok.connect(self._on_load_done)
        self._loader.failed.connect(self._on_load_failed)
        self._loader.start()

    def _reset_chrom_axes(self):
        """重画笔数变化时复用 Figure：不清干净会残留上一次的子图。"""
        self.fig_chrom.clear()

    # ------------------------------------------------------------- XIC 提取
    def _on_extract(self):
        if self.current is None:
            QMessageBox.information(self, "提示", "请先添加并选择一个文件")
            return
        txt = self.mz_input.text().strip()
        if not txt:
            QMessageBox.information(self, "提示", "请输入目标 m/z")
            return
        try:
            target = float(txt)
        except ValueError:
            QMessageBox.warning(self, "格式错误", f"无法解析 m/z：{txt}")
            return
        if target <= 0:
            QMessageBox.warning(self, "格式错误", "m/z 必须为正数")
            return

        unit = self.tol_unit.currentText()
        tol = self.tol_value.value()
        ppm = tol if unit == "ppm" else None
        mz_width = None if unit == "ppm" else tol

        rt, inten = extract_xic(
            self.current, target,
            ppm=ppm if ppm else 10.0,
            mz_width=mz_width,
        )
        self._xic_rt, self._xic_int = rt, inten
        self._peaks = find_peaks(rt, inten)
        self._xic_target_mz = target
        self._xic_tol_ppm = ppm or 10.0
        self._xic_tol_width = mz_width

        # 先刷新 MS2 列表（决定红线画在哪），再画 XIC
        self._refresh_ms2_list(target, rt_tolerance=None, target_rt=None)
        self._draw_xic(target, ppm or 10.0, mz_width, redraw_ms2=False)

    def _draw_xic(self, target, ppm, mz_width, redraw_ms2=False):
        rt, inten = self._xic_rt, self._xic_int
        if rt is None or inten is None:
            return
        self.fig_chrom.clear()
        ax = self.fig_chrom.add_subplot(111)
        ax.plot(rt, inten, color="#E91E63", linewidth=0.9)

        # 标注峰
        for p in self._peaks[:5]:
            ax.annotate(f"{p['rt']:.2f}", xy=(p["rt"], p["intensity"]),
                        xytext=(0, 6), textcoords="offset points",
                        fontsize=7, ha="center", color="#555")
            ax.axvspan(p["start"], p["end"], color="#E91E63", alpha=0.08)

        win = f"±{mz_width} Da" if mz_width else f"±{ppm} ppm"
        ax.set_title(f"XIC · m/z {target:.4f} ({win}) · {self.current.label}",
                     fontsize=10, loc="left")
        ax.set_xlabel("Retention Time (min)", fontsize=10)
        ax.set_ylabel("Intensity", fontsize=10)
        if len(rt):
            # 与 BPC 保持一致：从 0 起，右端到最后一个扫描点略留余量
            _apply_rt_axis(ax, float(rt.min()), float(rt.max()))
            ax.text(1.0, 1.015,
                    f"采集 {self.current.rt_min:.2f} – {self.current.rt_max:.2f} min",
                    transform=ax.transAxes, ha="right", va="bottom",
                    fontsize=8, color="#78909C")
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.yaxis.set_major_formatter(_si_formatter())
        ax.grid(axis="y", linestyle=":", alpha=0.4)

        ymax = float(inten.max()) if len(inten) and inten.max() > 0 else 1.0
        ax.set_ylim(0, ymax * 1.10)       # 顶部留白给红线标签和峰标注

        # MS2 覆盖条（底部窄带，不遮曲线）
        self._draw_ms2_band(ax, float(rt.min()), float(rt.max()))

        # 红色虚线：当前正在查看的这张 MS2 的 RT（醒目对应）
        if 0 <= self._ms2_idx < len(self._ms2_specs):
            spec = self._ms2_specs[self._ms2_idx]
            ax.axvline(spec.rt, color="#E53935", linewidth=2.0,
                       linestyle="--", alpha=0.95, zorder=5)
            # 标签位置自适应：靠左边界往右标，靠右边界往左标，避免标出画布
            x0, x1 = float(rt.min()), float(rt.max())
            span = max(x1 - x0, 1e-9)
            rel = (spec.rt - x0) / span
            axoff, ha = (6, "left") if rel <= 0.88 else (-6, "right")
            ax.annotate(
                f"scan {spec.scan_num}",
                xy=(spec.rt, ymax * 0.92),
                xytext=(axoff, 0), textcoords="offset points",
                fontsize=9, fontweight="bold", color="#E53935",
                ha=ha, va="center",
                bbox=dict(boxstyle="round,pad=0.25", facecolor="white",
                          edgecolor="#E53935", linewidth=1.0, alpha=0.95),
                zorder=7, annotation_clip=False,
            )

        self.fig_chrom.tight_layout()
        self.canvas_chrom.draw_idle()

        if redraw_ms2:
            return

        peaks_txt = f"找到 {len(self._peaks)} 个峰" if self._peaks else "未检测到明显峰"
        cov = "有" if has_ms2_coverage(self.current, target, ppm=MS2_MATCH_PPM) else "无"
        n_ms2 = len(self._ms2_specs)
        msg = f"XIC m/z {target:.4f} · {peaks_txt} · 该 m/z MS2 采集记录：{cov}"
        if n_ms2 > 1:
            msg += f"（共 {n_ms2} 张，可用 ◀▶ 或 Ctrl+←/→ 切换）"
        self.status.setText(msg)

    def _on_reset_bpc(self):
        if self.current is not None:
            self._ms2_specs = []
            self._ms2_idx = -1
            self._xic_target_mz = None
            self._draw_bpc()
            self.mz_input.clear()
            self.ms2_combo.clear()
            self._clear_ms2()
            self._update_ms2_nav()
            self.status.setText(f"{self.current.label} · BPC")

    # ---------------------------------------------------------------- MS2
    def _refresh_ms2_list(self, target_mz, rt_tolerance=None, target_rt=None,
                          auto_widen=True):
        """
        按 m/z 重新填充 MS2 列表并显示第一张。

        Args:
            auto_widen: 若按 RT 窗口过滤后为空，自动放宽到全 RT 范围并提示。
                        （用户点 XIC 图时，±0.2 min 内可能恰好没有 MS2，
                         硬性显示"无数据"会误导，所以默认自动放宽）
        """
        specs = []
        widened = False
        if self.current is not None:
            specs = match_ms2(self.current, target_mz, ppm=MS2_MATCH_PPM,
                              rt_tolerance=rt_tolerance, target_rt=target_rt)
            if not specs and auto_widen and target_rt is not None:
                specs = match_ms2(self.current, target_mz, ppm=MS2_MATCH_PPM)
                widened = bool(specs)

        self._ms2_specs = specs
        self._ms2_idx = -1

        self.ms2_combo.blockSignals(True)
        self.ms2_combo.clear()

        if not specs:
            self.ms2_combo.addItem("— 该 m/z 无 MS2 采集记录（DDA 未触发）—")
            self.ms2_combo.setEnabled(False)
            self.ms2_combo.blockSignals(False)
            self._update_ms2_nav()
            self._draw_no_ms2(target_mz)
            if target_rt is not None:
                self.status.setText(
                    f"RT {target_rt:.2f} min 附近无 m/z {target_mz:.4f} 的 MS2（已放宽到全部 RT 也无）")
            return

        self.ms2_combo.setEnabled(True)
        for s in specs:
            ce = f" · CE{s.collision_energy:g}" if s.collision_energy else ""
            self.ms2_combo.addItem(
                f"scan {s.scan_num} · RT {s.rt:6.3f} min · prec {s.precursor_mz:.4f}"
                f" · {len(s.mz)} 峰{ce}",
                s.scan_num,
            )
        self.ms2_combo.blockSignals(False)

        if widened:
            self.status.setText(
                f"RT {target_rt:.2f} min 附近无 MS2，已放宽到全部 RT（共 {len(specs)} 张）")

        # 选中第一张（或最靠近点击 RT 的一张）
        best = 0
        if target_rt is not None:
            best = int(np.argmin([abs(s.rt - target_rt) for s in specs]))
        self.ms2_combo.setCurrentIndex(best)
        self._show_ms2_at(best)

    def _update_ms2_nav(self):
        """刷新「第 n/N 张」标签与按钮可用状态"""
        n = len(self._ms2_specs)
        if n == 0:
            self.ms2_idx_label.setText("— / —")
            self.ms2_prev_btn.setEnabled(False)
            self.ms2_next_btn.setEnabled(False)
            return
        idx = self._ms2_idx
        self.ms2_idx_label.setText(f"{idx + 1} / {n}")
        self.ms2_prev_btn.setEnabled(idx > 0)
        self.ms2_next_btn.setEnabled(idx < n - 1)

    def _step_ms2(self, step: int):
        """上一张 / 下一张切换"""
        n = len(self._ms2_specs)
        if n == 0:
            return
        new_idx = self._ms2_idx + step
        if new_idx < 0 or new_idx >= n:
            return
        self._ms2_idx = new_idx
        # 让下拉框同步（会触发 _on_ms2_selected）
        if self.ms2_combo.currentIndex() != new_idx:
            self.ms2_combo.setCurrentIndex(new_idx)
        else:
            self._show_ms2_at(new_idx)

    def _on_ms2_selected(self, idx):
        if idx < 0 or self.current is None:
            return
        if idx >= len(self._ms2_specs):
            return
        self._show_ms2_at(idx)

    def _show_ms2_at(self, idx: int):
        """显示第 idx 张 MS2，并同步上图红线 + 导航状态"""
        if idx < 0 or idx >= len(self._ms2_specs):
            return
        self._ms2_idx = idx
        spec = self._ms2_specs[idx]
        self._draw_ms2(spec)
        self._redraw_current_chrom()      # 上图红线跟着走
        self._update_ms2_nav()

    def _redraw_current_chrom(self):
        """根据当前状态重绘上图（XIC 或 BPC），保证红线位置正确"""
        if self.current is None:
            return
        if self._xic_target_mz is None:
            self._draw_bpc()
        else:
            self._draw_xic(self._xic_target_mz, self._xic_tol_ppm,
                           self._xic_tol_width, redraw_ms2=False)

    def _draw_ms2(self, spec):
        self.fig_ms2.clear()
        ax = self.fig_ms2.add_subplot(111)

        if len(spec.mz) == 0:
            ax.text(0.5, 0.5, "该 MS2 谱无碎片峰", ha="center", va="center",
                    transform=ax.transAxes, color="#999")
        else:
            # 棒状图
            ax.vlines(spec.mz, 0, spec.intensity, color="#3F51B5", linewidth=0.8)

            # 标注显著碎片峰：只标强度 > 基峰 2% 的，且相邻 m/z 太近的合并
            # （质谱峰常有同一离子的同位素/噪声簇，全标会堆成一坨）
            imax = float(spec.intensity.max()) if spec.intensity.max() > 0 else 1.0
            cand = np.where(spec.intensity >= imax * 0.02)[0]
            cand = cand[np.argsort(spec.intensity[cand])][::-1]   # 强度降序

            mz_span = float(spec.mz.max() - spec.mz.min()) or 1.0
            min_gap = mz_span * 0.025        # 相邻标注最小间距（画布宽度的 2.5%）
            picked = []
            for i in cand:
                if len(picked) >= 8:
                    break
                if any(abs(spec.mz[i] - spec.mz[j]) < min_gap for j in picked):
                    continue
                picked.append(i)

            # 先把坐标范围定下来
            x_lo = spec.mz.min() * 0.95
            x_hi = spec.mz.max() * 1.02
            ax.set_xlim(x_lo, x_hi)
            ymax = imax * 1.14        # 顶部留白给峰标注
            ax.set_ylim(0, ymax)
            self._ms2_ymax = ymax

            for i in picked:
                # 4 位小数：质谱碎片 m/z 的通行精度，3 位会让人误以为是低分辨数据
                ax.annotate(
                    f"{spec.mz[i]:.4f}",
                    xy=(spec.mz[i], spec.intensity[i]),
                    xytext=(0, 4), textcoords="offset points",
                    fontsize=7, ha="center", color="#333", rotation=0)

        ce = f" · CE {spec.collision_energy:g}" if spec.collision_energy else ""
        n_total = len(self._ms2_specs)
        pos = f" · 第 {self._ms2_idx + 1}/{n_total} 张" if n_total > 1 else ""
        ax.set_title(
            f"MS2 · scan {spec.scan_num} · precursor {spec.precursor_mz:.4f} "
            f"· RT {spec.rt:.3f} min{ce}{pos}",
            fontsize=10, loc="left")

        # 右上角角标：scan 号（回查原始数据的凭据）。
        # 放在**坐标区上方**（与左对齐的标题同一行、一左一右），
        # 不放坐标区内部 —— 高频基峰正好落在那儿，放里面必然压住 m/z 标注。
        ax.text(1.0, 1.02, f"scan {spec.scan_num}",
                transform=ax.transAxes, clip_on=False,
                fontsize=9, fontweight="bold", color="#E53935",
                ha="right", va="bottom",
                bbox=dict(boxstyle="round,pad=0.25", facecolor="#FFF3F3",
                          edgecolor="#E53935", linewidth=0.8))

        ax.set_xlabel("m/z", fontsize=9)
        ax.set_ylabel("Intensity", fontsize=9)
        ax.yaxis.set_major_formatter(_si_formatter())
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        # 网格画在数据下面，否则虚线会盖在谱棒根部，视觉上像"柱子没落到轴上"
        ax.set_axisbelow(True)
        ax.grid(axis="y", linestyle=":", alpha=0.35)
        self.fig_ms2.tight_layout()
        self.canvas_ms2.draw_idle()
        self.ms2_title.setText(
            f"MS2 谱 · scan {spec.scan_num} · {len(spec.mz)} 个碎片峰 "
            f"· 基峰 m/z {spec.base_peak_mz:.4f}")

    def _draw_no_ms2(self, target_mz):
        self.fig_ms2.clear()
        ax = self.fig_ms2.add_subplot(111)
        ax.text(0.5, 0.6,
                f"m/z {target_mz:.4f} 无 MS2 采集记录",
                ha="center", va="center", fontsize=12, color="#E53935",
                transform=ax.transAxes, fontweight="bold")
        ax.text(0.5, 0.38,
                "这是 DDA（数据依赖采集）数据的正常现象：\n"
                "只有 MS1 中强度足够高的离子才会触发 MS2 采集。\n"
                "该 m/z 有 XIC 信号但未被触发二级，属正常情况。",
                ha="center", va="center", fontsize=9, color="#777",
                transform=ax.transAxes, linespacing=1.6)
        ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        self.canvas_ms2.draw_idle()
        self.ms2_title.setText("MS2 谱 · 无数据")

    def _clear_ms2(self):
        self.fig_ms2.clear()
        ax = self.fig_ms2.add_subplot(111)
        ax.text(0.5, 0.5, "MS2 谱图区", ha="center", va="center",
                fontsize=12, color="#bbb", transform=ax.transAxes)
        ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        self.canvas_ms2.draw_idle()
        self.ms2_title.setText("MS2 谱")

    def _on_chrom_click(self, event):
        """在色谱图上点击 -> 找该 RT 附近的 MS2"""
        if event.inaxes is None or self.current is None:
            return
        if self._xic_rt is None or len(self._xic_rt) == 0:
            return
        # 只有 XIC 状态才响应点击（BPC 状态点击无意义）
        if self._xic_target_mz is None:
            return

        click_rt = event.xdata
        if click_rt is None:
            return

        target = self._xic_target_mz
        self._refresh_ms2_list(target, rt_tolerance=0.2, target_rt=click_rt,
                               auto_widen=True)
        if self.status.text().find("已放宽") < 0:
            self.status.setText(
                f"点击 RT {click_rt:.2f} min · m/z {target:.4f} 附近 MS2 "
                f"{len(self._ms2_specs)} 张")

    # --------------------------------------------------------------- 导出
    def _on_ms2_context_menu(self, pos):
        """MS2 图区右键菜单：存谱图 / 存 peak list"""
        from PySide6.QtWidgets import QMenu
        if self._cur_ms2() is None:
            return
        m = QMenu(self)
        m.addAction("保存这张 MS2 谱图...", self._save_ms2_figure)
        m.addAction("保存 peak list（这张谱）...",
                    self._on_export_peaklist_current)
        m.addSeparator()
        m.addAction(f"保存 peak list（全部 {len(self._ms2_specs)} 张）...",
                    self._on_export_peaklist_all)
        m.exec(self.canvas_ms2.mapToGlobal(pos))

    def _save_ms2_figure(self):
        """图区右键 / 菜单都能调：直接存下图（不弹上/下图选择）"""
        stem = self.current.label if self.current else "MSViewer"
        spec = self._cur_ms2()
        if spec is not None:
            stem += f"_scan{spec.scan_num}"
        default_dir = os.path.dirname(self.current.path) if self.current else ""
        default = (os.path.join(default_dir, stem + "_MS2.png")
                   if default_dir else stem + "_MS2.png")
        p, _ = QFileDialog.getSaveFileName(
            self, "保存 MS2 谱图", default,
            "PNG (*.png);;PDF (*.pdf);;SVG (*.svg)")
        if not p:
            return
        try:
            self.fig_ms2.savefig(p, dpi=300, bbox_inches="tight")
            self.status.setText(f"已导出 MS2 谱图：{p}")
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))

    def _on_export_png(self):
        """导出图片。用户要存的常常是二级谱图，所以先问存哪张。"""
        has_ms2 = self._cur_ms2() is not None

        if has_ms2:
            box = QMessageBox(self)
            box.setWindowTitle("导出图片")
            box.setText("要导出哪张图？")
            box.setInformativeText(
                "上图 = BPC / XIC 色谱\n下图 = MS2 二级谱")
            b_upper = box.addButton("上图", QMessageBox.AcceptRole)
            b_lower = box.addButton("下图（MS2 谱）", QMessageBox.AcceptRole)
            b_both = box.addButton("两张都导", QMessageBox.AcceptRole)
            box.addButton("取消", QMessageBox.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked is b_upper:
                which = "upper"
            elif clicked is b_lower:
                which = "lower"
            elif clicked is b_both:
                which = "both"
            else:
                return
        else:
            which = "upper"

        stem = self.current.label if self.current else "MSViewer"
        if self._cur_ms2() is not None:
            stem += f"_scan{self._cur_ms2().scan_num}"
        default_dir = os.path.dirname(self.current.path) if self.current else ""
        default = os.path.join(default_dir, stem + ".png") if default_dir else stem + ".png"

        p, _ = QFileDialog.getSaveFileName(
            self, "导出图片", default,
            "PNG (*.png);;PDF (*.pdf);;SVG (*.svg)")
        if not p:
            return

        try:
            if which == "both":
                root, ext = os.path.splitext(p)
                if not ext:
                    ext = ".png"
                a = root + "_upper" + ext
                b = root + "_lower" + ext
                self.fig_chrom.savefig(a, dpi=300, bbox_inches="tight")
                self.fig_ms2.savefig(b, dpi=300, bbox_inches="tight")
                self.status.setText(f"已导出两张图：{a}  |  {b}")
            elif which == "lower":
                self.fig_ms2.savefig(p, dpi=300, bbox_inches="tight")
                self.status.setText(f"已导出 MS2 谱图：{p}")
            else:
                self.fig_chrom.savefig(p, dpi=300, bbox_inches="tight")
                self.status.setText(f"已导出色谱图：{p}")
        except Exception as e:
            QMessageBox.critical(self, "导出失败", str(e))

    # ---- peak list 导出 ----

    def _cur_ms2(self):
        """当前正在看的那张 MS2（没有则 None）"""
        if 0 <= self._ms2_idx < len(self._ms2_specs):
            return self._ms2_specs[self._ms2_idx]
        return None

    def _ask_peaklist_path(self, default_stem: str) -> str:
        """保存对话框（带格式下拉）。用户没写扩展名时按所选过滤器补上。"""
        default_dir = os.path.dirname(self.current.path) if self.current else ""
        default = (os.path.join(default_dir, default_stem + ".txt")
                   if default_dir else default_stem + ".txt")

        filters = ["文本 peak list (*.txt)", "CSV (*.csv)",
                   "MGF 谱库格式 (*.mgf)", "MSP (NIST) (*.msp)"]
        p, sel = QFileDialog.getSaveFileName(
            self, "导出 peak list", default, ";;".join(filters))
        if not p:
            return ""

        ext_map = {filters[0]: ".txt", filters[1]: ".csv",
                   filters[2]: ".mgf", filters[3]: ".msp"}
        ext = ext_map.get(sel, ".txt")
        if not os.path.splitext(p)[1]:
            p += ext
        return p

    def _write_peaklist(self, path: str, specs, n_peaks: int):
        fmt = os.path.splitext(path)[1]
        src = self.current.path if self.current else ""
        try:
            save_peaklist(path, specs, fmt=fmt, source=src)
            self.status.setText(f"已导出 peak list（{n_peaks} 个峰）：{path}")
        except Exception as e:
            QMessageBox.critical(self, "导出 peak list 失败", str(e))

    def _on_export_peaklist_current(self):
        spec = self._cur_ms2()
        if spec is None:
            QMessageBox.information(
                self, "没有可导出的 MS2",
                "当前没有选中任何 MS2 谱。\n\n"
                "请先输入 m/z 提取 XIC，再点色谱峰或从 MS2 列表里选一张。")
            return
        stem = f"{self.current.label}_scan{spec.scan_num}" \
            if self.current else f"scan{spec.scan_num}"
        p = self._ask_peaklist_path(stem)
        if not p:
            return
        self._write_peaklist(p, spec, len(spec.mz))

    def _on_export_peaklist_all(self):
        if not self._ms2_specs:
            QMessageBox.information(
                self, "没有可导出的 MS2",
                "当前 m/z 没有匹配到任何 MS2 谱（DDA 未触发，属正常现象）。\n\n"
                "换个 m/z 或换张有二级的数据再试。")
            return
        n = len(self._ms2_specs)
        mz = self._ms2_specs[0].precursor_mz
        stem = (f"{self.current.label}_mz{mz:.4f}_{n}张MS2"
                if self.current else f"mz{mz:.4f}_{n}张MS2")
        p = self._ask_peaklist_path(stem)
        if not p:
            return
        total = sum(len(s.mz) for s in self._ms2_specs)
        self._write_peaklist(p, self._ms2_specs, total)

    def _on_about(self):
        QMessageBox.about(
            self, "关于 MS Viewer",
            "<b>MS Viewer</b><br><br>"
            "BPC / XIC / MS2 三合一质谱数据查看器<br><br>"
            "· 一次解析建索引，换 m/z 毫秒级响应<br>"
            "· 支持 mzXML / mzML，raw/wiff 自动转换<br>"
            "· DDA 数据 MS2 覆盖提示（不假装有数据）<br><br>"
            "MIT License · JDSLHK"
        )


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # 只清掉窗口几何记忆，**不要** clear()。
    # 双屏环境下上一次关窗停在副屏，Qt 会记住坐标，下次直接还原到副屏
    # ——用户看到的就是「双击没反应」。所以几何要清。
    # 但 QSettings.clear() 会把 msconvert 路径、转换选项一并清掉，
    # 导致用户每次重开都要重新指定 msconvert，这就本末倒置了。
    try:
        reset_geometry()
    except Exception:
        pass

    w = MSViewerWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
