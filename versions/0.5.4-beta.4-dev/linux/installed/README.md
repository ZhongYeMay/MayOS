# MayOS Linux64 硬盘版

硬盘版使用独立的 x86_64 UEFI GPT 布局。Linux 直接挂载 ext4 系统分区作为根目录。BusyBox Live 环境仍可用于试用。硬盘版的 MayOS 桌面在 Xorg 上运行，Firefox ESR 可按需安装，安装后作为独立应用出现在启动台和 Dock。Firefox 与桌面都以普通用户运行。新构建的基础镜像不预装 Firefox。

## 创建和安装

在 Debian 构建机安装 `mmdebstrap`、`libx11-dev`、`libxrandr-dev`、`libxext-dev`、`libxft-dev`、`grub-efi-amd64-bin`、`mtools`、`dosfstools`、`fdisk`、`e2fsprogs` 和常规 MayOS 编译依赖。请从完整源码目录运行创建命令，以生成与 Live ISO 共用的 MayOS 引导主题。使用独立构建虚拟机运行以下命令。

必应每日壁纸需要 `pkg-config`、`libcurl4-openssl-dev`、`libjpeg62-turbo-dev` 和 `libjson-c-dev`。启动联网后，桌面自动获取当天壁纸，可在「设置 → 桌面外观」切换背景。

```sh
make linux-installed-desktop linux-files
sudo linux/installed/bootstrap-root /path/to/new-root
sudo linux/installed/package-root /path/to/new-root "$(cat VERSION)" \
  build/linux/mayos-desktop-installed /path/to/root.img
gzip -1 /path/to/root.img
sha256sum /path/to/root.img.gz
python3 linux/installed/disk.py create --bundle /path/to/root.img.gz \
  --sha256 <root-bundle-sha256> --output MayOS-Linux64.raw
```

创建时设置 `mayos` 的本地管理密码。QEMU 可用 OVMF 直接启动生成的原始磁盘文件，从串口或 Ctrl+Alt+F2 的虚拟终端登录可执行管理命令。实体机可在另一个 Linux 环境下，使用 `disk.py deploy --image MayOS-Linux64.raw --sha256 <raw-image-sha256> --target /dev/设备 --confirm /dev/设备` 写入新盘。命令要求选择完全空白的整盘、512 字节逻辑扇区和足够的空间。启动方式为 x86_64 UEFI，测试使用关闭 Secure Boot 的 OVMF。硬盘版安装布局需要一块单独的盘。

## 系统设置

从启动台或 Dock 打开设置。侧栏按设备、个性化和系统分组，可以用方向键切换；按 `/` 输入英文或拼音关键词（例如 `display`、`bizhi`），按回车打开。用 Tab 依次聚焦选项，空格或回车操作，Esc 返回侧栏。语言选择需应用后生效。

- 「通用」区分临时会话和已启用的本地配置；重命名设备只用于当前会话。
- 「桌面外观」支持浅色和深色、强调色、背景和高对比度。还原外观需确认，不会改变缩放和指针。自定义光标在「鼠标指针」中预览和应用。
- 「网络」只显示本机接口状态，不测试外网；地址默认收起。「声音」只在检测到可调节的混音器时提供音量控件。

## 安装 Firefox

从已安装的 MayOS Linux64 登录虚拟终端或串口，下载 GitHub 上的安装脚本。

```sh
curl -fLo install-firefox https://raw.githubusercontent.com/ZhongYeMay/MayOS/feat/linux64-system-firefox/versions/0.5.4-beta.4-dev/linux/installed/install-firefox
sudo sh ./install-firefox
```

脚本通过 APT 安装 Debian 签名仓库中的 Firefox ESR，临时下载使用独立的用户数据分区，安装完成后自动清理。安装成功后可从启动台或 Dock 打开 Firefox，右键点击 Dock 图标可恢复、最小化或关闭窗口。每个系统槽的应用包各自独立，切换到未安装 Firefox 的槽后可以重新运行脚本。浏览器配置继续保存在共用的 `/home` 中。

## 从 ISO 原地升级

启动较新的 Linux64 ISO，在 GRUB 里选择 **Upgrade installed MayOS Linux64**。输入系统硬盘名称，核对两边的版本和备用槽，再按提示输入 `UPGRADE sda`（将 `sda` 换成屏幕显示的硬盘名）。安装器检查已有的 MayOS A/B 分区布局，只向备用槽写入系统镜像，并在读回校验成功后安排一次试启动。共用的 `/home` 分区继续使用。

