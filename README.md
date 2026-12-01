# CGYRO Linear Tools

Linux 原生桌面工具，按 **提交 → 绘图 → 导出** 三页组织。重点处理不便整体载入 OMFIT 的大型 H 输出：按时刻、θ 节点和物种读取，重建速度空间。连接和在线更新位于顶部“设置”菜单。

发布与在线更新：[tdxy-liu/cgyro-linear-tools](https://github.com/tdxy-liu/cgyro-linear-tools/releases)。


## 界面与绘图外观

顶部语言选项可在中文和 English 之间即时切换，并在下次启动时恢复。语言切换只改变界面显示；CGYRO 参数名、输入文件、工作区中的参数值和已生成图像保持原样。

界面参照 [cgyro-plot-tools v0.3.7](https://github.com/tdxy-liu/cgyro-plot-tools/releases/tag/v0.3.7) 与用户提供的 design.md，采用暖白纸面、墨色文字和轻量菜单。保留三种字号 12/14/16 px、0.5 逻辑像素细线、无动画和无阴影；深色主题继续使用 Radix Slate/Blue。原生 Tk 的细线通过一个设备像素的混色近似显示。辅助说明通过悬停或键盘焦点查看。

顶部采用“文件、算例、绘图、设置、帮助、语言”原生菜单；“文件”保存或打开工作区。提交页把模板、附加文件和扫描配置的保存/载入收进输入区域的“更多”；Slurm 资源可展开编辑。绘图页支持中英文诊断名称筛选、分组折叠和拖动分栏，筛选不取消已选诊断。“绘制”和“绘图参数”并排位于诊断选项下方。导出页的刷新、全选和清空选择位于“更多”。所有下拉值使用原生菜单；需要自定义值的扫描横轴与 PNG DPI 保留输入框。Space、Down、Enter、F4 打开菜单，方向键/Enter 选择，Escape 取消。

绘图外观参照 [cgyro-plot-tools v0.3.0 主 GUI](https://github.com/tdxy-liu/cgyro-plot-tools/blob/44611837622f454aef42eb0dcebb8253609ae92f/cgyro_comparison_plotting.py)：Arial/Liberation Sans/DejaVu Sans 字体回退，正文与轴文字 14 pt，轴内图例 10 pt，曲线 2 pt、标记 4 pt，5×4 英寸基础面板与 100 DPI。多面板报告按内容扩展画幅。普通二维图使用相同的自定义色图；相位保留循环色图。无宋体的 Linux 环境使用随包的 Noto CJK；PDF 保留兼容 CFF 中文字体的嵌入方式。

UI 字号与绘图字号互相独立。外观调整不改变频率统计、DMD、H 归一化、插值、相位轮廓、色标数值范围或模拟输入。

## 三页工作流

### 01 提交

在“算例配置”载入 input.cgyro、GACODE 示例，附加 input.gacode 等输入。扫描取值与参数分组参考 [CGYRO_TGLF_scan 1.24.73](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/tag/omfit/tdxy-liu/cgyro-tglf/1.24.73)。初始沿用输入 KY，独立参数轴为 0，不自动开启网格扫描。

- KY 可选列表、线性范围、对数范围或沿用输入。列表支持数值、逗号分隔、方括号及 np.linspace / np.logspace / np.arange；解析器只接受有限数值语法，不执行 Python 代码。
- 支持 0–3 个独立参数轴，每轴按列表、实际值范围、原值倍数或沿用输入取值。各轴与 KY 独立组合；同轴联动参数必须等长，按序配对。**没有 N_XI=2×N_ENERGY 的限制**。
- “固定参数”支持中文/参数名搜索、分类、原值及修改值对照；参数目录以配置的 CGYRO 解析器为准。未修改项保留输入值，整数参数不自动取整。物种数量、质量、电荷和密度等组成参数在完整输入中编辑。
- “预览组合”使用与生成输入相同的解析逻辑，可导出实际值 CSV。可保存/载入扫描 JSON；配置包含输入和资源，不包含 SSH 凭据或附属剖面文件。固定值与扫描轴重复时要求明确选择，不静默覆盖。
- 可选按 ky 缩放时间，仅 ky > 1 时将 DELTA_T 和 MAX_TIME 分别除以 ky，与参考版本一致；默认关闭。扫描这两个时间参数时禁止同时缩放。

诊断输出默认“沿用输入 / 固定参数”。也可选仅频率、场历史或 H + 场历史预设；后两者启用 HIPREC_FLAG=1 和 THETA_PLOT=N_THETA。选择预设后，不能再把同一输出开关作为固定值或扫描轴。

点击“生成扫描”后自动切换到同页的“作业队列”。可以查看清单和脚本，执行预检，再提交。预检只上传输入、运行参数解析器和 sbatch --test-only；只有点击“提交算例”才启动作业。重复提交有回执保护；失联且提交回执未知时不自动重投。

每例 1 MPI × 可配置 OMP，使用 Slurm 数组。没有自动续算、取消或多节点 MPI 按钮。模板若含非线性配置，必须改成单 ky 线性配置才能生成。

### 02 绘图

直接选择一个算例目录或响应 NPZ，或通过“算例库”导入并选择多个算例。读入阶段只检查元数据，**不读完整 H 历史，也不计算大型 H 文件哈希**。

| 分组 | 可选诊断 |
|---|---|
| 速度空间 | H/φ 幅角、对数幅值、实部、虚部；离子与电子响应对照；H 的 θ–ξ 结构、一维截面 |
| 频率与收敛 | 实频与增长率扫描；相对参考网格误差；未收敛时间演化与谷底；DMD 与留出验证；频率时间曲线；末帧频率谱 |
| 模结构与场 | 指定速度节点 H 模结构；沿磁力线复模结构；场强时间演化；径向波数谱；Legendre 谱 |
| 几何与数值 | 各物种线性通量演化；磁几何与磁面；时间积分误差 |

共 21 项，统一按诊断内容组织。只接受 NONLINEAR_FLAG=0、N_TOROIDAL=1。没有三波转移、FULLT、带状流等非线性绘图选项。缺少所需输出的选项置灰，悬停说明原因；多算例部分缺失逐项记录。

“绘图参数”提供帧、θ、物种、采样数、±π/2 等相位线、实虚部色标、扫描轴、参考网格、DMD 秩和训练比例等。新算例默认选最接近 θ=0 的节点和电子物种；面板显示首例可用帧及对应时间。其他场参数可使用 JSON 配置。

绘图项启动时全部不勾选，读入或重新读取数据不自动选项。只有手动选择或明确恢复工作区才恢复所选诊断。H 的四个分量独立选择，多选时组合为一页。先重建复响应再取幅角或幅值。预览按窗口缩放，前后翻页；参数变化不会自动触发读取。

### 03 导出

选择图页、调整顺序、合并带书签 PDF，或导出 PNG、SVG。不同报告的图页可组合，已有 PDF 可用“加入 PDF”导入。Ctrl / Shift 多选，按列表顺序导出。

可附带已有 CSV、H 切片 NPZ 和来源 JSON；不复制原始大型 H。PNG 使用所选 dpi；SVG 字形转路径，保证跨机器外观。预览与导出取同一 PDF 图页。导出写入新的命名目录，已有同名目录不会被覆盖。

“文件”菜单保存路径、参数、诊断选择和导出顺序，不保存 H 数组。支持读取旧版工作区。新生成的绘图报告没有目录页，预览和 PDF 直接从第一张图开始。

## 读取与数值约定

H 用只读 memmap 按切片访问，固定 complex64；场精度由 HIPREC_FLAG 决定。单切片与缓存各限 64 MiB，按源文件大小、修改时间和索引失效。追加输出只读取 H/场/时间一致的完整帧，未完成的末尾不参与。

原生反变换支持线性单 ky、VELOCITY_ORDER=1、THETA_PLOT=N_THETA、BOX_SIZE=1、PROFILE_MODEL=1、PX0=0、q*S>0。完整流支持 HIPREC_FLAG=0/1，旧末帧缓存支持 HIPREC_FLAG=1；其他布局明确报告原因。仅有末帧中平面缓存时，H 图限于该时刻和坐标。

频率停止取末帧；其余停止状态取末最多 20 次均值和最小–最大范围，范围不是置信区间。参考默认 24×48，仅匹配同物理参数、已选择且已收敛的算例，不跨 ky、β、碰撞率等物理条件比较。

三行响应对照依次为离子 log10 幅值、电子幅角、电子 log10 幅值。品红线表示原几何俘获–通行边界。实虚部共用对称色标，symlog 阈值为本图最大绝对值的 1%。

DMD 分解完整复电势，不分解 H/φ；保留后段作验证，模态幅值占比不是能量占比。自动时间事件匹配、DMD 模态 H 图和自动选秩尚未泛化到 GUI。

DMD 在读取完整历史前估算数组与 SVD 的峰值内存，使用参数中的“DMD 与场历史内存上限 / MB”（默认 1024 MB）。超过预算会停止并报告原因，不自动降采样或改变秩。速度空间对比图与 H 切片共用采样数和等相位线选项；重建失败的算例会列入报告警告。

结果下载按块写入临时文件，完成校验后导入。单批解压数据上限 2 GiB，场历史单文件上限 256 MiB；超限请关闭诊断下载，完整 H 宜直接在服务器桌面读取。原 Windows 神马会话下载沿用已有适配器的主机指纹校验。提交结果不确定时显示“提交待核实”，禁止再次提交或修改资源；“检查作业状态”会同时核对作业名称和工作目录来恢复回执。队列尚未可查或发现多个匹配时保留待核实状态，不猜测作业号。

模结构与场诊断复用包内 vendor/gacode，也可在设置中选择已有 GACODE 源码。保持原定义与归一化，H 模结构与 H/φ 速度空间不属于同一种归一化。θ–ξ 等诊断需要完整 H 历史，默认单文件读取上限 1024 MiB，可在参数中设置。SSH 默认下载末帧中平面和场历史，完整 H 诊断宜在服务器桌面运行。

## 安装和启动

需要 Python 3.10+、Tk、venv。解压 Release 安装包后：

~~~bash
bash install_linux.sh
bash start_linux.sh
~~~

安装创建本工具的 .venv，不修改系统 Python。指定解释器可用 PYTHON=/path/to/python3；离线安装可设置 WHEEL_DIR。已有环境可直接运行 python3 app.py。

新安装同时使用 requirements.txt 和 constraints.txt，安装清单保存在 .venv/installed-packages.txt。发布包附带 dependencies.json，记录构建环境与锁定版本；不自动更换已有计算环境的依赖。

已配置的合肥、太原、新神马桌面使用：

~~~bash
bash ~/bin/CGYRO-Linear-Tools.sh
~~~

默认分区分别为 hfacnormal01、tyhcnormal、parallel31，可在资源表单修改。连接与计算环境在“设置”中管理；支持本机 Slurm、已有 SSH 密钥/agent 与 known_hosts，不保存密码。原 Windows 神马会话是开发工作区的可选连接。修改配置仅影响新项目。

需要真实 Linux 桌面或可用 DISPLAY。包内提供 Noto Sans CJK SC 正常/粗体与 OFL 许可，仅注册到进程。部分 Conda Tk 不含 Xft；可使用本工具私有 Tk 运行库，不能用“tkinter 导入成功”代替中文验证。

~~~bash
.venv/bin/python check_environment.py --gui
.venv/bin/python tk_runtime.py --install-from /path/to/tk-8.6-source
~~~

编译需要 gcc、匹配 Tcl 开发文件和 Xft/Fontconfig 开发库；安装仅写 .runtime/tk-xft，不替换系统或其他工具的库。每次启动校验 Python/Tk 哈希。在线更新保留机器专用运行库。

远程 X11 默认缩放上限 1.5，可设置 CGYRO_UI_SCALE（0.75–4）。数据默认位于 ~/CGYRO_Linear_Workbench，可通过 CGYRO_WORKBENCH_HOME 指定。

## 在线更新

独立发布源 tdxy-liu/cgyro-linear-tools。在 **设置 → 在线更新** 执行检查、下载校验、启用，关闭并重启生效。支持回退和离线包；启动失败可用 bash start_linux.sh --original。

更新校验应用 ID、版本、大小、SHA256、压缩包路径及依赖。输入、结果、环境与原安装保留，不自动升级 pip 依赖。在线更新中的“更新连接”与非线性工具 v0.3.7 一致：默认 HTTP 代理为 `http://47.102.120.146:18889`，也可选择直连、SOCKS5 或 SSH 中转。设置只影响工具更新，HTTPS 证书校验保持开启。首次沿用 `~/.cgyro_comparison_tool/update_connection.json` 中已保存的连接；之后独立保存到 `CGYRO_WORKBENCH_HOME/update_connection.json`。维护说明见 [RELEASING.md](RELEASING.md)。

DNS、连接超时、TLS 和 HTTP 错误分别显示原因，脱敏诊断保存在工作目录 updates/last_error.json。不能联网时，可从可联网的电脑取得相同发布版本的 ZIP 和 linear-update.json，在“导入更新包”中选择两者。安装中断后可重新导入相同包，校验已有文件后恢复启用记录。

## 与现有工具的关系

- [CGYRO-TGLF-scan](https://github.com/Liu-s-CGYRO-project/CGYRO_TGLF_scan/releases/tag/omfit/tdxy-liu/cgyro-tglf/1.24.73) 在 OMFIT 中组织输入和标量扫描；本工具可直接读取其原生目录，无需把大型 H 放入 OMFIT 项目。
- [cgyro-plot-tools v0.2.42](https://github.com/tdxy-liu/cgyro-plot-tools/releases/tag/v0.2.42) 面向非线性绘图；这里适配其私有 Xft Tk、离线字体策略和局部滚动，独立发布。
- vendor/gacode 是研究仓库源码快照，包含本仓库修改，不声称是最新未修改上游发行版。保留许可证、逐文件 SHA256、来源记录，报告记录实际读取器与绘图器哈希。

## 开发验证

desktop.py / workflow_ui.py 管理三个页面；linear_workflow.py 统一诊断选择与导出；core.py 管理扫描与持久化；models.py 校验资源和回执；transport.py / result_transfer.py 管理连接和流式下载；remote_agent.py / runner.py 管理 Slurm；diagnostics.py / plots.py 与 numerics/ 处理科学数据。

~~~bash
python3 -m pip install -r requirements.txt -c constraints.txt
xvfb-run -a python3 -m unittest discover -s tests -p 'test_*.py' -v
python3 tests/audit_workflow.py --fixture /path/to/slice.npz --output /path/to/qa --screenshots
~~~

真实 GUI 审查覆盖两种窗口尺寸、三页、H 四分量、独立扫描轴、PDF/PNG/SVG/NPZ 导出和中文渲染。不会提交实际计算。大型科研数据不进入发布包。

### 作业结果、重算与大图预览

- 在作业队列中选择算例，点击“载入结果并绘图”。未选择单个算例时载入该项目的可用结果。
- 选择失败算例，点击“修改后重算”，逐例编辑 input.cgyro 和资源，再生成重算项目、预检、提交。未选择单个算例时收集当前失败项。原项目和结果保留。
- 绘图页“速度空间”中的“H / φ 物种”可选择离子、电子或两者。离子包含该算例中可读取的各离子物种；离子与电子并排，每页最多六个面板，按需分页。
- 预览区用“放大 / 缩小”或 Ctrl + 滚轮缩放，拖动图像平移，“适应窗口”复位。双击预览或点击“大图窗口”可独立查看；仅改变预览，不影响导出尺寸和 DPI。
- 灰色选项悬停时列出缺少的文件。H 结构图需要原计算目录中的多维 H 输出；末帧中平面缓存和 NPZ 切片不包含完整的 θ 方向数据。

内存默认选择“服务器默认”，只指定核数等资源，Slurm 按分区默认配置分配内存。切换“手动设置”后可输入 GB。已有项目保留原资源；需要改为默认时，在作业队列选择“修改资源 → 内存 → 服务器默认”，保存后重新预检。运行中的作业不受影响。
