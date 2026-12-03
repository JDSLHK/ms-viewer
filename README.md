# MS Viewer

**在 Windows 上双击就能看 LC-MS 数据的免费小工具。**

不用装 Xcalibur，不用买授权，不用学工作站。拖一个文件进去，输个 m/z，出峰、出二级谱。

[**⬇ 下载（Windows，免费）**](https://github.com/JDSLHK/ms-viewer/releases/latest) — 一个 exe，双击就用，不用装 Python。

![提取 132.1025 的 XIC，点峰出二级谱](docs/screenshots/02_leucine_ms2.png)

<sub>演示数据：输 m/z 132.1025（亮氨酸/异亮氨酸），4.0 min 出峰；点一下峰，下面直接给出这个位置的二级谱，主碎片 86.0965 是亮氨酸的特征离子。</sub>

---

## 为什么会有这个东西

如果你手上是 `.raw` 或 `.wiff` 文件，想看里面有什么，通常只有两条路：

| 路 | 问题 |
|---|---|
| 装 Xcalibur / PeakView / Analyst | 要授权、要收费；安装包几个 G；装完了界面复杂，光找"提个 m/z 看看"就要翻半天菜单 |
| 找人帮忙看 | 得排队，得描述清楚"我要看 132.1025"，来回好几轮 |

**这个工具就是解决这件事的。** 不需要懂质谱软件，不需要装任何东西：

- 一个 118 MB 的 exe，双击就开
- 界面只有三块：文件列表、m/z 输入、两张图
- 打开文件 → 输 m/z → 看峰 → 点峰看二级谱，四步

给做实验的人自己看数据用，不用等别人、不用求人。

---

## 能做什么

### 1. 看某个 m/z 的色谱峰（XIC）

输个 m/z，点「提取 XIC」，马上出图。

同一个文件里换 m/z 不用重新解析——**第一次打开约 2 秒，之后每换一个 m/z 大约 30 毫秒**。想连着看十个化合物，不用等。

![132.1025 的 XIC](docs/screenshots/01_leucine_xic.png)

图上会标出峰的位置和保留时间，纵轴自动用 `250M`、`1.5G` 这种好读的单位，不会给你一串 `2.5e+08`。

### 2. 点一下就出二级谱（MS2）

在色谱图上**点任意位置**，下面的框里立刻显示这个保留时间对应的二级谱。

- 同一个 m/z 有多张二级谱时，用 `◀ 上一张` / `下一张 ▶` 翻，上面的红线跟着移动
- 谱图上的 m/z 标 4 位小数，和仪器软件一致
- 谱棒从横轴长出来，不是飘在上面

### 3. 几个样本叠起来看（QC）

做 QC 或者看批间一致性，切到「QC 叠图」：

| 画法 | 什么时候用 |
|---|---|
| **Stack 堆叠** | 每个样本一条，上下排开，各自归一化到 100%。用来逐条比对峰形 |
| **Overlay 重叠** | 全部画在一根轴上，用颜色区分。看整体一致性最快 |

![QC Stack](docs/screenshots/03_qc_stack.png)

<sub>3 个 QC 样本，峰形基本重合 —— 这正是重复性好的表现。</sub>

![QC Overlay](docs/screenshots/04_qc_overlay.png)

不想归一化、要看样本间真实信号量差异时，把「归一化到基峰 100%」那个勾去掉就行。

### 4. 存图、存数据

- **存图**：谱图直接存 PNG（300 dpi，能直接放报告里）
- **存 peak list**：txt / csv 给自己看，**mgf / msp** 给 GNPS、MS-DIAL、Sirius 这些软件用

右键二级谱图就有这两个选项。

---

## 怎么用

### 第一步：下载

去 [Releases](https://github.com/JDSLHK/ms-viewer/releases/latest) 下载 `MSViewer.exe`，放到任意文件夹，双击。

> 第一次打开 Windows 可能提示"已保护你的电脑"，点**更多信息 → 仍要运行**即可。这是因为 exe 没有花钱做代码签名，不是有毒。

### 第二步：打开文件

点「添加文件…」，选你的数据。

| 你的文件 | 说明 |
|---|---|
| `.mzXML` / `.mzML` | **直接打开**，什么都不用装 |
| `.raw`（Thermo） | 需要先装一个免费转换工具，见下一节 |
| `.wiff`（SCIEX） | 同上 |

也可以直接把文件**拖进窗口**。

### 第三步：输 m/z，看峰

在「目标 m/z」框里输入你要看的质量数，点「提取 XIC」。

容差默认 10 ppm，一般不用改。如果你的仪器分辨率低、或者峰偏了，可以改大一点（比如 20 ppm），或者把单位切成 `Da` 用绝对质量窗口。

### 第四步：点峰看二级谱

在色谱图上点一下，下面的二级谱就出来了。有多张时用按钮翻。

### 想重新看全貌？

点「查看 BPC 图」，回到基峰色谱（不筛选 m/z 的完整图）。

---

## 如果我的文件是 .raw / .wiff

这类是仪器厂家的原始格式，需要一个免费工具 **ProteoWizard（msconvert）** 先转一下。

**要不要装？**

| 文件 | 需要吗 |
|---|---|
| `.mzXML` / `.mzML` | ❌ 不需要，直接打开 |
| `.raw` / `.wiff` | ✅ 需要，装一次就行 |

**怎么装：**

1. 打开官方下载页：**<https://www.proteowizard.org/download.html>**
2. 找到 **Windows 64-bit** 的安装包（文件名像 `ProteoWizard_3.0.xxxxx-x64.msi`），下载
   - ⚠️ 别下 `pwiz-src` 开头的源码包，也别下 Linux / Mac 版，这里要用 Windows 的
3. 双击 `.msi`，一路下一步（没管理员权限的话可以装到 `D:\tools\` 之类的目录）
4. 装完重新打开 MS Viewer，看左上角

**装完怎么确认能用：**

- 看到绿色徽章 `✓ msconvert 已加载` → 好了，直接拖 `.raw` 进去
- 看到红色徽章 `✗ 未加载` → 点它，选中安装目录里的 `msconvert.exe`
  （默认在 `C:\Program Files\ProteoWizard\ProteoWizard 3.0.xxxxx\`）

选过一次就记住了，以后打开不用再设。

> 转换时**输出目录别选网络盘**。msconvert 往共享盘写大文件很慢，本地硬盘上一个 500 MB 的 raw 大概 1~3 分钟。

<details>
<summary>为什么这个软件不打包 msconvert？（点开看）</summary>

不是不想带，是**许可证不允许**。

ProteoWizard 主体是 Apache 2.0，但它读 raw/wiff 靠的是一组**厂家专有 SDK**（Thermo 的 `RawFileReader`、SCIEX 的 `Clearcore`、Bruker 的 `CXT` 等）。这些 SDK 的条款比 Apache 2.0 严格得多，**禁止二次分发**。一份完整安装里 148 个 DLL，其中 38 个是这类 SDK。

剥掉它们也没用——剥掉就读不了 raw，那这功能等于没有。

所以只能让用户自己去官网装。这样你就是许可条款里的 "end-user"，只需要同意厂家条款，不涉及再分发。Skyline、MS-DIAL、OpenMS 这些软件也都是这么做的。

顺带一提，不带它程序体积才 118 MB；带上是 330 MB 起。

</details>

---

## 支持的格式

| 格式 | 仪器 | 直接打开 |
|---|---|---|
| `.mzXML` | 通用开放格式（Thermo 常用） | ✅ |
| `.mzML` | 通用开放格式（SCIEX 常用） | ✅ |
| `.raw` | Thermo | 需先装 msconvert |
| `.wiff` | SCIEX | 需先装 msconvert |

正离子、负离子都支持，极性会自动识别。

---

## 试一下

仓库里带了一个演示文件，`examples/demo_positive_mode.mzXML`（13 MB，正离子模式，12 分钟梯度）。

打开它，输 **132.1025**，点「提取 XIC」，你应该在 **4.0 min** 附近看到一个清晰的峰。点那个峰，下面会出二级谱，主碎片在 **86.0965**。

如果想试试 `.raw` 文件，Release 里也附了一个同名的小体积 raw（`demo_positive_mode.raw`，99 MB），内容和 mzXML 一样。

---

## 一些话

**这个工具只做"看"，不做"算"。** 没有峰积分、没有定量、没有统计。要定量请用 MultiQuant / Skyline 这些专业软件。它存在的意义是：让你在不想开重型软件的场合，两秒钟看到数据长什么样。

**某个 m/z 有峰但二级谱是空的？** 这是 DDA 采集本身的特点——仪器只挑信号最强的若干离子去打二级谱，没被挑中的就没有。不是软件问题。

**觉得缺什么功能？** 提个 [Issue](https://github.com/JDSLHK/ms-viewer/issues)，说清楚你要看什么、现在怎么不方便。做实验的人提的需求比什么都管用。

---

## 开源协议

MIT。随便用，包括商用。

用到的开源组件：PySide6（LGPL v3）、matplotlib / numpy / scipy（BSD 系）、pyteomics（Apache 2.0）。ProteoWizard 不在其中，需要你自己装。

---

同一个人做的其他质谱小工具：

- [mw-calculator](https://github.com/JDSLHK/mw-calculator) — 精确分子量 + 加合离子计算
- [sciex-data-process](https://github.com/JDSLHK/sciex-data-process) — SCIEX 定量结果一键整理
