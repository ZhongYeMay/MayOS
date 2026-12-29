# MayOS 原生应用窗口规范 · 参考：软件包安装器

以后新建或改造 **MayOS 自带 Linux64 应用**，以「软件包安装器」的窗口和组件为基准。渐进迁移，不对 Firefox 或外部程序内部套主题，不模仿其他桌面系统的品牌控件。

## 外观基线

- 保留 MayOS 的左侧应用图标和标题、右侧最小化／最大化／关闭、36 px 标题条、底部缩放握柄。复用原生遮罩图标，焦点归窗口管理器；不用置顶浮层替代窗口。双击标题可最大化，还原保留位置和尺寸。
- 所有壁纸均使用同一经典界面：暖灰窗口 #d4d0c8、白色内容、黑色文字、深蓝 #0a246a 选中及白色选中文字、方角双边凸钮。无障碍高对比仍保持相同控件结构，黑底白字并使用黄色焦点/选中。图片和视频内容不重着色。
- 标准字号：21 px 一级标题、16 px 区域标题、13 px 正文、12 px 说明。面板内距 16 px、相邻项间距 8 px。正文、链接、反馈和可操作文字的测试门槛是 4.5:1；可编辑边界的门槛是 3:1。不只用颜色传达结果。
- 信息顺序为标题、输入、反馈、主要动作。条件不满足时，主要按钮和快捷键都不能触发动作；不预选或记忆安装位置。文件选择和安装位置选择是不同的确认环节。
- 宽窗保留右侧列表；低于 770 px 时使用「已安装应用／返回安装器」，避免硬压两列。安装器初始 866×546，最小 558×476。其他应用按内容测算最小尺寸，不盲目套用。
- 先保障 Tab、Shift+Tab、Enter/Space 与 Esc。取消对话框还给原控件焦点，不当作同意。后台校验读取不阻塞窗口重绘。正在写入时禁止重复提交。长名称按实际字宽省略，详情保留原文；长路径可复制。

## 组件

- linux/apps/mayos_ui.py 负责窗口壳、图标、WM_CLASS 和系统菜单。先用 setup 建立窗口，再显式启用 linux/apps/mayos_widgets.py 中的 NativeStyle(root)；原有应用不自动套上新主题。
- 复用 panel、label、entry、button、listing、checkbox、scrollbar。主要操作用 button(..., primary=True)，反馈状态用 skin.paint(widget, fg="error") 等语义颜色；NameLabel 只裁剪画面，不改数据。
- Sheet 是窗口管理器识别的 transient 对话框。可在创建时指定 dismiss 之后还给哪个控件；调用 present(focus_widget) 后由它管理键盘焦点、Esc 关闭和取消。
- 已安装 X11 桌面通过 _MAYOS_NATIVE_APPEARANCE 发布版本、历史深色字段、高对比 3 个 CARDINAL。属性缺失或未知版本时仍用经典普通配色；历史明暗字段不再切换界面。属性只用于展示，不用于权限、签名、安装状态、路径或命令。不改整个桌面 Tk 缩放与第三方应用。
- 校验文件或查询慢设备放到工作线程；主线程只改控件。丢弃过期检查，切换包或目录后撤销之前的安装确认。重要动作不用仅靠 hover 反馈。

## 验证与边界

从私有版本源码目录运行后端检查：tests/test_portable.py、tests/test_deb_preview.py、tests/test_portable_mime.py。重建 linux-installed-desktop 与 linux-files；X11_CFLAGS 需像 R3 一样指向私有 build/apps 和 build/linux/mayos-files（见交付说明）。分别用干净的 1920×1080 Xvfb 运行 tests/test_portable_ui.py 和 tests/test_portable_window.py，不使用真实账号或实体盘。测试会临时生成自编良性 ELF 和临时签名密钥；不要把测试前缀、密钥或签名样本装入产物。

R3 边界继续有效：只为已签名的 Linux .mayapp 提供安装和可选桌面快捷方式，每次明确选位置；.deb 仅预览未经验证的控制清单，不安装、不运行脚本，不提供虚假的可选位置。生产公钥默认不配置。此变更是私有源码与证据，不是已发布 ISO 或正式版本升级。