完成后按 Enter 关机，拔掉 ISO，从硬盘启动。进入新版后运行 `sudo mayos-linux-update confirm` 确认。试启动未确认就重启时，系统会回到原先确认的槽。若要重新尝试，先在原系统运行 `sudo mayos-linux-update discard`。同版本及较旧的 ISO 会被拒绝。按需安装的 Firefox 程序包属于各自系统槽，Firefox 配置留在共用的 `/home`。

## 原地升级

```sh
sudo mayos-linux-update status
sudo mayos-linux-update stage --bundle /path/to/new-root.img.gz --sha256 <release-sha256>
sudo reboot
sudo mayos-linux-update confirm
```

在试启动的系统内确认才会切换默认槽。不确认时，下一次启动回到旧槽。若要清除未确认的试用状态，从旧槽启动并运行 `sudo mayos-linux-update discard`。升级写入并校验备用系统分区，用户数据位于独立的 `/home` 分区。暂存要求可信发布页提供的 SHA-256。

## 使用原版 Live 体系的 Linux 7.3.1

硬盘版可使用从旧 Live 配置扩展出的 Linux 7.3.1。该配置包含 systemd
所需的 cgroup、Firefox 沙箱的用户命名空间和 seccomp，以及内建的 ext4、
常见磁盘控制器和有线网卡驱动。当前网络配置由 systemd-networkd 自动获取
DHCP 并接收 IPv6 路由公告，由 systemd-resolved 提供 DNS。

在 Debian 构建机安装 `build-essential`、`bc`、`bison`、`flex`、
`libelf-dev`、`libssl-dev`、`cpio`、`xz-utils` 和 Python 3.12 或更新版，
再用以下步骤构建。使用新目录创建根文件系统，以免保留 Debian 内核包。

```sh
python3 scripts/linux_installed_kernel.py
make linux-installed-desktop linux-files
sudo env MAYOS_KERNEL=mayos linux/installed/bootstrap-root /path/to/new-root
sudo linux/installed/package-root /path/to/new-root "$(cat VERSION)" \
  build/linux/mayos-desktop-installed /path/to/root.img \
  build/linux-installed/bzImage
```

`root.img` 可交给下文的离线安装 ISO 构建器。Firefox 仍通过
`sudo mayos-install-firefox` 按需安装。

## 构建离线安装 ISO

先用上面的打包步骤生成未压缩的 `root.img`。安装构建依赖
`grub-efi-amd64-bin`、`grub-common`、`xorriso`、`mtools`、
`squashfs-tools`、`e2fsprogs` 及 GRUB 主题所需字体，然后运行：

```sh
python3 scripts/linux_installed_iso.py --root-image /path/to/root.img \
  --busybox /path/to/static-x86_64-busybox \
  --output MayOS-Linux64-No-Firefox.iso
```

ISO 面向 x86_64 UEFI（关闭 Secure Boot），内含离线安装程序和 Linux64
系统。安装程序只接受完全空白的整块目标磁盘，要求 512 字节逻辑扇区和至少
4.1 GiB 容量。QEMU 可使用 OVMF，从光驱启动 ISO 并挂载另一块空白虚拟硬盘。
输入磁盘路径，再输入安装确认和自设的本地管理员密码。安装完成后移除 ISO，
从目标硬盘启动。浏览器可在启动后按需安装。

## 低内存 Live 预览

低内存镜像使用相同的 Linux 内核和 MayOS 桌面代码，通过传统 BIOS 启动。使用 BusyBox 和 framebuffer 桌面。镜像在 RAM 里运行，不挂载硬盘，也不提供硬盘安装或原地升级。QEMU 使用 64 MiB 时进入文本终端，128 MiB 和 256 MiB 时进入图形桌面。

```sh
make build/linux/mayos-desktop-low-memory
python3 scripts/linux_low_memory_iso.py --kernel build/linux-installed/bzImage \
  --busybox /path/to/static-x86_64-busybox \
  --desktop build/linux/mayos-desktop-low-memory \
  --output MayOS-Linux64-Low-Memory-Live-Preview.iso
```

构建需要静态 C 运行库、现有 Linux64 构建依赖，以及 `grub-pc-bin`、`grub-common` 和 `xorriso`。测试虚拟机使用 BIOS 固件。

## 照片查看器（开发分支，可选组件）

