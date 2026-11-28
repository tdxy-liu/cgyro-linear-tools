# CGYRO Linear Workbench · H 速度空间诊断

Linux 原生 Tk 图形界面，重点处理不便整体载入 OMFIT 的大型 H 输出：按时刻、θ 节点和物种读取，重建速度空间，查看幅角、幅值、实部与虚部，导出切片和 PDF。保留线性扫描、Slurm 管理、DMD 与 GACODE 官方工具接口。数值模块、示例输入和参数解析器随包提供，程序不启动网页服务。

发布与在线更新：[tdxy-liu/cgyro-linear-tools](https://github.com/tdxy-liu/cgyro-linear-tools/releases)。使用 Release 附件中的 Linux 安装包。

## 与现有工具的分工

| 工具 | 主要用途 | 连接方式 |
|---|---|---|
| 本工具 | 大型 H 输出、速度空间、相位 / 幅值 / 实虚部、未收敛诊断与报告 | 直接打开原生算例目录；只导出需要的切片 |
| [CGYRO-TGLF-scan](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/tag/omfit/tdxy-liu/cgyro-tglf/1.24.73) | OMFIT 中的扫描、输入和标量结果组织 | 读取其生成的 CGYRO 目录，无需将 H 数组放入 OMFIT 项目 |
| [cgyro-plot-tools](https://github.com/tdxy-liu/cgyro-plot-tools/releases/tag/v0.2.42) | 非线性绘图 | 复用并适配私有 Xft Tk、离线中文字体处理；参考局部滚动与工具栏布局，各自独立发布 |

## 大型 H 的日常使用

1. 在首页 **H 浏览器** 选择原生算例目录，点击“读取目录信息”。只检查输入、坐标、时间和文件尺寸，不读整个 H，不计算大文件哈希。
2. 选择帧索引（从 0 开始，-1 为最后完整帧）、θ 节点和物种；界面显示对应时间。仅有末帧缓存时，可选范围限于缓存时刻与中平面。
3. 选择幅角 / 对数幅值、实部 / 虚部或四图对照，点击 **读取切片并绘图**。参数变化不会自动触发读取。
4. 原生复响应先重建，再取相位或幅值。可叠加 ±π/2。实虚部共用零中心对称色标；symlog 线性阈值为本图最大绝对值的 1%，刻度仍为原始数值。
5. 工具栏支持缩放、平移；导出 PDF/PNG/SVG 与预览共用同一 Figure，并附来源 JSON。小型 NPZ 可再次打开；切片不是含完整时间频率的扫描报告 NPZ。
6. 工作区菜单保存路径、选项和报告选择，不保存 H 数组。恢复时不读 H，点击“读取目录信息”后恢复帧选择。

H 通过只读 memmap 按切片访问，固定为 complex64；场文件按 HIPREC_FLAG 解释。选中切片与缓存各限 64 MiB。缓存按源文件尺寸、修改时间和索引失效。追加输出时只选择时间、H、场均完整的帧；读取中发生修改会提示刷新重试。实际磁盘读取粒度由系统页面决定，逻辑切片字节数不等同于实际 I/O。

## 在线更新

默认源为 `tdxy-liu/cgyro-linear-tools`。在 **在线更新** 页点击 **检查更新 → 下载并校验 → 启用已校验版本**，关闭并重启生效。输入、结果、配置、Python 环境和原安装保留。支持回退、离线更新；启动异常时运行 `bash start_linux.sh --original` 返回原始安装。

验证应用 ID、版本、尺寸、SHA256、压缩包路径和依赖。只接受本工具的 `linear-update.json`；不会使用非线性或 OMFIT 发布包。支持系统 HTTPS_PROXY / NO_PROXY，不预设第三方代理。维护流程见 [RELEASING.md](RELEASING.md)。

## Linux 安装和启动

需要 Python 3.10 或更新版本、Tk、venv。包内提供 Noto Sans CJK SC 正常/粗体及 OFL 许可，启动时仅注册到本进程。Linux Tk 需要 Xft 支持；部分 Conda 的 core-X11 Tk 无法使用现代字体，会把中文显示成 `\uXXXX`。安装程序不使用 sudo，也不修改系统环境。

解压到自己的目录，进入 `cgyro_linear` 文件夹后执行：

```bash
bash install_linux.sh
bash start_linux.sh
```

安装脚本创建本目录的 `.venv`，通过 pip 安装 `requirements.txt`。如需选择解释器，执行 `PYTHON=/path/to/python3.10 bash install_linux.sh`。离线集群可先在兼容 Linux 上准备 wheel 包，再执行 `WHEEL_DIR=/path/to/wheels bash install_linux.sh`。已有完整 Python 环境时直接 `python3 app.py`。

需要桌面应用菜单入口时执行 `.venv/bin/python install_launcher.py`。启动需要 Linux 图形桌面或可用的 DISPLAY；纯 SSH 终端不具备桌面显示。依赖检查：`python3 check_environment.py`。

安装后在真实图形会话执行 `.venv/bin/python check_environment.py --gui`，确认汉字渲染成功。它会实际测量汉字，而非仅检查 tkinter 能导入。若现有 Tk 不支持 Xft，可从官方 tcltk/tk 获取并解压匹配的 Tk 8.6 源码，然后运行 `.venv/bin/python tk_runtime.py --install-from /path/to/tk-source`。这需要 gcc、匹配的 Tcl 开发文件及 Xft/Fontconfig 开发库；仅安装到本工具 `.runtime/tk-xft`。启动时校验 Python 与库哈希，在线更新保留这份机器专用运行库。

Linux 远程 X11 的默认 Tk 缩放上限为 1.5，避免错误 DPI 把控件放大并挤出窗口。需要时可用 `CGYRO_UI_SCALE=1.5 bash start_linux.sh` 指定缩放（0.75–4）。表单可局部滚动，鼠标滚轮不会跨页劫持绘图画布。

数据默认保存在 `~/CGYRO_Linear_Workbench`；可通过 `CGYRO_WORKBENCH_HOME` 指定其他路径。Windows 开发预览用 `start.ps1`，数据默认在仓库 `outputs/cgyro_linear`。

## 运行环境

在「运行环境」页设置并保存：

- **本机 Slurm**：在合肥、太原或神马 Linux 桌面直接运行，使用当前用户调用 CGYRO 和 Slurm。
- **SSH**：从另一台 Linux 桌面访问计算服务器；填写 SSH 主机或 `~/.ssh/config` 中的别名。使用已配置的密钥 / SSH agent 和 known_hosts，不保存密码。
- **原 Windows 神马会话**：仅用于原仓库中的已有连接，不是 Linux 包的必要依赖。

设置服务器项目根目录、CGYRO 环境脚本、Slurm 程序目录和本地参数解析器。包内解析器为当前 JET 工程版本；若服务器版本不同，需要把服务器对应的解析器及其依赖复制到本地，再选择该文件。新项目保存创建时的连接配置，修改运行环境不会改变旧项目的目的服务器。

## 使用流程

1. **建立扫描**：载入自己的 input.cgyro、选择 35 套 GACODE 示例之一，或使用 JET 基准。需要时附加 input.gacode 等输入。KY、N_ENERGY、N_XI 填逗号分隔列表；其他轴填 JSON，例如 `{"SCALE_TRAP": [0, 0.5, 1]}`。每个轴独立组合，**不存在 N_XI=2×N_ENERGY 的限制**。示例包含非线性输入，提交前仍必须改成单 ky 线性配置。
2. 选择仅频率、场历史，或 H + 场历史。后两种启用 `HIPREC_FLAG=1` 和 `THETA_PLOT=N_THETA`。低 β 极限预设为 β=0.0001、N_FIELD=3；严格静电预设为 N_FIELD=1。
3. 生成输入后，在**作业管理**检查配置和提交脚本。预检只上传输入、执行实际参数解析器和 `sbatch --test-only`。
4. 点击**提交这批算例**才调用 sbatch。每次提交有回执；重复点击返回同一回执。失联导致已有提交意图却无回执时，不自动重投，需要核对服务器记录。
5. 查看状态、下载结果。勾选诊断时下载末帧 H 中平面切片和完整复电势历史，完整 H 历史保留在服务器。下载后自动导入结果列表。
6. **结果与诊断**中选择算例，设置报告内容、任意数值参数横轴、参考网格、离子索引、时间起点和 DMD 参数。生成 PDF 后直接在**报告预览**逐页查看；同目录保留 PNG、summary.csv、report.json，以及所选 DMD 的 JSON / NPZ。重复下载分别保存，旧条目可以「移出列表」，原始文件保留。

已有原生 CGYRO 输出目录或包含 `config/t/freq` 的标准响应 NPZ 可直接导入。双击结果行查看数据来源和完整参数。原有专题 PDF 可通过报告预览的「打开 PDF」查看。

## 诊断约定

- 正常作业退出不等于频率收敛。频率停止取末帧；其余状态取末最多 20 次均值及最小–最大范围，范围不是置信区间。速度空间图始终对应末帧瞬时响应。
- 参考网格可自行设置，默认 24×48。只有同物理设置的已选择、已收敛算例才作为参考。不同 ky、碰撞率、β、SCALE_TRAP 或其他物理系数分别分组。重复参考或重复网格会报错，请选择需要比较的一份。
- 速度空间先插值复响应，再取幅值或幅角。三行依次为离子 log10 幅值、电子幅角、电子 log10 幅值；电子叠加 ±π/2，保留原生节点和几何参考边界。离子和电子采用各自幅值色标。SCALE_TRAP 改变时，品红线仅表示原几何边界。
- DMD 使用完整复电势，不分解归一化 H/φ。用户指定秩、起点和训练比例，后段数据留作验证；模态幅值占比不是能量占比。

## 当前支持范围

作业资源为每例 1 MPI × 可配置 OMP 的 Slurm 数组，沿用已验证的神马 Intel MPI 环境。其他集群可修改环境路径和分区，但仍应先预检。当前没有自动续算、取消、多节点 MPI 按钮。

速度空间模板可选择任意正电荷离子，按负电荷识别动理学电子；无动理学电子时只画离子幅值。原生反变换限定：线性单 ky、VELOCITY_ORDER=1、THETA_PLOT=N_THETA、BOX_SIZE=1、PROFILE_MODEL=1、PX0=0、q*S>0。完整 H 流读取支持 HIPREC_FLAG=0/1；旧末帧缓存仅支持 HIPREC_FLAG=1。其他布局可读取频率，H 会说明不支持的原因。官方 H 模结构接口支持另一套布局，但保留单文件大小限制，不作为大 H 浏览的替代。

本版支持任意完整帧的 H 切片浏览，以及末帧批量报告、未收敛时间曲线和复电势 DMD。自动时间事件筛选、+π/2 轮廓匹配、DMD 模态 H 图、自动选秩尚未泛化到界面；已有专题 PDF 可直接打开。缺少 H 或场历史时列出缺失项。

## GACODE 官方工具

「官方工具」页直接使用包内 `vendor/gacode` 的 Python 接口；可在运行环境中换成自己的 GACODE 源码目录。包内是当前研究仓库的源码快照，含本仓库修改，**不声称是未修改的最新上游发行版**。保留 Apache-2.0 许可、逐文件 SHA256 和来源记录；每份报告另记实际读取器与绘图器哈希。

| 类别 | 已接入的接口 |
|---|---|
| 线性与基础 | freq、ky_freq、ball、geo、error |
| H 分布函数 | hball、hb、hbcut |
| 通量与场谱 | flux、ky_flux、ky_phi、kx_phi、kxky_phi、poly_phi、shift、kx_shift |
| 带状流与全局输出 | phi、zf、rcorr_phi、xflux、low、corrug |
| 本仓库扩展 | triad、triad_v2、triad_v3、fullt |
| 数值与输入 | MPI 分解建议、输入解析、restart 头信息、官方数组导出 NPZ、通量及通量谱导出、JSON / IMAS / TGLF 导出、cgyrodmd、通量窗口统计 |

共 26 个绘图入口，覆盖本仓库 `cgyrodata_plot` 的全部绘图方法。用 Ctrl / Shift 多选即可合并为带书签的 PDF。物种、场、末帧、平均窗口及归一化在表单配置，其余参数可在「查看全部参数」中查阅，填入高级 JSON。不同图只使用适用参数；例如 hb / hbcut 使用官方固定的若干能量截面，hball 使用 ie。

官方绘图保留其原始定义和归一化，**官方 H 图与工作台的 H/φ 速度空间图不是同一归一化**。桥接层只做选择性文件读取、完整 H 历史的精度识别，以及 hbcut 标题中 xi/theta 转义的兼容修正。输入及重启工具在报告目录的工作副本上运行，不修改源算例。

单 ky 线性算例不能生成多 ky 通量谱；全局、三波、FULLT 等也要求对应输出，缺失时报告具体原因。完整 H 历史须在本机可读：SSH 默认仅回收末帧中平面和场历史，若要运行官方 H 历史诊断，请在服务器桌面上选择原始目录，或另行下载完整文件。每个二进制文件默认读取上限为 1024 MiB，可在高级参数中设置 `memory_limit_mb`。

官方 `cgyrodmd` 自动寻模额外依赖 PyDMD，可用 `.venv/bin/python -m pip install -r requirements-optional.txt` 安装。其输出与工作台带留出验证的固定秩 DMD 分别保留。Mayavi 三维动画、数据库批处理、清理算例和改写重启文件的命令未加入按钮。

## 文件结构与验证

`desktop.py` 为原生窗口，`core.py` 管理输入、扫描清单与连接；`remote_agent.py` / `runner.py` 负责预检和 Slurm；`diagnostics.py` / `plots.py` 读取数据并生成报告；`numerics/` 保存独立的已验证数值核心及来源哈希，`assets/` 保存输入和解析器。

```bash
python3 -m unittest discover -s tests -v
```

测试包含独立能量 / 俯仰角扫描、附属输入、物理参考分组、单 / 多物种重建、停止状态统计、已知双模态 DMD 和重复提交保护。`tests/smoke_existing.py` 与 `tests/smoke_official.py` 使用开发仓库内的真实数据检查原生读取、报告、官方图和源文件不变；独立包不含这些大型原始数据。`tests/smoke_gui.py` 需要可用桌面显示，检查六个界面和 PDF 预览。GUI 开发验证不会提交实际计算任务。
# 站点安装入口

集群桌面可通过 `bin/CGYRO-Linear-Tools.sh` 启动。站点启动器可设置
`CGYRO_DEFAULT_PARTITION`，例如合肥 `hfacnormal01`、太原 `tyhcnormal`、
新神马 `parallel31`；该值仅作为新项目的默认分区，提交前可在资源表单修改。
Python 依赖应放在独立环境中；不要升级或替换其他 CGYRO / OMFIT 工具的环境。

