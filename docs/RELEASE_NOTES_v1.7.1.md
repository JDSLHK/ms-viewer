## MS Viewer v1.7.1

在 Windows 上双击就能看 LC-MS 数据的免费小工具。

不用装 Xcalibur，不用买授权，不用学工作站。拖一个文件进去，输个 m/z，出峰、出二级谱。

### 这版修了什么

**拖放真的能用了。** v1.7 的界面文案写了「把文件拖进窗口」，但代码里没实现拖放 —— 拖进去窗口毫无反应。这版补上了：

- 从资源管理器拖 `.mzXML` / `.mzML` / `.raw` / `.wiff` 到窗口任意位置都能打开
- 一次拖多个文件也行，会按「先能读的、后要转的」顺序处理
- 拖进来的路径会自动规范化，不会因为斜杠方向不同而在列表里出现两条一样的

其他行为没有变化。

### 下载哪个

| 文件 | 说明 |
|---|---|
| `MSViewer.exe` | **主程序**，113 MB，双击就能用，不用装 Python |
| `demo_positive_mode.mzXML` | 演示数据（13 MB），拿它先试软件 |
| `demo_positive_mode.raw` | 同一份演示数据的 Thermo raw（99 MB），想试 raw 转换就下这个 |
| `MD5.txt` | 校验值 |

**只是想看数据** → 下 exe + mzXML 就够了。

**手上是 .raw 文件** → 还需要装一个免费工具 ProteoWizard，见下面。

### 先试一下

打开软件，把 `demo_positive_mode.mzXML` 拖进去，在「目标 m/z」输 **132.1025**，点「提取 XIC」。

你应该在 **4.0 min** 附近看到一个清晰的峰。点那个峰，下面会出二级谱，主碎片在 **86.0965**。

这是亮氨酸/异亮氨酸的特征离子。

### 如果我的文件是 .raw / .wiff

这类是仪器厂家的原始格式，需要一个免费工具 **ProteoWizard（msconvert）** 先转一下。本程序**不包含**它。

| 文件 | 需要装吗 |
|---|---|
| `.mzXML` / `.mzML` | ❌ 不需要，直接打开 |
| `.raw` / `.wiff` | ✅ 需要，装一次就行 |

**怎么装：**

1. 打开官方下载页：**<https://www.proteowizard.org/download.html>**
2. 选 **Windows 64-bit** 的安装包（`ProteoWizard_3.0.xxxxx-x64.msi`）
3. 双击 `.msi`，一路下一步
4. 装完重新打开 MS Viewer，看左上角：绿徽章 → 好了；红徽章 → 点它选中 `msconvert.exe`

选过一次就记住，以后不用再设。

**为什么不自带**：msconvert 读 raw/wiff 依赖 Thermo `RawFileReader`、SCIEX `Clearcore`、Bruker `CXT` 等厂家专有 SDK，这些库禁止二次分发。你自己去官网装，就是许可条款里的 "end-user"，只需同意厂家条款。Skyline、MS-DIAL、OpenMS 也都这么做。

### 系统要求

Windows 10 / 11 64-bit。

第一次打开可能提示「已保护你的电脑」——点**更多信息 → 仍要运行**。这是因为 exe 没做代码签名（要花钱买证书），不是有毒。

### 这个工具做什么、不做什么

**做**：看 BPC、提任意 m/z 的 XIC、点峰看二级谱、多样本叠图对比、存图、导出 peak list（txt/csv/mgf/msp）。

**不做**：峰积分、定量、统计分析。要这些请用 MultiQuant / Skyline。

它存在的意义是：让你在不想开重型软件的场合，两秒钟看到数据长什么样。

---

完整使用说明见 [README](https://github.com/JDSLHK/ms-viewer#ms-viewer)。