在 Debian 构建环境准备 `libx11-dev`、`libxext-dev`、`libpng-dev`、`libjpeg62-turbo-dev`、`libwebp-dev` 与 pkg-config 后，在版本源码目录执行：

```sh
make linux-photo-viewer
./build/linux/mayos-photos /path/to/image.png
```

在隔离的硬盘版测试环境中，可将与该桌面构建配套的二进制安装到 `/usr/bin/mayos-photos`，并确保已安装相应的运行时库。启动台只在普通用户且该程序可执行时显示「照片」。首次点击启动空白窗口，再次点击尝试恢复已存在的 X11 窗口。打开窗口后可通过 Dock 恢复、最小化或关闭。开发分支使用 AI 生成的应用图标。

查看器支持 JPG、PNG、静态 WebP、同目录浏览、缩放与旋转。按 Ctrl+O 打开路径栏，Ctrl+V 可粘贴本地路径，放大后可拖动照片。当前单文件输入和解码后的 RGBA 缓冲分别限制为 16 MiB；损坏图片保留之前成功加载的图像。目录浏览遇到无法解码的文件时会保留原图并提示错误。

## Miku 个性化主题（开发版）

在「设置 → 个性化 → 桌面」中选择 Miku 主题色，或选择 Miku 壁纸（同时启用主题色）。原黑白主题、Bing 和其他背景仍可选。深色主色取自参考图 #88CED1；浅色强调色使用 #28676C 以保证文字可读性。

推荐本地壁纸：ema（えま）《初音ミク壁紙（1920x1080）》
https://piapro.jp/t/8xsb 。作者允许非商业转载、裁剪和缩放，商用需另行联系。角色版权归 Crypton Future Media, INC.；非官方主题。原图请通过作品页面下载，不要将预览图放大冒充高清原图。本仓库不内置该第三方图片。

Linux64 硬盘版用户可在安装 Pillow 的普通用户环境中，从版本源码目录运行：

```sh
python3 linux/import_miku_wallpaper.py /path/to/miku-wallpaper.jpg
```

导入要求原图为 16:9、至少 1920×1080，支持 JPEG、PNG、静态 WebP。原始文件保留在用户持久化配置目录，桌面复用既有 1280×720 逻辑缓冲；尚未实现原生 1080p/4K 壁纸渲染。切换至其他背景后重新选 Miku 可刷新导入图。缺失或无效缓存使用纯色回退，Bing 下载不覆盖该本地壁纸。

## 截图工具（开发版）

在版本源码目录安装 libx11-dev、libpng-dev 和 pkg-config，执行 `make linux-screenshot`。
独立程序可使用 `build/linux/mayos-screenshot [OUTPUT.png]`；无参数时在用户主目录生成
`MayOS-Screenshot-日期-时间-进程号.png`。工具栏支持选择区域、全屏、复制 PNG、保存和取消。也可按 F 选择全屏，R 重选区域，C 复制，Enter 保存，Esc 取消。剪贴板复制需要 `xclip`，安装版的根文件系统包含此工具。
保存使用独占创建和 0600 权限，拒绝覆盖及符号链接目标。

在隔离硬盘版测试机中，将该构建的程序安装到 `/usr/bin/mayos-screenshot`（可执行、普通用户运行）。
新桌面启动台会在可执行文件存在时显示截图应用；桌面获得焦点时 Print 键可启动截图。
启动台关闭并重绘后才启动捕获。保存时可通过命令行指定目标路径；桌面启动默认使用用户主目录。

## Linux64 本地图片文件关联

构建硬盘版前执行 `make linux-installed-desktop linux-installed-apps`，将照片查看器、截图工具构建在桌面二进制所在目录。package-root 检测到可执行程序时将其安装到 /usr/bin；照片查看器同时注册 org.mayos.Photos.desktop 和 MayOS 会话专用的 /etc/xdg/mayos-mimeapps.list。通过 xdg-open 打开实际 Linux 本地 JPEG（.jpg/.jpeg）、PNG、WebP 文件时默认启动照片查看器。用户自己的 mimeapps.list 可覆盖该默认值，不改变其他 MIME 类型的关联。

安装版的「文件」从 Dock 或启动台进入 Linux 目录。双击通过 XDG 文件关联打开；也可用工具栏或右键菜单直接交给照片或压缩包管理器。桌面 Notes 和 MayFS 工作区数据仍由现有的工作区工具访问。

## 本地文件管理器

