# 发布与在线更新

独立发布仓库：`tdxy-liu/cgyro-linear-tools`。应用 ID 为 `org.cgyro.linear-workbench`。

发布前在锁定依赖的 Linux 环境运行单元测试和 GUI 检查，保存验证记录。项目不启用 GitHub Actions，本地验证记录见 VALIDATION.md。

1. 更新 `release.json` 和 `CHANGELOG.md`；`version.py`、窗口版本和发布清单均读取 `release.json`，不再单独填写版本号。打包自动提取对应版本的更新说明。
2. 执行单元测试及真实 DISPLAY 下的 `check_environment.py --gui` 与 `tests/audit_workflow.py --screenshots --output /path/to/qa --fixture /path/to/slice.npz`。逐页检查截图；测试记录应包含中文渲染、两个窗口尺寸、侧栏、滚动和 H 导出，不以窗口能启动代替显示验证。科学数据集不放入仓库；有真实数据时另跑 smoke_h_gui.py / smoke_existing.py。
3. 涉及界面语言时，再执行 `tests/check_i18n_workflow.py`，验证中英文切换、英文参数搜索与重启记忆。

4. 在仓库根目录执行：

```bash
python -m pip install -r requirements.txt -c constraints.txt
python package_release.py --destination dist --release-url https://github.com/tdxy-liu/cgyro-linear-tools/releases/download/v0.5.8
```

5. 将对应提交标记为 `v0.5.8` 并发布 Release。上传以下六项，不要修改打包后的 ZIP：

- `CGYRO_Linear_Workbench_Linux.tar.gz`
- `CGYRO_Linear_Workbench_Linux.zip`
- `linear-update.json`
- `SHA256SUMS`
- `dependencies.json`
- `manifest.json`

6. 在旧版客户端点击“设置 → 在线更新 → 检查更新”，核对版本、说明与包哈希；下载校验后点击启用，重启确认。不要用 GitHub 自动生成的 Source code ZIP 替代发布 ZIP。

没有 `--release-url` 时仅生成 `linear-update.template.json`，其中 OWNER/REPOSITORY 是占位符，不可直接发布使用。

用户更新安装在 `CGYRO_WORKBENCH_HOME/updates/versions/<版本>-<哈希>`。`active.json` 保存当前版本和前一版本。启动器一直从原安装启动，使用原 Python 环境，依据该指针加载更新。旧文件不被覆盖，原环境不被 pip 自动改写；需要更高依赖的更新会明确失败，保留当前版本。SHA256 校验保证传输一致性，不是独立发布者签名；发布者信任来自用户选择的 HTTPS 发布源。

回退：在在线更新页点击“回退上一版”，下次启动生效。更新程序无法进入界面时运行 `bash start_linux.sh --original`，从原始安装进入回退页。更新进程异常退出时，原始启动器也会自动返回原始安装。

仅支持稳定语义版本 `major.minor.patch`，通过 GitHub latest Release 查询，不自动安装预发布版。未配置私有仓库凭据；当前发布通道使用公开仓库。更新连接支持 HTTP CONNECT、直连、SOCKS5、SSH 中转，与非线性工具 v0.3.7 保持一致；默认 HTTP 代理为 `http://47.102.120.146:18889`。直连模式沿用系统网络设置，显式代理不会被 NO_PROXY 绕过，证书验证保持开启。
