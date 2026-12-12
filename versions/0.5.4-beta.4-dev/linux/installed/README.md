# MayOS Linux64 硬盘版

硬盘版使用独立的 x86_64 UEFI GPT 布局。Linux 直接挂载 ext4 系统分区作为根目录。BusyBox Live 环境仍可用于试用。硬盘版的 MayOS 桌面在 Xorg 上运行，Firefox ESR 可按需安装，安装后作为独立应用出现在启动台和 Dock。Firefox 与桌面都以普通用户运行。新构建的基础镜像不预装 Firefox。

## 创建和安装

在 Debian 构建机安装 `mmdebstrap`、`libx11-dev`、`grub-efi-amd64-bin`、`mtools`、`dosfstools`、`fdisk`、`e2fsprogs` 和常规 MayOS 编译依赖。请从完整源码目录运行创建命令，以生成与 Live ISO 共用的 MayOS 引导主题。使用独立构建虚拟机运行以下命令。

必应每日壁纸需要 `pkg-config`、`libcurl4-openssl-dev`、`libjpeg62-turbo-dev` 和 `libjson-c-dev`。启动联网后，桌面自动获取当天壁纸，可在「设置 → 个性化」切换背景。

```sh
make linux-installed-desktop
sudo linux/installed/bootstrap-root /path/to/new-root
sudo linux/installed/package-root /path/to/new-root "$(cat VERSION)" \
  build/linux/mayos-desktop-installed /path/to/root.img
gzip -1 /path/to/root.img
sha256sum /path/to/root.img.gz
python3 linux/installed/disk.py create --bundle /path/to/root.img.gz \
  --sha256 <root-bundle-sha256> --output MayOS-Linux64.raw
```

创建时设置 `mayos` 的本地管理密码。QEMU 可用 OVMF 直接启动生成的原始磁盘文件，从串口或 Ctrl+Alt+F2 的虚拟终端登录可执行管理命令。实体机可在另一个 Linux 环境下，使用 `disk.py deploy --image MayOS-Linux64.raw --sha256 <raw-image-sha256> --target /dev/设备 --confirm /dev/设备` 写入新盘。命令要求选择完全空白的整盘、512 字节逻辑扇区和足够的空间。启动方式为 x86_64 UEFI，测试使用关闭 Secure Boot 的 OVMF。硬盘版安装布局需要一块单独的盘。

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
make linux-installed-desktop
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

在构建机安装 `libxft-dev` 后执行 `make linux-files`。硬盘版构建使用
`make linux-installed-desktop linux-installed-apps`，打包脚本会安装构建好的文件管理器。
支持地址栏、目录搜索、查看隐藏文件、新建文件夹、重命名、复制、同文件系统内移动和移入回收站。
通过 Ctrl+L 编辑地址，Ctrl+F 搜索，Ctrl+C/X/V 操作文件。回收站由 Linux 的 GIO 处理。
跨盘移动可先复制，并在核对后将原文件移入回收站。公开硬盘镜像需另行构建并实测。

## 压缩包管理器

安装版构建时使用 `make linux-installed-desktop linux-installed-apps`，其中
压缩包工具需要 `libarchive-dev` 和 `libxext-dev`。启动台可以搜索「压缩包」或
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
单击图标打开或恢复应用，运行指示点跟随窗口状态。截图图标直接开启选区工具。

### PDF 阅读器与时钟

两款应用可从 Linux64 的 MayOS 启动台打开。已安装桌面通过 XDG 文件关联打开本地 PDF。阅读器初次使用需要 `sudo apt install poppler-utils`，以便在保留轻量基础镜像的同时按需启用 PDF 渲染和文字搜索。搜索支持带文字层的 PDF。

时钟包含倒计时、秒表和单次本地闹钟。倒计时和秒表使用单调时钟，调整系统时间时不会跳动。闹钟必须保持时钟窗口运行。

### 画图

从 MayOS 启动台搜索「画图」或「Paint」。截图工具保存 PNG 后，可以通过「画图 → 打开」导入，也可以在文件管理器中选择「打开方式 → MayOS Paint」。支持画笔、文字、裁剪、调整尺寸和撤销上一步，导出为 PNG。

### 文本编辑器

硬盘版从 Dock 或启动台打开本地文本编辑器，文件管理器可用默认应用打开 `text/plain`。MayFS 桌面便笺仍在原工作区中。新编辑器支持查找与全部替换，自动识别 UTF‑8 和带 BOM 的 UTF‑16。打开旧编码文件时可手选 GB18030、Big5、CP932、CP949 或 Windows‑1252，保存时可选择编码。CJK 字体可通过 `sudo apt install fonts-noto-cjk` 补齐。编辑期间将恢复副本写入用户的持久状态目录，意外退出后可用 Recover 打开。正常保存或主动放弃会清理当前会话的恢复副本。

### 应用管理器

从启动台搜索「应用管理器」或「Application Manager」，可安装、检查并安装更新、卸载 Firefox ESR 和 PDF 阅读器的 Poppler 支持。需要当前 MayOS 登录密码和可访问的 Debian 软件源。确认前会显示目标版本和预计下载量，确认后分别显示下载和安装进度。卸载保留用户文件；包只安装在当前 A/B 系统槽。

### 窗口合成与操作

硬盘版保留 Openbox 的窗口管理和快捷键，使用 MayOS 的深色无投影边框及右上角按钮。Picom 用 XRender 合成外部应用窗口，提供圆角和淡入淡出。设置窗口可从右下角拖动调整大小。

当 Linux 可用的物理内存总量低于 192 MiB 时，系统跳过 Picom 和自绘窗口的淡入效果。也可以在用户配置目录中创建 `mayos/disable-window-effects`，下次登录时关闭效果。窗口移动、缩放和 Dock 恢复仍由窗口管理逻辑处理。

### 应用管理与 1080p 验收

安装镜像自带的 Linux64 应用分别登记为 Debian 软件包。应用管理器支持搜索、安装、卸载、检查更新和应用更新。系统自带应用可从本机软件包仓库离线重装。Firefox ESR 与 Poppler 使用 Debian 软件源。发布新版的 MayOS 软件包后，可通过配置的 APT 源检测和安装。不独立运行的组件由系统提供运行代码。检查会查询 GitHub 上发布的 Linux64 镜像，代码升级通过系统更新交付。

卸载应用管理器后，如果要恢复，从 Linux 虚拟控制台登录并执行 `sudo mayos-apps restore manager`。卸载应用只移除软件包文件，个人资料和文档仍保存在用户目录中。

窗口界面的验收分辨率为 1920×1080。应用使用紧凑的标题栏和默认窗口尺寸。
