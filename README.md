# MS Viewer

**BPC / XIC / MS2 三合一质谱数据查看器** —— 一次解析建索引，换 m/z 毫秒级响应。

> 面向 LC-MS 代谢组学/脂质组学/小分子定量的日常排障：看总离子流、提指定 m/z 的色谱、点峰看二级谱。

**[⬇ 下载 MSViewer.exe（v1.7，112 MB，免安装）](https://github.com/JDSLHK/ms-viewer/releases/latest)** · Windows 10 / 11 64-bit，双击即用，不需要装 Python

> 下载页只有一个 exe 和一个 `MD5.txt`。**打开 `.mzXML` / `.mzML` 就只需要这个 exe**；
> 要读 `.raw` / `.wiff` 才需要另装 ProteoWizard，见 [安装 msconvert](#安装-msconvert只有要读-raw--wiff-才需要)。

![界面截图](docs/screenshots/01_xic_ms2_scan122.png)

<sub>输入 m/z 89.0232 → 上图 XIC，红线标出当前 MS2 的 RT（scan 122）；下图对应二级谱，同一 m/z 共 15 张可切换。</sub>

---

## 为什么做这个

查一个化合物的提取离子流，常见做法是：

1. 打开 Xcalibur / PeakView / MS-DIAL —— 大、慢、要授权
2. 或者写脚本，每次调 pyteomics，等 20 秒解析

问题在于**同一个文件里想换几个 m/z 看，就得重复解析几次**。这个工具的做法是：

> 打开文件时解析一次，把所有 MS1 峰装进内存（百万级峰用 numpy 扁平数组），之后换 m/z 是**毫秒级**布尔筛选 + 分组取最大。

实测：200MB / 1190 万峰的 mzXML，解析 5 秒，之后每次提 XIC 约 **30 毫秒**。

---

## 功能

### 1. BPC（基峰色谱）
每个 MS1 扫描取最高峰强度，画出总览。图底部有一条**MS2 覆盖条**（浅灰窄带 + 细竖线），标出该文件所有 MS2 采集的 RT 位置，一眼看出二级覆盖密度，同时不遮挡上方的色谱曲线。

### 2. XIC / EIC（提取离子流）
输入目标 m/z（支持 4 位小数），按 **ppm** 或 **Da** 容差提取：

- 「目标 m/z」输入框，回车即提取
- 容差单位可切 ppm / Da
- 自动检测色谱峰，标注峰顶 RT
- 峰区间用浅色阴影标出

### 3. MS2 二级谱
- 自动按 precursor m/z 匹配（默认 **50 ppm**，见下方说明）
- 下拉框列出该 m/z 的**所有** MS2 扫描（不同 RT / 不同碰撞能量）
- **图内右上角红色角标 + 标题都标出 scan num**，可直接回查原始数据
- **同一 m/z 多张谱可切换**：`◀ 上一张 / 下一张 ▶` 按钮，或键盘 `Ctrl+←/→`、`↑/↓`
- 顶部显示 `第 n/N 张`，切到第一张/最后一张时按钮自动置灰
- 棒状图，只标注强度 >2% 基峰的显著碎片（相邻太近的自动合并，避免堆成一坨）
- **在 XIC 图上点击任意位置**，自动查找该 RT ±0.2 min 内的 MS2；若窗口内没有，自动放宽到全部 RT 并提示

#### MS2 列表怎么用

同一母离子在 DDA 采集中会被反复打碎很多次（不同 RT 各打一次、不同碰撞能量也各打一次），
所以输入一个 m/z 后往往匹配到十几张，不是一张。下拉框就是在这十几张之间翻的工具。

每行格式：

```
scan 4821 · RT 6.842 min · prec 328.2104 · 42 峰
```

| 字段 | 含义 |
|------|------|
| `scan 4821` | 原始文件里的扫描编号，回原厂软件核对用这个 |
| `RT 6.842 min` | 这张二级谱的采集时间 |
| `prec 328.2104` | msconvert 记录的母离子实测 m/z |
| `42 峰` | 碎片峰数量。只有三五个通常是噪声或空扫 |

> `prec` 和你在输入框里输的目标 m/z 可能差零点几，这是正常的。匹配用 **50 ppm** 独立容差
> （理由见下一节），不要求两者相同。

切换方式有三种，效果一样：下拉框点选 / `◀ 上一张`·`下一张 ▶` / `Ctrl+←→` 或 `↑↓`。
每次切换，**上图红色虚线跟着移到对应的 RT**，让你看清「这张谱采集在出峰过程的哪个位置」——
峰尖上打的谱质量最好，峰拖尾末端打的往往信号弱、碎片少。

三种常见情况：

- **列表空、显示「该 m/z 无 MS2 采集记录（DDA 未触发）」** —— 正常现象。信号不够高或
  被母离子排除窗口跳过就没采，软件层面无解，只能重采。
- **提示「RT x.xx min 附近无 MS2，已放宽到全部 RT（共 N 张）」** —— 你点的那一点恰好没打二级，
  但别处打过。自动放宽了搜索范围，注意这些谱的 RT 跟你点的峰不完全对应。
- **十几张谱碎片几乎一样** —— 正常，说明化合物稳定。若各张差异很大，要怀疑该 XIC 峰里
  混了共流出物。

实用场景：未知物定性时对比多张 MS2，可筛掉偶然噪声峰、确认稳定的特征碎片；
定量方法开发时，可评估哪个 RT 点的二级谱最适合做 MRM 定性离子。

#### 为什么 MS2 匹配用 50 ppm 而不是 10 ppm？

这是踩出来的坑。XIC 提取是从 MS1 原始谱里按精确质量找峰，10 ppm 足够且必须严格。但 MS2 匹配找的是「当初被挑去打二级的那个母离子」，而：

- DDA 母离子选择窗通常 **±0.5~1 Da**
- 用户往往只输 4 位小数：输入 `89.0200`，实际母离子是 `89.0232`，**差 36 ppm**

实测：`89.0200` 用 20 ppm 匹配得到 **0 张**（误判为"无 MS2"），用 50 ppm 得到 **15 张**。

所以两者容差分开设置，互不干扰。

#### 红线：上图 RT ↔ 下图 scan 的视觉对应
当前正在查看的那张 MS2，其 RT 会在 XIC 图上用**红色虚线**标出，旁边带 `scan xxx` 标签框；切换 MS2 时红线跟着移动。图底部另有覆盖条标出该文件所有 MS2 采集位置，作为背景参考。

标签位置会自适应：红线太靠右边界时，标签自动翻到左侧，不会标出画布。

#### 为什么 y 轴用 `5.0G` / `750k` 而不是 `1e9`
matplotlib 默认的科学计数会在 y 轴左上角写一个 `1e9` 偏移量，正好压在刻度标签和曲线上。本工具用 SI 前缀直接写进刻度本身（`T`/`G`/`M`/`k`），不需要偏移量。

#### 谱棒必须从横坐标轴长出来
MS2 图早期有这个毛病：棒子看着悬在半空，没落在横坐标轴上。

原因是 `_draw_ms2` 从来没调过 `set_ylim`，matplotlib 自动缩放默认留 **5% margin**，
y 轴下限被推到负数（比如 `-0.1M`），刻度从负值开始，视觉上谱棒就像浮在轴上。

修法很简单但必须记住：**画棒图一定显式 `set_ylim(0, ymax)`**。
对比 XIC 那一侧就一直是显式设的，所以没这个问题。

顺带修了两处相关视觉问题：
- `set_axisbelow(True)` —— 网格虚线原来画在数据上面，盖住谱棒根部，加重"没落到轴上"的错觉
- scan 角标从坐标区右上角**移到坐标区上方**（与左对齐标题同一行，一左一右）。
  原来放坐标区里面，高频区基峰正好在那儿，标注数字必被压住

#### m/z 标注用 4 位小数
碎片峰标注原先是 `.3f`，看着像低分辨数据。现在统一 `.4f`。
peak list 里给的是 `.6f`，不损失原始精度（`116.070648` 在图上显示为 `116.0706`）。

### 4. QC 叠图模式（保留原 QCBPCPlot 功能）

多文件 BPC 对比，用于 QC 稳定性检查。切到「模式 → QC 叠图」后左侧所有文件自动参与。

**两种画法**：

| 画法 | 样子 | 用来判断 |
|------|------|----------|
| **Stack 堆叠** | 每个样本一条独立子图，上下排列，各自归一化到 0–100%，右侧标 NL（base peak 强度）和样本名 | 批间峰形、峰位是否一致（出报告最常用） |
| **Overlay 重叠** | 所有样本画在同一根坐标轴上，色标 + 线型区分，带图例 | RT 漂移、峰宽变化 |

**归一化开关**（默认勾选）：

- 勾选 → 各曲线缩放到基峰 = 100%，比峰形和 RT 对齐
- 取消 → 按绝对强度画，用来看样品间信号量差异（QC 响应是否衰减、进样量是否一致）

> **关于配色**：3 个文件给的是蓝 / 橙 / 绿（tab10 前 3 色），
> 不是 `linspace` 采样出来的蓝 / 棕 / 青 —— 后者的蓝和青在图上几乎分不清。
> 超过 10 个文件时颜色循环复用，靠线型（实线/虚线/点划/点线）再拉开一层。

> **曲线完全重合怎么办**：叠图时多条曲线在峰顶必然重合。本工具用
> `alpha=0.7` 让叠层处颜色加深，并在检测到相邻曲线逐点差异 < 0.5% 时，
> 在图下方加一行橙字提示「其中 N 条曲线与相邻曲线几乎完全重合」，
> 避免误以为只画了一条。

**不用手动点文件**：批量添加多个文件后直接切 QC，剩余文件会自动依次补加载
（串行，一次只解析一个，避免内存打满），曲线逐条出现。

### 4b. 横坐标：严格按实际采集时间

**所有的时间轴都从数据里读，没有任何写死的 12 / 20 min。** 规则统一为：

- 左端固定 **0**（进样后从 0 开始采集，不从 0 起会显得截断）
- 右端 = 该文件**实测最大 RT** + 2~5% 余量

所以 5 min 的小分子方法和 60 min 的蛋白组方法，横轴比例是各自真实的，
不会被统一拉成同一条轴。BPC 与 XIC 图右上角会标出实测范围便于核对：

> 采集 0.00 – 11.99 min · 150 个 MS1 扫描

> **如果看到"所有文件都停在 12 min"**：先确认这些文件是不是本来就是
> 同一个 12 min 梯度的方法。时间来自 mzXML 里每个扫描的
> `retentionTime`（如 `PT0.1196S`，ISO 8601 秒），pyteomics 转成分钟，
> 不是软件设的默认值。真遇到 60 min 的文件，横轴会自动到 60 附近。

### 5. 导出：谱图 + peak list

#### 导出图片
`文件 → 导出图片...`，有 MS2 谱时会先问存哪张：

- **上图**（BPC / XIC 色谱）
- **下图（MS2 谱）**
- **两张都导**（自动加 `_upper` / `_lower` 后缀）

MS2 图区**右键**也有「保存这张 MS2 谱图...」，跳过选择直接存下图。

#### 导出 peak list
两个入口，都支持 **txt / csv / mgf / msp** 四种格式：

| 格式 | 用途 |
|------|------|
| `.txt` | 带注释头的人读格式，m/z 6 位小数 + 绝对强度 + 相对强度 |
| `.csv` | 进 Excel / pandas 批量处理，单张或多张一个文件 |
| `.mgf` | **Mascot Generic Format**，可直接导入 GNPS / MS-DIAL / Sirius / NIST |
| `.msp` | NIST MS Search 通用格式 |

- `文件 → 导出 peak list（当前 MS2 谱）...` —— 只导正在看的那一张
- `文件 → 导出 peak list（该 m/z 全部 MS2）...` —— 把这个 m/z 匹配到的几十张一次导出，靠 `scan_num` 列区分
- MS2 图区右键 —— 两个都在菜单里

CSV 列：`scan_num, precursor_mz, rt_min, collision_energy, mz, intensity, relative_pct`

> **相对强度**是占该谱基峰的百分比（基峰 = 100）。MGF 和 MSP 标准都用相对强度，所以这两个格式直接按相对强度输出；TXT/CSV 两列都给，方便核对原始信号量。
>
> 已验证：导出的 MGF 能被标准 `pyteomics.mgf.read()` 直接解析，32 张谱一次读完。

---

## 更多截图

**切到第 2 张 MS2** —— 红线跟着移到 3.76 min，标签变 `scan 198`，分页 `2 / 15`：

![切到第2张](docs/screenshots/02_ms2_scan198.png)

**该 m/z 无 MS2 时** —— 明确说明这是 DDA 采集策略，不是软件故障：

![无MS2](docs/screenshots/04_no_ms2_dda.png)

**v1.4 完整界面** —— 按钮文案为「查看 BPC 图」，
MS2 列表格式 `scan 6 · RT 0.014 min · prec 100.0759 · 263 峰`，导航 `1 / 82`
（注：图中 msconvert 状态仍在状态栏右下角，v1.6 已移到顶栏徽章，见下文）：

![v1.4 界面](docs/screenshots/05_v14_xic_ms2.png)

**MS2 谱细节（v1.5）** —— 谱棒从横坐标轴长出来、m/z 标注 4 位小数、
scan 角标移到坐标区上方不再遮挡基峰标注、y 轴 `0 / 1.0M / 2.0M` 无科学计数偏移：

![MS2 谱细节](docs/screenshots/07_ms2_axis_fixed.png)

**msconvert 状态（v1.6）** —— 已加载时顶栏绿色徽章：

![msconvert 已加载](docs/screenshots/08_msconvert_loaded.png)

未加载时：顶栏红色徽章 + 全宽黄色提示条，一眼看出要不要去设路径
（但打开 mzXML/mzML 不受影响，这点也写在提示里）：

![msconvert 未加载](docs/screenshots/09_msconvert_missing.png)

**QC 叠图 · Stack（v1.7）** —— 3 个样本各自归一化到 100%，上下排列，
右侧标 NL 与样本名，横轴按真实采集时间（0–12 min）：

![QC Stack](docs/screenshots/14_qc_stack_3files_real.png)

**QC 叠图 · Overlay（v1.7）** —— 同一根轴上叠多条，色标 + 图例区分。
图中 3 份数据完全相同所以看起来重叠成一条，下方橙字会明确说明：

![QC Overlay](docs/screenshots/15_qc_overlay_3files_real.png)

**Overlay · 绝对强度** —— 取消「归一化」后按绝对强度画，样品间信号量差异一目了然：

![QC Overlay 绝对强度](docs/screenshots/13_qc_overlay_absolute.png)

---

## 一个必须说清楚的事实：DDA 的 MS2 不是全采的

这是 **DDA（Data-Dependent Acquisition，数据依赖采集）** 数据。仪器在 MS1 里挑强度最高的若干离子去打 MS2，**没被挑中的离子就没有二级谱**。

所以你会遇到：某个 m/z 有清晰的 XIC 峰，但 MS2 列表是空的。

**这不是软件的 bug，是采集策略决定的。** 本工具的做法是明确提示：

> m/z 500.1234 无 MS2 采集记录
> 这是 DDA 数据的正常现象：只有 MS1 中强度足够高的离子才会触发 MS2 采集。

而不是假装有数据、或者画一个空图让人误解。

如果需要目标物的 MS2，正确做法是用该化合物的 m/z 建 **PRM / MRM 包含列表**重新采集。

---

## 使用

### 方式一：直接跑源码

```bash
pip install PySide6 matplotlib numpy scipy pyteomics
python msviewer_app.py
```

### 方式二：exe（见 Releases）

Windows 免安装，双击即用。下载 `MSViewer.exe` 直接运行，不需要装 Python。

> **只下这一个文件就够**。本仓库**不打包 ProteoWizard / msconvert**（原因见下方
> 「关于 msconvert：为什么不自带」）。打开 `.mzXML` / `.mzML` **不需要**它；
> 只有在要直接读 `.raw` / `.wiff` 时才需要自己装一次，装完软件会自动找到。

### 基本流程

```
① 添加文件 → 自动加载第一个并直接显示 BPC，无需再手动点选
   （mzXML / mzML 直接读；raw / wiff 会弹转换窗口，转完自动加载）
② 输入目标 m/z → 点「提取 XIC」
③ 上图看色谱峰，点任意位置 → 下图出对应 RT 的 MS2
④ 有多张 MS2 时，用 ◀▶ 或 Ctrl+←/→ 切换，上图红线同步移动
```

---

## 安装 msconvert（只有要读 .raw / .wiff 才需要）

### 先判断：你需要装吗？

| 你手上的文件 | 需要 msconvert 吗 |
|---|---|
| `.mzXML` / `.mzML`（已经是开放格式） | ❌ **不需要**，直接打开 |
| `.raw`（Thermo） | ✅ 需要 |
| `.wiff`（SCIEX） | ✅ 需要 |

如果你拿到的已经是 mzXML / mzML，**可以直接跳过整节**，软件所有功能都能用。
不确定的话：直接把文件拖进软件，如果它能出图，就说明不需要。

### 第一步：下载 ProteoWizard

官方下载页：**<https://www.proteowizard.org/download.html>**

页面上的文件列表里，选 **Windows 64-bit 的最新版安装包**，文件名形如：

```
ProteoWizard_3.0.xxxxx-x64.msi
```

> ⚠️ 不要下载 `pwiz-src` 开头的源码包，也不要用 Linux / macOS 版本 —— 本工具在
> Windows 上调的是 `msconvert.exe`，必须是 Windows 版本。
>
> 版本不必纠结。本工具只用 `msconvert --mzXML/--mzML --filter` 这几个最基础、
> 十几年没变过的参数，3.0 之后任何版本都可以。（开发时验证过 3.0.2）

### 第二步：安装

双击 `.msi` 一路下一步即可。默认装到：

```
C:\Program Files\ProteoWizard\ProteoWizard 3.0.xxxxx\
```

**如果你没有管理员权限**、装不到 `C:\Program Files`，可以装到任意目录，
比如 `D:\tools\ProteoWizard\`。本工具支持手动指定路径，装在哪儿都行。

### 第三步：让本工具找到它

装完打开 MS Viewer，看左上角「文件」区域下方的徽章：

**情况 A — 绿色徽章，已经好了**

```
✓ msconvert 已加载　msconvert.exe
```

软件启动时会自动探测 8 个常见安装位置，多数情况下装完再打开就是绿的，不用做任何事。

**情况 B — 红色徽章，需要手动指一下**

```
✗ 未加载 msconvert　点此设置
```

此时窗口上方还会有一条**黄色横幅**。随便走下面任一条路：

1. 点**红色徽章** → 直接弹出文件选择框
2. 点黄色横幅里的**「点此选择 msconvert.exe」**链接
3. 菜单 **文件 → 设置 msconvert 路径**

然后在文件选择框里定位到安装目录，选中 **`msconvert.exe`**：

```
C:\Program Files\ProteoWizard\ProteoWizard 3.0.xxxxx\msconvert.exe
                                                     ^^^^^^^^^^^^^^
                                                     选这个文件，不是文件夹
```

选好后徽章立刻变绿，路径记进注册表（QSettings），**下次打开不用再设**。

### 第四步：验证能用

最省事的验证方式——直接把一个 `.raw` 文件拖进窗口：

- 弹出「选择输出目录」→ 说明 msconvert 已被正确调用
- 转换窗口里滚动显示 msconvert 的原始输出 → 说明它真的在跑
- 转完自动加载并画出 BPC → 成了

> 转换输出目录建议**别选原始数据所在的网络盘**。msconvert 写大文件到 SMB 盘
> 会明显变慢，本地 SSD 上一个 500MB 的 raw 通常 1~3 分钟。

### 常见问题

**Q：装完了还是红色徽章？**
先确认你选的是 `msconvert.exe` 而不是安装文件夹。还不行就检查是不是装到了
需要管理员权限才能访问的目录（换用户装、或用便携版解压到 `D:\tools\`）。

**Q：能只装个绿色版把 msconvert.exe 单独拷出来吗？**
不行。`msconvert.exe` 依赖同目录上百个 DLL（含 Thermo / SCIEX / Bruker 的
厂商 SDK），单独拷那个 exe 跑不起来。必须整个安装目录在一起。

**Q：为什么这个软件不直接带 msconvert？**
见下面「关于 msconvert：为什么不自带」。

**Q：转换报 `Extra content at the end of the document`？**
说明上次转换被中断留下了半截文件。用「转换 raw...」重转一次即可，
本版会自动识别并清掉坏文件。详见下方排查章节。

---

### 关于 msconvert：为什么不自带

一句话：**ProteoWizard 的许可证不允许我们打包分发它。**

ProteoWizard 核心代码是 Apache 2.0，看起来可以随便带。但它读厂商私有格式要靠
一组**厂商专有 SDK**，官方许可页明确列出：

> This software does, however, depend on other software libraries which place
> further restrictions on its use and redistribution... AB Sciex WiffReader and
> Data API Libraries, Agilent MHDAC and MIDAC Libraries, Bruker CXT...
> Thermo Scientific RawFileReader Library, Waters MassLynxRaw Library.
> **NOTE: If you do not plan to redistribute this software yourself, then you
> are the "end-user" in the above agreements.**
>
> —— <https://proteowizard.sourceforge.io/core_license.html>

这些厂商 SDK 的条款比 Apache 2.0 **严格得多**（ProteoWizard 开发者邮件列表原话：
"much stricter non-commercial licensing"）。一份完整安装里 148 个 DLL 有 38 个是
厂商 SDK（`BDal.*` 布鲁克、`Sciex.Clearcore*`、`ThermoFisher.CommonCore.RawFileReader` …）。

**能剥掉它们只带核心吗？不能。** `msconvert` 读 `.raw` 靠的就是 Thermo 那个 DLL，
读 `.wiff` 靠 SCIEX Clearcore。剥掉之后它就读不了 raw —— 那这个功能等于没有。

所以选择是：**要么完整带（承担 6 家厂商的分发条款），要么不带**。本仓库选择不带。
这也是行业惯例：[Skyline](https://skyline.ms)、[MS-DIAL](http://prime.psc.riken.jp/compms/msdial/main.html)、
[OpenMS](https://www.openms.de/) 全都让用户自己装 ProteoWizard，原因完全相同。

你自己下载安装，你就是上述条款里的 "end-user"，只需同意厂商条款，不涉及再分发。
程序体积也小得多（118 MB vs 330+ MB）。

---

### raw / wiff 转换流程

两个入口：

- **「添加文件...」**：选了 .raw/.wiff 会提示选输出目录，然后弹转换进度窗口
- **「转换 raw...」**：只转换不打开，适合批量预处理

**没装 msconvert 时会先拦截**：选完 `.raw`、还没选输出目录时就检查，
缺失则直接问「现在去指定位置吗」，不会等你选完输出目录、转换窗口弹出来才报错。

转换窗口里有进度条和 **msconvert 实时输出**（以前是静默跑，用户以为卡死）。
可以点「在后台继续」把它藏起来，转换完仍会自动加载。转换完成后会自动选中新文件并画出 BPC。

**转换完整性校验**：msconvert 被中断（关软件、断电、取消）会留下一个**截断的** mzXML。
旧版只判断「文件存在」就复用，于是这个半截文件永久可用，之后每次打开都报
`Extra content at the end of the document`。现在会检查文件尾部有没有 `</mzXML>`，
不完整就自动删掉重转。

#### 转换参数：为什么要质心化 + 压缩

默认生成的命令是：

```
msconvert sample.raw -o <输出目录> --mzXML --mz64 --inten64
          --filter "peakPicking vendor" -z
```

两个参数各管一半体积：

| 参数 | 作用 | 体积影响 |
|------|------|----------|
| `--filter "peakPicking vendor"` | 质心化。原始 profile 谱每个峰是一条十几个采样点的曲线，压成一个点 | **主要因素**，不做的话文件大 5~10 倍 |
| `-z` | zlib 压缩 m/z 与强度数组 | 在质心化基础上再省 30~40% |

只看 `-z` 不做质心化，收益很小 —— 因为 profile 谱的数据点数本来就多，压缩率再高也抵不过点多。

> 注意 `peakPicking vendor` 必须作为**一个参数值**传，不能被拆成两个 token，
> 代码里是 `cmd += ["--filter", "peakPicking vendor"]`。

如果你要做**同位素精细结构 / 高分辨峰形**分析，质心化会丢掉峰形信息，需要在
`工具 → 转换选项` 里关掉它（得到的文件会大很多）。

#### msconvert 路径记忆与状态显示

首次使用需要指定 `msconvert.exe`。之后路径记在 QSettings 里，下次打开直接可用。
启动时会自动探测 8 个常见安装位置（ProteoWizard 默认目录、`E:\programs\ProteoWizard` 等），
探到就自动填上，不用手选。

**状态在主界面上一眼可见**，共三层提示：

| 位置 | 样子 | 行为 |
|------|------|------|
| **顶栏徽章**（主） | 绿 `msconvert 已加载　msconvert.exe`<br>红 `未加载 msconvert　点此设置` | 就在「转换 raw...」按钮下方。绿色左侧带深绿色条，红色带深红色条。点击可换路径 / 看完整路径 |
| **全宽提示条** | 黄色横幅，横贯整个窗口 | **仅未加载时出现**，紧贴顶栏下方。加载成功后自动收起，不占地方 |
| **状态栏标签**（辅） | 右下角 8pt 彩色小药丸 `● msconvert 已加载` / `● 未找到 msconvert` | 看明细用，悬停可看完整路径和来源（已记住 / 自动找到 / 刚指定） |

加载成功后，状态栏的就绪提示会直接写明能做什么：

> 就绪 · msconvert 已加载（msconvert.exe），可直接打开 mzXML / mzML，或拖入 raw / wiff 转换

未加载时则是：

> 就绪 · 未加载 msconvert：打开 mzXML / mzML 不受影响，转 raw / wiff 请点上方黄色提示条设置路径

> **为什么要摆三层**：最初只有状态栏右下角一行 9pt 小字，实测用户根本注意不到，
> 每次打开都得去菜单里翻一遍才知道要不要设路径。主提示改成顶栏按钮后，
> 看到「转换 raw...」就一定看到状态；再加上缺失时的全宽黄条，不可能漏看。

**转换前会先拦截**：选完 `.raw`、还没选输出目录时就检查 msconvert，
缺失则直接询问「现在去指定位置吗」，不会等你选完输出目录、转换窗口弹出来才报错。

> **踩过的坑**：v1.2 为了修「窗口跑到副屏」在 `main()` 里调了 `QSettings(...).clear()`，
> 这会把 msconvert 路径、转换选项跟窗口几何一起清掉。现在改成只 `remove` 几何相关的键。

#### 排查：`Extra content at the end of the document`

这是 mzXML **没写完**的典型报错，不是软件 bug。两种处理：

1. 用「转换 raw...」重新转一次（本版会自动识别并删除坏文件）
2. 如果原文件是别人给的，让提供方重新导出

如果错误里出现的是 `XMLSyntaxError` 而不是 `Extra content`，才需要怀疑文件真的损坏。

### 键盘快捷键

| 快捷键 | 功能 |
|--------|------|
| `Enter`（在 m/z 输入框） | 提取 XIC |
| `Ctrl+←` / `↑` | 上一张 MS2 谱 |
| `Ctrl+→` / `↓` | 下一张 MS2 谱 |

---

## 支持的格式

| 格式 | 说明 | 是否需 msconvert |
|------|------|------|
| `.mzXML` | 直接读取（Thermo 数据常用） | ❌ |
| `.mzML` | 直接读取（SCIEX 数据常用） | ❌ |
| `.raw` | 调 [msconvert](https://www.proteowizard.org/download.html) 转 mzXML | ✅ |
| `.wiff` | 同上，转 mzML（自动加 `--ignoreUnknownInstrumentError`） | ✅ |

msconvert 安装与设置见上文 **「安装 msconvert」** 一节。
路径也可在「文件 → 设置 msconvert 路径」中手动指定；启动时会自动探测 8 个常见安装位置。

---

## 演示数据

`examples/demo_QC_subset.mzXML`（22.7 MB）

- 从一个真实 QC 样本中**跨整个 RT 范围均匀抽样**：150 个 MS1 + 450 个 MS2
- 保留原始 m/z 精度（4 位小数）
- **已匿名化**：无原始样品名、无项目编号、无客户信息
- 试玩：输入 `146.9651`，容差 10 ppm → 能看到 11 个色谱峰、2 个 MS2 谱

---

## 技术实现要点

### 内存布局：扁平数组 + 偏移索引

```python
ms1_mz     # float32, 所有 MS1 峰首尾相接 (1190 万)
ms1_int    # float32, 对应强度
scan_offset  # int64, 每个扫描在扁平数组里的起始下标
scan_rt      # float64, 每个扫描的 RT
```

XIC 提取时：

```python
hit = (ms1_mz >= lo) & (ms1_mz <= hi)              # 向量化布尔筛选
scan_of_peak = np.searchsorted(scan_offset, hit_idx, side="right") - 1
np.maximum.at(out_int, scan_of_peak, ms1_int[hit_idx])   # 按扫描取最大
```

全程无 Python 循环，所以百万级峰也是毫秒级。

### Qt 绑定锁定

本机可能同时装了 PyQt5 / PyQt6 / PySide6，matplotlib 会自动挑一个，容易和 PySide6 控件混用报错。代码在 import matplotlib **之前**强制：

```python
os.environ.setdefault("QT_API", "pyside6")
```

### 中文字体

```python
matplotlib.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DengXian", ...]
matplotlib.rcParams["axes.unicode_minus"] = False
```

注意：`QT_QPA_PLATFORM=offscreen` 无头渲染时，即使配了字体仍会显示方块。验证中文必须用真实窗口截图。

---

## 打包 exe 的三个坑

如果你要自己打包，这三条能省你半天：

```bash
pyinstaller --onefile --windowed --name MSViewer \
    --exclude-module PyQt5 --exclude-module PyQt6 \
    msviewer_app.py
```

1. **不要 `--exclude-module PIL`**
   matplotlib 的 `colors` 模块强依赖 PIL，排除后启动即 `ModuleNotFoundError: No module named 'PIL'`。

2. **关掉 UPX**
   `upx=True` 会压坏 Qt 的 DLL，现象是进程能起来、内存也占了几百 MB，但窗口就是不出现。在 spec 里设 `upx=False`。

3. **onefile 模式有两个同名进程**
   父进程只是 bootloader，`MainWindowHandle` 永远是 `0`，真正的窗口在子进程里。
   诊断时不要只看父进程——遍历所有同名 PID，或直接枚举窗口标题：

   ```python
   # 枚举所有顶层窗口，按标题找
   user32.EnumWindows(...)
   ```

## 窗口跑到副屏的诊断

双显示器环境下，如果双击后"没反应"，先确认窗口是不是开在了另一块屏上：

- 本工具在 `_center_on_screen()` 里**始终用 `primaryScreen()` + 硬 clamp**，
  不用 `screenAt(QCursor.pos())`（打包后启动瞬间鼠标位置不可靠，
  实测会把窗口丢到副屏 x=2172）
- 并在 `showEvent()` 里再校正一次：`__init__` 时布局还没展开，
  窗口管理器随后会覆盖 `move()` 的结果
- 启动时 `QSettings.clear()` 清掉残留的位置记忆

排查命令（Python，无需第三方库）：

```python
import ctypes, ctypes.wintypes as wt
user32 = ctypes.WinDLL("user32")
# 见 _diag_window.py：枚举所有顶层窗口的标题、尺寸、坐标、可见性
```

---

## 已知限制

1. **大文件首次加载慢**：200MB 文件约 5 秒，1GB 级会更久。做了内存缓存，同文件再切回是瞬时的，但**没做磁盘缓存**（重启软件要重新解析）。
2. **只读 MS1/MS2**：不解析 MS3 及以上。
3. **DDA 数据才有 MS2**：MRM/PRM 数据的 mzML 是 chromatogram 而非 spectrum，本工具主要面向 DDA 高分辨数据。
4. **碰撞能量字段可能为空**：取决于 msconvert 转换时的参数和仪器是否写入该字段。

---

## 开源协议

本程序：**MIT License** —— 随便用、改、商用，保留版权声明即可。

### 第三方组件

| 组件 | 用途 | 协议 | 是否随本仓库分发 |
|------|------|------|------------------|
| PySide6 / Qt | GUI | LGPL v3 | 打包进 exe（动态链接，符合 LGPL） |
| matplotlib / numpy / scipy | 绘图与数值 | BSD 系 | 打包进 exe |
| pyteomics | mzXML / mzML 解析 | Apache 2.0 | 打包进 exe |
| **ProteoWizard / msconvert** | **可选**：raw / wiff 转 mzXML | Apache 2.0 核心 + **厂商 SDK 另有更严条款** | ❌ **不分发**，需用户自行下载 |

**关于最后一行**（重要）：本仓库**不包含** ProteoWizard。它读 `.raw` / `.wiff` 依赖
Thermo `RawFileReader`、SCIEX `Clearcore`、Bruker `CXT` 等厂商专有 SDK，
这些库的条款比 Apache 2.0 严格得多，不允许我们二次分发。详见
[「关于 msconvert：为什么不自带」](#关于-msconvert为什么不自带)。

用户自行从 [官方页面](https://www.proteowizard.org/download.html) 下载安装，
即为条款中的 "end-user"，只需同意厂商条款，不涉及再分发。

---

## 相关工具

同一作者的其他质谱工具：

- [mw-calculator](https://github.com/JDSLHK/mw-calculator) —— 精确分子量 + 加合离子批量计算
- [sciex-data-process](https://github.com/JDSLHK/sciex-data-process) —— SCIEX Mulquant 数据整理 + 加权最小二乘标曲拟合 + %RE 回算
