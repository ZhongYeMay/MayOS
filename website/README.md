# MayOS 官网 · GitHub Pages

## 深色轨道界面 · Linux64 0.5.4 正式版

- 在仓库根目录运行 `python3 -B website/check_site.py`，再用 `python3 -m http.server 8080 --directory website` 预览。八个入口共用 `style.css` 与 `site.js`，所有站内路径兼容 `/MayOS/`。历史说明见下文。
- `index.html` 展示0.5.4 本地候选镜像的 QEMU 硬盘桌面和三张 X11 设置、时钟实测截图（均为 1920×1080）。机身和光轨属于官网视觉设计，不表示已在实体机验证。左右键及 Home / End 切换截图，Enter 查看大图，Esc 关闭。
- `linux64-screenshots.html` 应用图集、`linux64-installed.html` 正式版安装升级、`requirements.html` 硬件实测、`changelog.html` 发布记录、`download.html` 版本下载、`deployment.html` 双内核 0.5.2 正式版部署和 `demos.html` 历史演示均保留原地址和锚点。
- 0.5.4 仅发布独立 Linux64 ISO 和同名 SHA-256 校验文件。不要将 Linux64 离线安装器写入 MayKernel 更新清单。正式下载链接、大小与校验值须与 GitHub 正式版附件一致，历史 Beta 6 和双内核 0.5.2 仍保留原入口。
- Manrope 与 DM Mono 采用本地字体，授权说明见 `fonts/*-OFL.txt`。不需要外部字体服务、前端构建工具或运行时依赖。

## 2026-11-14 · 高级深色 UI 开发预览
- 首页 `#design-preview` 以**静态 HTML/CSS** 显示新视觉标准：黑色/炭灰、细描边、抗视觉杂讯、圆角信息卡、左侧设置导航与悬浮 Dock；自动适配移动屏幕。
- 网站默认深色，但保留原有浅色主题切换与可访问性支持。
- **版本界线：** `0.5.0-pre1-dev` 是 PR #12 中**未发布**的开发版本，概念视觉不能当作实机截图。页面继续保留 `0.4.1-pre2` 的真实 QEMU 历史截图与 ISO/MP4 下载链接。
- 原生系统界面仍以实际 MayKernel QEMU 回归和截图为最终验收依据。网站不声称新版 Linux 双内核或实体机稳定性已验证。

## 2026-11-17 · 新增完整版本更新日志\n- 新增 `changelog.html`：独立的 MayOS 版本历史页面，包含全部已发布正式版、预览版和源码发布，支持搜索、筛选、展开完整发布说明与直达 GitHub Release。\n- `changelog.js` 优先读取公开 GitHub Releases 接口（分页，最多 2000 条），加载失败时使用 `release-history.json` 历史快照，并明确告知可能延迟。\n- `release-history.json` 是结构化只读 JSON（`schema_version: 1`），可作为未来原生系统 Settings > Updates 的数据接入参考；目前不声称 MayKernel 已拥有 HTTPS 或在线更新能力。\n- 正式发布与开发分支严格区分；未发布的开发版单列显示。网页不伪造更新历史或发布附件。\n- 新增网站构建时的更新日志与站内链接完整性校验。\n\n根据 2026-11-07 提供的草图实现网站页面：
- `index.html`：MayOS 字标、双内核介绍、开发进度。
- `download.html`：源码与历史启动包、SHA-256 与复制按钮。
- `demos.html`：历史 MayKernel / Linux 启动录像。\n- `changelog.html`：完整 GitHub Release 版本更新日志。

共享 `style.css` 和 `site.js`，包含移动端布局、可持久化深浅主题、键盘焦点及复制失败提示。所有站内路径使用相对地址，兼容 `/MayOS/` 项目站点。

运行 `python3 website/check_site.py` 检查全部页面；本地预览：`python3 -m http.server 8080`，访问 `/website/`。

部署工作流：`.github/workflows/website-pages.yml`。GitHub Pages Source 使用 GitHub Actions，main 的网站提交触发部署；访问 https://zhongyemay.github.io/MayOS/ 。站点可用性以部署结果为准。

源码快照不含新版 ISO。网站不将设计草图中的 0.0.4、ARM、互联网支持和 UEFI IA32 宣称为已发布能力。历史附件须核实可访问后才能列为下载。