硬盘版基础镜像安装文泉驿微米黑（`fonts-wqy-microhei`），原生文件、压缩包、照片和截图应用
按缺失字形使用已安装的 Noto Sans CJK 或微米黑，不替换系统默认字体。
在构建机安装 `libxft-dev` 后执行 `make linux-files`。硬盘版构建使用
`make linux-installed-desktop linux-installed-apps`。打包必须包含 `mayos-files`；
启动台、Dock、桌面菜单和 XDG 目录关联使用原生文件管理器，不再回落到旧的简易窗口。
「前往」菜单可在当前 Files 窗口打开文档、桌面和回收站。回收站仅展示当前用户
的本地 XDG Trash/files，可复制内容到其他目录；不删除回收元数据，不涉及其他挂载盘。
编辑器和桌面 Notes.txt 仍保留 MayFS 工作区数据。Live 和 MayKernel 继续使用内置窗口。
支持地址栏、目录搜索、查看隐藏文件、新建文件夹、重命名、复制、同文件系统内移动和移入回收站。
Page Up / Page Down 会带着选中项翻页；滚轮或窗口缩小使选中项离开视野时会清除选择。
通过 Ctrl+L 编辑地址，Ctrl+F 搜索，Ctrl+C/X/V 操作文件。回收站由 Linux 的 GIO 处理。
跨盘移动可先复制，并在核对后将原文件移入回收站。公开硬盘镜像需另行构建并实测。

## 压缩包管理器

安装版构建时使用 `make linux-installed-desktop linux-installed-apps`，其中
压缩包工具需要 `libarchive-dev`、`libxext-dev` 和 `libxft-dev`。启动台可以搜索「压缩包」或
`archive`。在路径栏输入本地 ZIP、7z、tar 或 tar.gz 文件可预览内容，解压时填写
一个尚不存在的目标目录。创建 ZIP 页支持将一个本地文件打包，命令行可传入多个文件。

    mayos-archive --list /home/mayos/example.7z
    mayos-archive --extract /home/mayos/example.tar.gz /home/mayos/example
    mayos-archive --zip /home/mayos/new.zip /home/mayos/a.txt /home/mayos/b.txt

安装版在 MayOS X11 会话中注册相应 MIME 类型；系统文件关联允许通过
`xdg-open` 调用。解压拒绝归档中的链接、越界路径和特殊文件，无覆盖写入，
并限制条目数及总解压大小。MayOS 内置文件管理器的本地路径集成属于后续工作。

## Dock 常驻应用

硬盘版启动后，Dock 显示文件、设置、终端、文本编辑器、任务管理器和计算器。
随镜像安装的照片、截图和压缩包工具也会常驻，Firefox ESR 安装后自动出现。
PDF 阅读器、时钟、画图和媒体播放器只在有窗口时显示，同一应用的多个窗口共用一个图标。
未运行的固定应用不显示标记；系统应用在前台时高亮并显示亮点，后台显示灰点，最小化后显示短横线。
单击图标可打开、聚焦或恢复，右键可最小化或关闭窗口。截图图标直接开启选区工具。
回收站是文件管理器中的位置，不重复显示运行标记。Firefox 仍沿用原有的指示点和窗口操作。

在具备所有常驻工具、时钟和媒体播放器的隔离测试机上，以普通用户执行以下回归。
测试需要 Openbox、Xvfb、xdotool、xprop 和 Python Pillow，Firefox ESR 已安装时也会验证其窗口身份。

```sh
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' \
  /usr/bin/python3 -B linux/ci_dock.py build/ci-dock
```

## 焦点应用菜单

左上角的应用名随前台窗口切换，点桌面空白处则回到桌面菜单。点应用名可直接操作
当前窗口，例如在文件管理器中新建文件夹、在照片中旋转图片，或在时钟中切换到秒表。
文件管理器另有「前往」菜单。Firefox 保留自己的工具栏，桌面只提供窗口操作。
窗口挡住菜单栏时，把指针移到屏幕左上方的顶边即可暂时展开，不改变最大化尺寸。

菜单打开后，左右键切换菜单，上下键选择可用项，回车执行，Esc 或单击外部收起。
打开菜单不会让应用失焦；焦点切到其他窗口，旧菜单即收起。同一应用的多个窗口
仍共用 Dock 图标，但操作只发给当前窗口。暂不可用的命令置灰，弹出模态对话框时
要先处理对话框。关闭窗口会走应用原有的保存确认流程。

