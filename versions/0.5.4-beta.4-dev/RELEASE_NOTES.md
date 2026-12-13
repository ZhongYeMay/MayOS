# MayOS 0.5.4 · Linux64 离线安装正式版

仅提供 **Linux x86_64 单内核** 离线安装 ISO 及 SHA-256 校验文件，不包含 MayKernel、双内核介质或跨内核升级包。

- 顶栏跟随当前窗口，提供应用快捷操作；全屏保留可操作的顶栏，隐藏 Dock，按 F11 退出。
- 统一系统应用标题栏，更新 Dock 和本地文件管理器。播放器支持本地视频、音乐和字幕，解码器按需安装。
- 系统设置改为分组导航，新增真实时间、时区、12/24 小时制以及支持设备的显示更改预览。15 秒内不确认会自动恢复。

## 安装与升级

1. 下载 ISO 和同名的 `.iso.sha256` 文件，在同一目录运行 `sha256sum -c MayOS-0.5.4-Linux64-Offline-Installer-x86_64.iso.sha256`。
2. 请先备份数据。建议先在虚拟机测试，使用独立空白磁盘（建议至少 5 GiB）和 512 MiB 或更多内存安装。安装器不是双系统分区工具。
3. 已验证 Linux64 Beta 6 的离线 A/B 升级。使用 ISO 的升级菜单，试启动新版后执行 `sudo mayos-linux-update confirm` 确认；不确认就重启会回退到原槽。**不支持从旧双内核系统直接升级。**
4. Firefox ESR、mpv 解码器均不预装。有网络时可按需执行 `sudo mayos-install-firefox`、`sudo mayos-install-player`。PDF 渲染需 `poppler-utils`。切换系统槽后可能需要重新安装可选软件。

## 验证范围

QEMU 离线安装、64 MiB BIOS 命令行启动、128 MiB BIOS 桌面、256 MiB UEFI 桌面、Beta 6 升级回退和确认后重启均已验证。64 MiB 模式的正常关机仍有限制。精简内核侧重虚拟机和基础有线网络，未承诺实体机 Wi-Fi、音频、硬件加速或睡眠唤醒兼容性。
