# MayOS Linux64 开发指导与 AI 交接

## 可以直接发给下一位 AI

> 请接手 GitHub 仓库 ZhongYeMay/MayOS。以 feat/linux64-dock-apps 的 285fa35f0148d15cc82178e5a2671d8bf39525f1 为最新已验证交接基线，先检查远程后续提交、Git 工作区和仓库内的 AGENTS.md（若不存在，明确说明）。优先 Linux64 硬盘版。第一批计算器、照片查看器、截图、压缩包、本地文件与 Dock 已有开发版；先收尾第一批整机 QEMU、低内存及 A/B 回归，再推进第二批 PDF、媒体播放器、画图、时钟和文本编辑器。每批完成源码、真实构建测试、实际运行截图后汇报。新增应用提供 AI 原创黑白图标预览，沿用现有窗口控制图标与 MayOS 设计。保留 Miku 可选主题、硬盘启动、A/B 升级和低内存模式。

## 1. 仓库与当前状态

| 项目 | 基线 |
|---|---|
| 仓库 | [ZhongYeMay/MayOS](https://github.com/ZhongYeMay/MayOS) |
| 继续开发的分支 | [feat/linux64-dock-apps](https://github.com/ZhongYeMay/MayOS/tree/feat/linux64-dock-apps)，已推送 [285fa35](https://github.com/ZhongYeMay/MayOS/commit/285fa35f0148d15cc82178e5a2671d8bf39525f1) |
| 低内存硬盘版基线 | [69feb17](https://github.com/ZhongYeMay/MayOS/commit/69feb17b5c9178cd3f506066992dc914c29062d2)，保留的早期低内存硬盘版基线 |
| 源码目录与版本 | `versions/0.5.4-beta.4-dev`，目录名沿用历史命名，内部 `VERSION` 为 `0.5.4-beta.5` |
| 可下载镜像 | [Beta 5 Linux64 硬盘安装 ISO，约 238 MiB](https://github.com/ZhongYeMay/MayOS/releases/download/v0.5.4-beta.5/MayOS-Linux64-Low-Memory-Local-Installer-Preview.4.iso) · [SHA-256 文件](https://github.com/ZhongYeMay/MayOS/releases/download/v0.5.4-beta.5/MayOS-Linux64-Low-Memory-Local-Installer-Preview.4.iso.sha256) |
| ISO SHA-256 | `acc6cc1543801d09c3ad566e3494821a73cae12b14b87009fd3f71a0e5e14b76` |
| 官网 | [下载页](https://zhongyemay.github.io/MayOS/download.html#linux64-low-memory-installed) · [安装指南](https://zhongyemay.github.io/MayOS/linux64-installed.html#low-memory-install) |

第一批桌面工具及 PDF 阅读器、时钟、画图已随 [Beta 6 硬盘安装 ISO](download.html#linux64-low-memory-installed) 发布。下面保留早期开发记录。

**第一批开发版已接入。** 2026-12-05 开发验收：最新 Dock 分支的桌面、照片、截图、本地文件/Dock 四个执行 Job 均通过；压缩包专项在前序分支通过，本次跳过。已有公开 Beta 5 ISO 早于此批应用改动。 [最新 CI](https://github.com/ZhongYeMay/MayOS/actions/runs/47482278792) · [压缩包专项 CI](https://github.com/ZhongYeMay/MayOS/actions/runs/47478415141) · [真实截图](linux64-screenshots.html#desktop-tools-preview)

**计算器开发版已完成。** 已在独立 X11 环境中实测 MayOS 桌面，验证从启动台启动、Dock 恢复、鼠标按键、键盘和数字小键盘、基本运算、百分比、历史回取和单位换算。公开 ISO 早于计算器提交，计算器的低内存整机验收留待下一镜像批次。

现有应用包含文件管理器、回收站、设置、终端、文本编辑器、任务管理器和按需安装的 Firefox ESR。保留任务管理器、必应壁纸、Dock、启动台、多语言和输入法已有的行为。

新环境可以按下面方式建立分支。已有工作区先检查 `git status --short --branch` 和 `git remote -v`，保护他人的未提交修改。远程如果有后续进度，先核对内容和提交关系，再确定分支基点。

    git clone https://github.com/ZhongYeMay/MayOS.git
    cd MayOS
    git fetch origin feat/linux64-dock-apps
    git log -5 --oneline origin/feat/linux64-dock-apps
    git switch --track origin/feat/linux64-dock-apps
    cd versions/0.5.4-beta.4-dev

## 2. 功能清单与交付顺序

| 批次 | 应用或模块 | 首版验收 |
|---|---|---|
| 已完成开发版 | 计算器 | 启动台、Dock、鼠标、键盘和数字小键盘可操作，历史、百分比与单位换算可用 |
| 第一批 | 照片查看器 | 双击打开 JPG、PNG、WebP，支持缩放、旋转和同目录前后浏览 |
| 第一批 | 截图工具 | 区域或全屏截图，可取消、保存 PNG 或复制到 X11 剪贴板，缩放后的选区坐标正确 |
| 第一批 | 压缩包工具 | 在文件管理器中预览和解压 ZIP、7z、tar.gz，支持创建 ZIP，处理重名和损坏归档 |
| 第一批 | 文件管理器增强 | 文件名搜索、默认应用关联和「打开方式」，双击、右键和启动台入口一致，关联可保存 |
| 第二批 | PDF 阅读器 | 打开本地 PDF，缩放、跳页、文本搜索，采用按需安装 |
| 第二批 | 媒体播放器 | 播放本地 MP3、FLAC、MP4，支持暂停、拖动进度和字幕，采用按需安装 |
| 第二批 | 画图 | 裁剪、缩放、画笔、文字标注和保存，能接收截图工具产生的 PNG |
| 第二批 | 时钟 | 倒计时、秒表和闹钟，验证暂停、恢复以及系统时间变化时的行为 |
| 第二批 | 文本编辑器增强 | 查找替换、编码选择和未保存恢复，验证旧文档、中文日文韩文及主动放弃修改 |
| 第三批 | 磁盘与 USB 工具 | 先完成磁盘和分区查看、占用统计、挂载与弹出，格式化单独设计目标确认流程 |
| 第三批 | 应用管理器 | 图形化显示安装、更新、卸载和结果，先接通现有 Firefox ESR 按需安装，再接入其他可选应用 |

**下一阶段：完成第一批应用的整机集成、低内存与 A/B 验收，再推进 PDF 阅读器等第二批应用。保持 0.5.4-beta.5，不因普通补丁或界面调整提升版本号；未经完整发布验收，不创建新的 tag、Release、ISO 或下载链接。**

## 3. 源码入口与设计要求

- `kernel/gui.c` 包含启动台清单、窗口、焦点菜单、Dock 和鼠标键盘交互。新增应用时一起检查启动、最小化、恢复和关闭。计算器分支的 Linux64 启动台已有五列，应用数超出现有两行空间时补分页或滚动，与键盘导航和搜索一起测试。
- `linux/calculator.c` 和 `linux/calculator.h` 可作为拆分应用逻辑与 UI 的参考。较大的图片、归档和媒体逻辑单独维护。
- `linux/desktop.c` 和 `linux/installed/x11.h` 是 Linux64 桌面与 X11 入口。硬盘版由 `MAYOS_INSTALLED_X11` 区分；改共享代码时检查 MayKernel 和 Live 的现有入口。
- `kernel/fs.c`、`linux/profile_persist.c` 和文件管理器调用处是文件与配置接入的起点。验证真实文件打开、保存和重命名，以及文件被移走时的提示。
- UI 沿用 MayOS 的圆角、右上角窗口按钮、深浅色主题、图标风格和焦点反馈。参考 Windows 的任务流程。检查长译文、高缩放、窄窗口和小分辨率，确保控件可见、可点击且无重叠。已有多语言和输入行为继续有效。
- 应用以普通用户权限运行，用独立参数传递用户文件路径。保存处理重名、权限失败和中途失败。归档时检查路径穿越、符号链接和解压资源上限。
- 保持基础镜像轻量，浏览器、PDF 和媒体播放器允许按需安装。复用 Debian 签名仓库及系统包管理工具。应用的用户数据和配置放在可持久保存的用户目录；已装程序包属于各自 A/B 系统槽。

## 4. 构建与验收

在独立的 Debian 构建环境准备编译工具、Rust、Python、X11 及现有壁纸库（libcurl、libjpeg、json-c）。完整硬盘版还需要 mmdebstrap、GRUB 的 BIOS 和 EFI 模块、xorriso、mtools、squashfs-tools、e2fsprogs、dosfstools、fdisk 和静态 BusyBox。先核对仓库说明、现有构建脚本和磁盘空间。

    # 以下命令在 versions/0.5.4-beta.4-dev 下运行
    make linux-installed-desktop linux-installed-apps
    make build/gui.o
    git diff --check

按[硬盘版构建说明](https://github.com/ZhongYeMay/MayOS/blob/285fa35/versions/0.5.4-beta.4-dev/linux/installed/README.md)生成未压缩的 1.5 GiB ext4 根镜像。复现现有低内存硬盘版时，按其中的 Linux 7.3.1 路线构建内核并传给 `package-root`。文档中部分 UEFI 描述早于 BIOS 支持，另行核对[当前 ISO 构建器](https://github.com/ZhongYeMay/MayOS/blob/285fa35/versions/0.5.4-beta.4-dev/scripts/linux_installed_iso.py)。先确认静态 BusyBox 的实际路径，再构建和校验：

    python3 scripts/linux_installed_iso.py \
      --root-image /path/to/root.img \
      --busybox /usr/bin/busybox \
      --output MayOS-Linux64-Local-Installer.iso
    sha256sum -c MayOS-Linux64-Local-Installer.iso.sha256

GRUB 模块目录不同时使用 `--grub-efi-modules` 和 `--grub-bios-modules`。在隔离 VM 内使用空白虚拟盘测试写入。可先分配 512 MiB RAM 和至少 5 GiB 空白硬盘进行安装，等安装程序显示完成和读回校验成功后关机、断开 ISO，再调低内存从硬盘开机。

| 环节 | 验收 |
|---|---|
| 应用与桌面 | 在运行的 MayOS 内检查正常操作、错误输入、取消、鼠标键盘、窗口和 Dock，记录真实测试用例与截图 |
| 256 MiB | QEMU UEFI 从本地盘进入桌面，检查任务管理器和新增应用 |
| 128 MiB | QEMU 传统 BIOS 从本地盘进入桌面，检查任务管理器和新增轻量应用。额外虚拟设备可能影响低内存 UEFI 启动 |
| 64 MiB | QEMU 传统 BIOS 文本登录，检查独立 `/home`、重启持久化、有线 DHCP 和 DNS 及 A/B 状态，允许省略 GUI |
| A/B 升级 | 备份测试盘后验证备用槽写入、试启动、确认与回退，核对用户数据。只执行过状态查询时按状态查询记录 |
| 官网与发布 | 核对 GitHub Release 实际下载文件的 SHA-256、官网链接和截图。下载页保留预览版与正式版区分 |

低内存结论限定在实际验证过的 QEMU 配置。VMware、实体机、低于 64 MiB 和重型应用在 128 MiB 的表现分别实测后再报告。性能结论附内存或响应数据。

## 5. 交付与版本

- 按可用里程碑交付，走完代码、构建、测试与修复。阶段汇报包含分支和提交、实际测试结果、截图或录屏，以及尚未验证的范围。
- 采用低频版本策略，普通修改、补丁及自动检查保持 0.5.4-beta.5；只有重要里程碑验收后才考虑升级。发布新 ISO 前必须完成门禁；已核验的新发行产物才同步下载项、SHA-256 和部署步骤。
- 下一阶段：完成第一批应用的整机集成、低内存与 A/B 验收，再推进 PDF 阅读器等第二批应用。保持 0.5.4-beta.5，不因普通补丁或界面调整提升版本号；未经完整发布验收，不创建新的 tag、Release、ISO 或下载链接。