沿用上面的隔离测试环境，另需 `xwininfo`。以下测试覆盖同应用双窗口、键盘导航、
最小化与还原、文件操作、照片缩放与旋转、时钟切换，并保留 1920×1080 原始截图。

```sh
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' \
  /usr/bin/python3 -B linux/test_focus_menu.py build/ci-focus
```

### PDF 阅读器与时钟

两款应用可从 Linux64 的 MayOS 启动台打开。已安装桌面通过 XDG 文件关联打开本地 PDF。阅读器初次使用需要 `sudo apt install poppler-utils`，以便在保留轻量基础镜像的同时按需启用 PDF 渲染和文字搜索。搜索支持带文字层的 PDF。

时钟包含倒计时、秒表和单次本地闹钟。倒计时和秒表使用单调时钟，调整系统时间时不会跳动。闹钟必须保持时钟窗口运行。

### 画图

从 MayOS 启动台搜索「画图」或「Paint」。截图工具保存 PNG 后，可以通过「画图 → 打开」导入，也可以在文件管理器中选择「打开方式 → MayOS Paint」。支持画笔、文字、裁剪、调整尺寸和撤销上一步，导出为 PNG。

### 媒体播放器

Linux64 硬盘版用现有的 Python/Tk 桌面组件提供播放器界面，解码后端不预装。
首次使用，在已联网的 MayOS 硬盘版按 Ctrl+Alt+F2 登录 Linux 控制台并执行
`sudo mayos-install-player`，安装 Debian 仓库的 mpv（不附带推荐包）。
安装仅作用于当前系统槽；切换到未安装的槽后可再运行一次。播放本地文件不需联网。

- 启动台搜索「播放器」或 `player`，用 Ctrl+O 选择本地 MP3、FLAC、MP4。
  也能在「文件」中双击，或用「打开方式 → Media Player」。用户自己的默认程序优先。
- 按空格播放/暂停，左右键前后跳 10 秒，拖动进度条定位。打开视频后通过
  `Subtitles…` 选择本地 SRT、VTT、ASS 或 SSA，用 CC 切换显示。
- 若用户自备有权使用的 `~/Videos/Bad Apple!!.mp4`，启动时会出现 `Local demo`
  快捷入口。镜像不附带、不下载第三方视频或音乐。

开发测试使用 FFmpeg 现场合成音频和黑白短片，音频送到空输出，不代替实体声卡测试。
安装 `ffmpeg mpv python3-tk python3-pil xvfb xauth fonts-dejavu-core` 后运行：

```sh
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' \
  /usr/bin/python3 -B linux/apps/test_player.py build/ci-player
```

测试启动台、文件关联和全屏截图时，另需 `openbox xdotool x11-utils xdg-utils shared-mime-info desktop-file-utils`
及桌面构建依赖。仅在隔离的测试机上安装测试程序，桌面测试用普通用户运行：

```sh
make linux-installed-desktop linux-files
sudo install -d /usr/lib/mayos/apps
sudo install -m 0755 linux/apps/mayos_{paint,player}.py /usr/lib/mayos/apps/
sudo install -m 0644 linux/apps/mayos_{ui,media}.py assets/linux-icons.png /usr/lib/mayos/apps/
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' \
  timeout 60 bash linux/ci_player.sh build/ci-player/desktop
```

### 应用内容密度

文件、照片、压缩包与截图按更紧凑的布局显示；PDF、画图、时钟、播放器共用约 90%
的内容字号和间距。调整的是控件与列表的布局，不改全局 DPI、标题栏、Dock、图像像素、
媒体源分辨率或 Firefox。截图工具始终按原像素保存选区。
安装版设置、计算器、终端、编辑器和 Explorer 使用更紧凑的客户端文字和行距。
任务管理器仅在安装版启用紧凑设备及进程列表，点击与键盘选择共用同一行距。
Live 和 MayKernel 继续使用原来的排版。

### 窗口和原生文件入口回归

硬盘版系统应用在 1920×1080 下统一使用 36 像素高的标题栏。窗口外框大小和桌面缩放不变，省下的高度留给内容。
最小化、最大化/还原和关闭按钮沿用原有图标，每个按钮的可点击区域约为 33×33 像素。双击标题栏可切换最大化；
Firefox 继续由原来的浏览器和窗口管理器控制。在上述隔离测试机上验证完整窗口流程：

