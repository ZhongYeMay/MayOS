# MayOS Linux64 硬件兼容预览版 5 · 基础盘和驱动盘

本预览版使用 0.5.4 的安装器、桌面和硬盘布局，内核为 `6.12.121+deb13-amd64`。它与精简版、0.6.0 Beta 和原硬件预览版 4 相互独立，不支持原地升级。标识为 `hardware-v1`、`hardware-preview=5`、`driver-base=1`，不能只凭版本号选择驱动盘。

## 安装

**仅用虚拟机中新建的空白磁盘。安装程序会重写目标整盘的分区表。** 不要传入宿主物理盘、已有系统盘或有数据的虚拟盘。推荐 x86_64、OVMF/UEFI、关闭 Secure Boot、6 GiB 以上虚拟硬盘、512 字节逻辑扇区；沿用 4163 MiB 最小布局。

1. 从 `MayOS-Linux64-Hardware-Preview-5-Base.iso` 启动，选图形或控制台安装，并设置本机管理员密码。安装后弹出基础盘，从虚拟硬盘启动。
2. 可先试用系统、查看“设置 → 硬件兼容性”。无线网卡、独立显卡和部分声卡还没有可用的可选驱动，不代表设备不存在。
3. 在虚拟机的 CD/DVD 光驱中插入 `MayOS-Linux64-Hardware-Preview-5-Drivers.iso`。不要从此盘启动，也不要把它复制成普通文件后当作光驱使用。这个 ISO 不含启动引导、自动运行脚本或安装程序。
4. 点击“发现驱动光盘”提示，或手动打开“设置 → 硬件兼容性 → 驱动光盘 → 重新检测”。先点“校验光盘”，校验成功后再选“安装驱动包”，输入安装时设置的本机 `mayos` 管理员密码，确认本次安装。不要将密码放进命令行或发给别人。
5. 安装时不要弹出光盘或关闭虚拟机。中断后重新插入同一张正确的驱动盘，重新校验并确认。完成后弹出驱动盘并重启。驱动已写入系统槽，不需永久挂盘。设置页会显示安装状态；在“网络”页可查看 Wi-Fi 或 IP 信息。

光盘弹出后，确认框和已校验状态应自动失效。若虚拟光驱没有及时报告变化，点“重新检测”，确认装入的是配套驱动光盘后再校验。已完成安装时，弹出光盘不会卸载驱动。

如果只有驱动 ISO，没有上述配套基础系统，就不能安装。没有无线适配器的普通虚拟机不会因为安装了驱动而凭空获得网卡或无线热点。不要用此盘给其他 Linux 发行版、硬件预览 4 或精简版安装驱动。

## 内容与限制

- 基础盘保留内核、initramfs、3789 个可加载模块、启动与存储控制器、VirtIO、光驱、文件系统、基础图形、常用有线网卡及 Realtek 有线固件。仍有 NetworkManager、Wi-Fi 设置和 IP 信息。
- 驱动盘提供 441 个原始压缩内核模块（无线 149、GPU 7、音频 285）和 1432 个固件文件。文件来自七个锁定的 Debian 二进制包，详见盘内 `SOURCES.TSV` 和 `LICENSES/`。这不是全硬件适配，也不包含 NVIDIA 专有驱动。
- 本次基础 ISO 为 355,205,120 字节（338.75 MiB），比旧完整 ISO 的 502,517,760 字节少 29.3%。驱动盘是独立的原始文件拼接，322,895,872 字节（307.94 MiB）。两盘都下载共 678,100,992 字节（646.69 MiB），比原单盘多 34.9%。不要把基础盘缩减误写成总下载量缩减。
- 预览版使用原软件包清单、模块索引与指定占位链接。安装助手只允许读本地光驱，不从盘内加载路径或运行程序。匹配依据为系统预置的整盘、索引和各文件 SHA-256 及版本、架构、内核检查，不是独立数字签名。信任的起点是来自可信来源的匹配基础盘；须先用另行确认的校验值核对基础盘。
- 只读检查不触发安装。安装需要单独授权，整盘复验后写入系统盘私有暂存目录，全部文件校验完成后原子切换。不能随机替换文件、运行第三方驱动脚本、自行重建模块索引，或在这个预览版上进行发行版升级、内核更新、软件包修复、卸载驱动包等操作。软件包数据库保留原组件记录，不代表可选文件已经可用。
- 仅供隔离虚拟环境验证。实际无线射频、实体网卡和显卡、外网、Secure Boot、实体机器音频与睡眠等没有因此得到保证。请勿把个人网络名、密码或管理员凭据写入测试反馈。

## 独立重建非启动驱动盘

在版本目录运行（Debian 13 amd64、Python 3.11+、`dpkg-deb`）。用 Debian 签名仓库取得 `linux/installed/hardware/driver-inputs.json` 指定的七项确切版本，按该文件的 `file` 命名放在一个目录中。构建器先验证每个包的字节数和 SHA-256，再按顺序读取包内的普通文件；不执行维护脚本，不向宿主机安装包。

```sh
python3 scripts/linux_driver_disc.py --inputs /path/to/verified-debs \
  --output MayOS-Linux64-Hardware-Preview-5-Drivers.iso
sha256sum -c MayOS-Linux64-Hardware-Preview-5-Drivers.iso.sha256
```

期望 SHA-256：`8c816c28dfc98a3de7392e653907493a9168cc334be438d35398e8aea026ebe4`。文件名、时区和构建日期不影响驱动 ISO 内容。单独生成的 `.iso.json` 供构建审计，不能复制到现有系统中替换受信清单。再分发前还须核对所有许可及对应源码要求，尤其是 GPL 内核模块。驱动盘本身不包含完整内核源码。

## 私有配套构建

基础盘需要完整、未修改且授权使用的预览 4 原始 ISO，SHA-256 `517468602a84ccb95d6d68e9a6cf504f62ea15b90ee8b066eb8722021478d97e`。不可用任意系统分区、已启动的用户根镜像或可选驱动盘替代。准备普通用户构建环境、至少 6 GiB 额外空间、`e2fsprogs`、`zerofree`、`squashfs-tools`、`xorriso` 及原有 Linux64 桌面编译依赖（GCC、Rust、X11、XRandR 等）。

```sh
make linux-installed-desktop
python3 scripts/linux_driver_pair.py \
  --source-iso /path/to/MayOS-Linux64-Hardware-Preview-4.iso \
  --inputs /path/to/verified-debs --output-dir /path/to/new-output
(cd /path/to/new-output && sha256sum -c *.iso.sha256)
```

构建只处理临时普通文件，不需要 sudo、真实磁盘或宿主机挂载。会检查原 ISO 和根摘要、保留模块对依赖的完整覆盖、逐项内容、占位链接、权限、空间、BIOS/UEFI 引导条目和实际基础盘中压缩根镜像的解压回读。基础盘涉及新 ext4 元数据和启动介质信息，重建的基础盘不保证逐字节一致；`pair.json` 记录每次匹配结果。仅驱动盘要求固定字节输出。

```sh
python3 scripts/test_linux_driver_pair.py
python3 scripts/test_linux_driver_disc.py
python3 scripts/test_linux_hardware.py
python3 scripts/test_linux_wifi.py
python3 scripts/test_linux_installer_gui.py
```

原生界面隔离测试参见 `linux/test_driver_disc.py`。测试专用桌面不可打包。不要把受限基础 ISO、根镜像、凭据或本机快照作为本项目的公开发布附件。
