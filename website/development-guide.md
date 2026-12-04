# MayOS Linux64 开发指导与 AI 交接

## 可以直接发给下一位 AI

> 请接手 GitHub 仓库 ZhongYeMay/MayOS。以 feat/linux64-calculator 的 01f9ee85ba74d166d0669bf08b344d087c42e154 为交接基线，先查看远程后续提交和仓库里的 AGENTS.md。优先开发 Linux64 硬盘版。十项应用和文件管理器、文本编辑器的增强全部纳入范围，分批完成。计算器开发版已完成，先做照片查看器，打通启动台和文件管理器打开真实本地图片的流程。每批完成开发、构建和实际运行验证后汇报并继续下一项。以 Windows 的使用场景为参考，沿用 MayOS 现有界面。保留本地硬盘启动、A/B 升级、现有应用和低内存运行能力。

## 1. 仓库与当前状态

| 项目 | 基线 |
|---|---|
| 仓库 | [ZhongYeMay/MayOS](https://github.com/ZhongYeMay/MayOS) |
| 继续开发的分支 | [feat/linux64-calculator](https://github.com/ZhongYeMay/MayOS/tree/feat/linux64-calculator)，已推送 [01f9ee8](https://github.com/ZhongYeMay/MayOS/commit/01f9ee85ba74d166d0669bf08b344d087c42e154) |
| 低内存硬盘版基线 | [69feb17](https://github.com/ZhongYeMay/MayOS/commit/69feb17b5c9178cd3f506066992dc914c29062d2)，已包含在计算器分支的提交历史中 |
| 源码目录与版本 | `versions/0.5.4-beta.4-dev`，目录名沿用历史命名，内部 `VERSION` 为 `0.5.4-beta.5` |
| 可下载镜像 | [Beta 5 Linux64 硬盘安装 ISO，约 238 MiB](https://github.com/ZhongYeMay/MayOS/releases/download/v0.5.4-beta.5/MayOS-Linux64-Low-Memory-Local-Installer-Preview.4.iso) · [SHA-256 文件](https://github.com/ZhongYeMay/MayOS/releases/download/v0.5.4-beta.5/MayOS-Linux64-Low-Memory-Local-Installer-Preview.4.iso.sha256) |
| ISO SHA-256 | `acc6cc1543801d09c3ad566e3494821a73cae12b14b87009fd3f71a0e5e14b76` |
| 官网 | [下载页](https://zhongyemay.github.io/MayOS/download.html#linux64-low-memory-installed) · [安装指南](https://zhongyemay.github.io/MayOS/linux64-installed.html#low-memory-install) |

**计算器开发版已完成。** 已在独立 X11 环境中实测 MayOS 桌面，验证从启动台启动、Dock 恢复、鼠标按键、键盘和数字小键盘、基本运算、百分比、历史回取和单位换算。公开 ISO 早于计算器提交，计算器的低内存整机验收留待下一镜像批次。

现有应用包含文件管理器、回收站、设置、终端、文本编辑器、任务管理器和按需安装的 Firefox ESR。保留任务管理器、必应壁纸、Dock、启动台、多语言和输入法已有的行为。

新环境可以按下面方式建立分支。已有工作区先检查 `git status --short --branch` 和 `git remote -v`，保护他人的未提交修改。远程如果有后续进度，先核对内容和提交关系，再确定分支基点。

    git clone https://github.com/ZhongYeMay/MayOS.git
    cd MayOS
    git fetch origin feat/linux64-calculator
    git log -5 --oneline origin/feat/linux64-calculator
    git switch -c feat/linux64-photo-viewer origin/feat/linux64-calculator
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

**下一项从照片查看器开始。** 先查清文件管理器当前的文件模型及 Linux 硬盘上真实用户文件的访问方式。打通启动台独立启动和文件管理器双击打开，再接入「打开方式」。使用实际 JPG、PNG、WebP 文件实测，覆盖中文文件名、空格、损坏文件、超大图片和取消打开。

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
    make linux-installed-desktop
    make build/gui.o
    git diff --check

按[硬盘版构建说明](https://github.com/ZhongYeMay/MayOS/blob/01f9ee8/versions/0.5.4-beta.4-dev/linux/installed/README.md)生成未压缩的 1.5 GiB ext4 根镜像。复现现有低内存硬盘版时，按其中的 Linux 7.3.1 路线构建内核并传给 `package-root`。文档中部分 UEFI 描述早于 BIOS 支持，另行核对[当前 ISO 构建器](https://github.com/ZhongYeMay/MayOS/blob/01f9ee8/versions/0.5.4-beta.4-dev/scripts/linux_installed_iso.py)。先确认静态 BusyBox 的实际路径，再构建和校验：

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
- 沿用用户已定的发布规则，小更新走预览版，大更新验收后提高正式版版本号。如果发布了新 ISO，同步官网的下载项、SHA-256 和部署步骤。
- 第一项继续开发的验收点是 **照片查看器从启动台与文件管理器打开真实本地图片**。随后把截图、压缩包、文件关联与已完成的计算器整合为一批验收。