```sh
make linux-installed-desktop linux-installed-apps
sudo install -m 0755 build/linux/mayos-files /usr/bin/
sudo install -m 0755 linux/apps/mayos_{clock,pdf}.py /usr/lib/mayos/apps/
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' \
  /usr/bin/python3 -B linux/test_window_chrome.py build/ci-windows
```

脚本使用临时主目录，覆盖启动台、前往菜单、回收站复制、XDG 目录关联、同类多窗口及内部窗口。
Firefox 检查只用同类名的测试窗口，不启动浏览器或访问网络。
在同一个 1920×1080 的隔离测试环境中，分别用 `linux/test_compact_apps.py`、
`linux/test_files_navigation.py` 和 `linux/test_files_cjk.py` 替换上述测试文件名，
可验证内置应用输入、翻页和窄窗口、长中日文件名。最后一项需要已安装上述 CJK 字体。

### 全屏与窗口切换

硬盘版的文件、照片、归档、时钟、画图、PDF、播放器以及设置、终端、编辑器、任务管理器、
计算器支持「窗口 → 进入全屏」或 F11，再次使用同一菜单或按 F11 退出。全屏时隐藏 Dock，
顶部状态栏常驻，保留当前应用菜单和右侧快捷面板。应用内容从状态栏下沿开始，延伸至屏幕最底一行；
1920×1080 默认缩放下，状态栏高 48 像素，应用可用区域为 1920×1032。退出后恢复原位置和大小。
普通最大化仍保留标题栏和顶部菜单的唤出行为。Firefox 继续自行处理 F11，不修改配置和浏览器装饰；
桌面仅在硬盘版 Openbox 的全屏外框内为顶栏预留空间，不改变全局工作区。

MayOS 发起的切换在支持 X Shape 1.1 的单屏桌面（最大 4096×2400）上使用约 280 毫秒的双向过渡。
过渡层不获取焦点或接收输入，临时画面仅驻留在 X 服务器内。高对比度模式、启动桌面前设置
`MAYOS_REDUCE_MOTION=1` 或不满足特效条件时直接切换，不影响全屏操作。

在上述隔离环境中运行以下测试，检查菜单和键盘入口、全屏顶栏两侧入口、首行工具栏的真实文件操作、底边命中、
焦点、最大化/还原和嵌入应用。测试使用临时主目录，不依赖录屏或固定帧率。

```sh
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' \
  /usr/bin/python3 -B linux/test_fullscreen.py build/ci-fullscreen
```

### 安装版显示设置的确认与回退

“设置 → 显示”和桌面“视图 → 恢复自动缩放”都先预览 15 秒。按 Esc、切换到其他应用或让倒计时结束会恢复原设置；回车默认恢复。只有点击“保留更改”，或用 Tab / 方向键选中该按钮再确认，才会接受新设置。缩放只在确认后写入已启用的个人配置。换到较小的屏幕时，可能裁掉桌面的 100% 设置会自动回到安全比例。

输出分辨率仅对支持 RandR 1.3 及以上的单屏 X11 会话开放。安装版编译时使用 `pkg-config` 检测 `libxrandr-dev`，运行时需 `libxrandr2`。不提供任意数值或自行添加模式，只在服务器已列出、符合尺寸要求且能完整显示确认框的模式间切换。多屏、旋转、平移、变换、固定输出和未链接 RandR 的构建不提供切换按钮。分辨率仅对本次图形会话生效，不改启动配置。独立进程在桌面挂起、崩溃或未确认时尝试恢复原模式；如果设备断开，或其他程序已改动显示布局，不会强行覆盖。以上针对安装版 X11，未改变 Live KMS 设置流程。

回归测试需要 `xvfb xauth openbox xdotool x11-utils x11-xserver-utils python3-pil`。下列两个分辨率**仅供临时 Xvfb 测试**，不要在实际桌面执行内部的 `xrandr` 命令。所有截图均取自 1920×1080 的原始帧。若只需测试缩放，可使用单模式的隔离 Xvfb 并省略 `--test-xvfb-randr`。

```bash
make linux-installed-desktop linux-files
xvfb-run -a -s '-noreset -screen 0 1920x1080x24 -nolisten tcp' bash -eu -c '
  xrandr --newmode 1280x720 74.50 1280 1344 1472 1664 720 723 728 748 -hsync +vsync
  xrandr --addmode screen 1280x720
  /usr/bin/python3 -B linux/test_display_trial.py build/ci-display --test-xvfb-randr
'
```
