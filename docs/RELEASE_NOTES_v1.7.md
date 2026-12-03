## MS Viewer v1.7

BPC / XIC / MS2 三合一质谱数据查看器。Windows 免安装，下载 `MSViewer.exe` 双击即用，不需要装 Python。

### 这个版本能做什么

- **一次解析建索引**：200 MB / 1190 万峰的 mzXML 解析约 5 秒，之后换任意 m/z 提 XIC 约 **30 毫秒**
- **点色谱图看二级谱**：在 XIC 上点任意位置，下图立刻出对应 RT 的 MS2；同一 m/z 有多张时用 `◀ ▶` 切换，上图红线跟着移动
- **QC 叠图**：Stack（每样本一条子图，各自归一化）/ Overlay（同一根轴上叠多条），可关掉归一化看绝对强度
- **导出**：谱图存 PNG；peak list 存 txt / csv / mgf / msp（MGF 可直导 GNPS / MS-DIAL / Sirius，已验证 `pyteomics.mgf.read()` 可解析）

### 本版修复

- **切到「QC 叠图」立即出图**。以前必须先点一下文件列表才有反应——因为切换模式没有接重绘，而且添加多个文件时只有第一个被解析，其余只挂在列表里。现在切过去会自动把剩余文件串行补加载，边加载边画（实测 3 份 22 MB 文件 1.6 秒补齐）
- **新增 Overlay 叠图**。之前只有 Stack，现在两种画法可切换，另有「归一化到基峰 100%」开关
- **横坐标严格按实际采集时间**。左端固定 0、右端 = 实测最大 RT + 2% 余量，**不写死 12 / 20 min**。5 min 小分子梯度和 60 min 蛋白组出来就是各自的真实比例
- 叠图配色改为按下标取 `tab10`（原来用 `linspace` 采样，3 个文件拿到蓝/棕/青，蓝青几乎分不清）
- 曲线高度重合时补一句提示，避免误以为「只画了一条」
- 启动脚本不再写死开发机的 Python 路径，改为自动探测

### 关于 msconvert（重要）

本 Release **不包含** ProteoWizard / msconvert。

- 打开 `.mzXML` / `.mzML` → **完全不需要**，所有功能都能用
- 要直接读 `.raw` / `.wiff` → 需要自己装一次

**为什么不自带**：msconvert 读 raw/wiff 依赖 Thermo `RawFileReader`、SCIEX `Clearcore`、Bruker `CXT` 等**厂商专有 SDK**，这些库的条款比 Apache 2.0 严格得多，不允许二次分发。Skyline、MS-DIAL、OpenMS 也都是让用户自己装。

**怎么装**：去官方下载页 <https://www.proteowizard.org/download.html>，选 Windows 64-bit 的 `.msi`，一路下一步。装完打开本软件，左上角徽章会自动变绿；如果是红的，点它指定 `msconvert.exe` 即可（路径会记住，下次不用再设）。

详细步骤（含无管理员权限的情况）见 README 的「安装 msconvert」章节。

### 文件

| 文件 | 说明 |
|------|------|
| `MSViewer.exe` | 主程序，118,079,815 字节（112.6 MB），免安装 |
| `MD5.txt` | 校验值 |

```
md5   91c4f0d8f65d33c04124b324747084e9
```

### 系统要求

Windows 10 / 11 64-bit。已在 Windows 10 Pro (1920×1080) 实测。

### 首次运行可能遇到

Windows SmartScreen 会拦一次（exe 没做代码签名）——点「更多信息」→「仍要运行」。
部分杀软会对 PyInstaller 打的包报启发式告警，加白名单即可。

---

有问题请到 [Issues](https://github.com/JDSLHK/ms-viewer/issues) 反馈，附上软件版本、文件格式和报错截图。
