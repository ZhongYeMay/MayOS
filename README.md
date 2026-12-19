# MayOS

> 实验性桌面操作系统 · MayKernel x86_64 / Linux x86_64 · BIOS / UEFI x64

MayOS 是一个不断迭代的系统开发项目。最新版源码提供自研 x86_64 64 位 MayKernel 桌面、Linux x86_64 用户态图形桌面、BusyBox 救援终端，以及共享的文件管理器、设置、终端与编辑器。

## 最新正式版 · MayOS v0.5.4（Linux64）

[离线安装 ISO 与 SHA-256 校验文件](https://github.com/ZhongYeMay/MayOS/releases/tag/v0.5.4) · [安装与离线升级指南](https://zhongyemay.github.io/MayOS/linux64-installed.html#low-memory-install)

- 正式镜像仅包含 Linux x86_64 单内核，支持全新安装及从 Linux64 Beta 6 离线升级；不支持直接升级旧双内核系统。
- [HP5 可选驱动光盘](https://zhongyemay.github.io/MayOS/download.html#driver-disc) 仅供已安装且内核版本匹配的 Hardware Preview 5 使用，不适用于 0.5.4 正式版。

## 历史双内核正式版 · MayOS v0.5.2

[下载已发布的正式双内核 + MayOS Live + 安装器 ISO](https://github.com/ZhongYeMay/MayOS/releases/tag/v0.5.2) · [官网部署指南](https://zhongyemay.github.io/MayOS/deployment.html)

- 自研 **MayKernel64 0.5.2**；独立的 **MayOS Live 0.5.2** 使用 RAM-only 会话，不向物理磁盘写入。
- **Linux64** 使用 Linux 7.3.1，并从 MayOS 0.5.2 源码构建桌面。
- 图形 / 串口 **安装器安装的版本就是 0.5.2**；安装后内核与 Live、普通 MayKernel 的 ELF SHA-256 完全一致。
- BIOS/UEFI 启动、Live 不写盘、空白盘安装、冷启动等 **8 项 QEMU 验收通过**。尚未验证所有实体电脑/USB 引导兼容性，禁止在有重要数据的硬盘上进行安装实验。
- 官方发行源码：[`versions/0.5.2/`](versions/0.5.2/README.md)，各历史版本仍独立保留。Mission Center 真正移植尚未完成。

## 各版本独立源码目录

GitHub 默认分支将每个版本的源码放在根目录下的 [`versions/`](versions/README.md) 中，**不再把多个版本集中存放在 `MayOS_0.3.0-pre1` 目录**：

- [已发布 `0.5.2` 正式版源码](versions/0.5.2/README.md)
- [较旧的独立 `0.5.0-pre2-dev` 开发快照](versions/0.5.0-pre2-dev/README.md)
- [已发布 `0.5.0-pre2` 源码](versions/0.5.0-pre2/README.md)
- [已发布 `0.5.0-pre1` 源码](versions/0.5.0-pre1/README.md)
- [其他历史版本与校验清单](versions/catalog.json)

`MayOS_0.3.0-pre1` 仅是指向当前开发版的 **Git 符号链接**，供尚未迁移的构建脚本使用，并非真实源码文件夹；历史版本不通过此入口访问。所有正式版本源代码根据对应 Git 标签原始树对象保留。

## 代码和网站

- [当前项目源码与构建说明](MayOS_0.3.0-pre1/README.md)
- [GitHub 当前源码 ZIP](https://github.com/ZhongYeMay/MayOS/archive/refs/heads/main.zip)
- [新版网站源码与部署说明](website/README.md)
- [GitHub Pages 网页版本（以部署成功为准）](https://zhongyemay.github.io/MayOS/)
- [原 MayOS 站点](https://mayos-official.business-tea-9633.chatgpt.site/)
- [版本说明](MayOS_0.3.0-pre1/RELEASE_NOTES.md)
- [测试记录](MayOS_0.3.0-pre1/docs/validation.md)
- [许可与第三方组件](MayOS_0.3.0-pre1/docs/third-party/dual-boot.md)
- [GitHub Releases](https://github.com/ZhongYeMay/MayOS/releases)

## 发行状态

最新正式版及下载入口见文首。正式版标签表示此版本已发布，**不代表物理电脑已完成日用化认证**。后面的阶段性开发记录保留为历史，不应被视为最新版本说明。

## 2026-11-14 日用化第一阶段（开发分支）

- [阶段一工作清单与验收标准](MayOS_0.3.0-pre1/docs/phase1-daily-use-baseline.md)。
- [PR #12：阶段一构建与启动回归](https://github.com/ZhongYeMay/MayOS/pull/12)。已通过自研 64 位内核构建、BIOS 基础回归与 OVMF UEFI 实测；多次启动和长时稳定性尚须核验。
- 这些是 **开发分支上的 CI 验证**，不是新的正式 ISO Release，也不代表可在实体机日用。
- 不修改当前用户界面风格，先完善内核启动、存储保护和异常诊断。

## 2026-11-01 开发快照（未打包成新的正式镜像）

- 采用 Ubuntu 风格的深紫灰窗口、橙色强调色及扁平化界面，降低卡通感。
- Linux 会话调用真实 Fastfetch ELF 读取系统信息；自研 MayKernel 不声称能运行 Linux 可执行文件。
- Linux fbdev 为常见 XRGB8888 布局增加快速逐行拷贝，在其他像素布局下保留转换路径。
- 新增独立官网源码、静态站点检查和 GitHub Pages 部署尝试。

**请区分源码和发布镜像：**上述改动已经进入仓库 `main`，但尚未生成、实测并发布新的匹配 ISO / 视频 / 校验清单。此前 `0.3.0-pre1` 发布包是旧构建，不能据此断言它含这些修改。GitHub Releases 中的旧版本与自动上传失败记录亦须单独核对。

MayOS 的 Linux 桌面文件目前存储在进程 RAM 中，关机后不会保留。当前自研 MayKernel 源码为真正的 x86_64 64 位内核；旧版 Release 不保证包含这一实现。UEFI x64 是固件/引导架构，本身不代表支持 Secure Boot。

仓库早期 16 位 MayOS 0.1 / 0.2 的源文件已从最新工作树删除，但 Git 历史和历史 Release 尚未改写；这不影响当前源码。

MayOS Team 2023 - 2026.  
This version of MayOS is for test use only.
