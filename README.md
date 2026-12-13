# Lumen · 私人光影库

Windows 本地影音管理软件，配套 Android 局域网客户端：真实文件扫描与播放、电影/整部电视剧/VR 电影/其他目录、插件刮削、安全整理、完整候选随机队列、个人评分与统计、女演员墙、可解释推荐和新片发现。无需云账号。

最新测试预发布 Lumen 0.4.43 Preview 1 PC 转码默认优先使用 GPU，支持调整速度和游戏期间自动暂停。[版本说明](docs/releases/0.4.43.md) · [Windows 安装包](https://github.com/sleeper-lfy/my-jellyfin/releases/download/v0.4.43-preview.1/Lumen-Setup-x64.exe) · [Android APK](https://github.com/sleeper-lfy/my-jellyfin/releases/download/v0.4.43-preview.1/Lumen-android-debug.apk)。

采用 PySide6 + libmpv GPU 播放内核 + SQLite，提供 Qt Multimedia 兼容播放模式。所有页面读取本地真实数据，空库不伪造影片、评分或观影记录。优先站点插件为用户指定的 TVmaze。

## 软件界面

截图使用 **Lumen 0.4.26** 发布源码和独立示例资料库。PC 界面在 Linux 上用 Qt 绘制，Android 界面在 Robolectric 原生图形环境中绘制。点击图片可查看原尺寸。

### PC

[![Lumen PC 首页，展示我的媒体、继续观看与最新电影](docs/screenshots/0.4.26/pc-home.png)](docs/screenshots/0.4.26/pc-home.png)

| 电影媒体库 | 影片详情 |
| --- | --- |
| [![PC 电影媒体库海报墙和工具栏](docs/screenshots/0.4.26/pc-library.png)](docs/screenshots/0.4.26/pc-library.png) | [![PC 影片详情、续播、收藏和个人评分](docs/screenshots/0.4.26/pc-detail.png)](docs/screenshots/0.4.26/pc-detail.png) |

[影片发现](docs/screenshots/0.4.26/pc-discovery.png) · [下载入库分类](docs/screenshots/0.4.26/pc-download-category.png) · [自定义媒体库说明](docs/media-libraries.md)

### Android

| 首页 | 媒体库 | 发现 |
| --- | --- | --- |
| [![Android 首页的继续观看和最近入库](docs/screenshots/0.4.26/android-home.png)](docs/screenshots/0.4.26/android-home.png) | [![Android 媒体库分类标签、排序与海报网格](docs/screenshots/0.4.26/android-library.png)](docs/screenshots/0.4.26/android-library.png) | [![Android 发现页的搜索、筛选和影片网格](docs/screenshots/0.4.26/android-discovery.png)](docs/screenshots/0.4.26/android-discovery.png) |
| **影片详情** | **我的** | **媒体库筛选** |
| [![Android 影片详情、续播和收藏想看评分](docs/screenshots/0.4.26/android-detail.png)](docs/screenshots/0.4.26/android-detail.png) | [![Android 我的页面和个人影片数量](docs/screenshots/0.4.26/android-mine.png)](docs/screenshots/0.4.26/android-mine.png) | [![Android 媒体库的观看状态和标签筛选](docs/screenshots/0.4.26/android-filters.png)](docs/screenshots/0.4.26/android-filters.png) |

[横屏播放器](docs/screenshots/0.4.26/android-player.png) · [Android 使用说明](docs/android.md) · [UI 设计说明](docs/ui-design.md)

### 0.4.9 播放中评分，喜欢即收藏

PC 和手机播放器直接评分、喜欢／收藏、确认不喜欢；喜欢就是收藏，不再分成两个按钮。普通播放、全屏与 VR 均可使用，保存不打断视频。[更新说明](docs/releases/0.4.9.md) · [PC 播放截图](docs/screenshots/player-personal-pc.png) · [安卓播放截图](docs/screenshots/player-personal-android.png) · [VR 控件截图](docs/screenshots/player-personal-android-vr.png)。

### 0.4.10 导航、头像与响应性修复

标签和演员结果支持返回实际来源页面；为我推荐、影片发现提升为一级入口。详情封面可点击缩放查看，新增独立演员头像插件匹配。目录与筛选读取、播放记录保存和大图解码移到后台，并自动记录界面卡顿堆栈。[操作与日志位置](docs/navigation-portraits-and-responsiveness.md) · [放大封面截图](docs/screenshots/ui-cover-fullscreen.png)。0.4.10 同时修复了 Windows 筛选窗口后台对象释放后的异常。[0.4.10 版本说明](docs/releases/0.4.10.md)

### 0.4.11 透明字幕、在线发现与 Fans 视频

字幕取消应用添加的黑底；发现支持按名称、标签筛选已发现资料，也能通过插件在线搜索，并按名称、年份、来源评分或时间升降序排列。Fans 视频按总目录下的作者文件夹归组，可手动合并同作者的多个目录，保留文件、进度与书签。[使用说明](docs/discovery-and-fans.md) · [发现页截图](docs/screenshots/discovery-search-pc.png) · [Fans 作者墙](docs/screenshots/fans-library-pc.png) · [作者详情](docs/screenshots/fans-author-pc.png)。这些功能随 0.4.11 发布。截图来自实际 Qt 程序与独立示例资料库。[0.4.11 版本说明](docs/releases/0.4.11.md)

### 0.4.7 基础功能补全

新增两端排序、三态观看筛选、手动标记、按季选集、倍速、连播开关、可编辑队列和全屏剧照。PC 增加多选批量操作、仅移出媒体库与校验后目录重定位；Android 增加共享智能片单及返回列表保留位置。封面个人操作去掉圆形背景。[更新说明](docs/releases/0.4.7.md) · [设计对照核查](docs/basic-feature-audit.md) · [按季选集截图](docs/screenshots/catalog-season-pc.png) · [队列编辑截图](docs/screenshots/catalog-queue-pc.png)。

### 0.4.5 VR 与手机遥控更新

修复 VR 大幅抬头接近或越过 90° 时左右旋转；手机播放页增加上一 / 下个视频按钮，蓝牙切换同步生效，支持 VR 多文件、相邻作品与随机队列。[播放说明](docs/android-vr.md)。

手机新增控制 Windows 关机：PC 设置 → 局域网 / Android 中允许手机关机后，在手机电脑遥控页确认；倒计时 15 秒，两端均可取消，使用正常关机，不强制结束程序。[0.4.5 更新说明](docs/releases/0.4.5.md)。

保留导入、全屏、书签与内存优化、Android GitHub 更新、VR 灵敏度 / 平滑 / 反转、目录监控、播放诊断、字幕调节、截图书签、手机播放遥控和后台队列。[媒体工具](docs/media-tools.md) · [稳定性修复与截图](docs/pc-stability-and-updates.md)。

### 0.4.6 PC 更新

电视剧改为按文件夹归集，缺少季集编号也可导入；修复任务与诊断窗口的大报告卡顿和点击剧照时的预览闪烁，并新增 PC GitHub 更新检测、后台下载及空闲时自动安装。入口、截图与验证范围见 [本轮 PC 修复](docs/pc-maintenance.md)。这批修改已包含在 0.4.6 Release；target / Actions 保留同一产物。历史 0.4.5 不包含这些更改。

## 下载

当前测试预发布为 [Lumen 0.4.43 Preview 1 · Windows + Android](https://github.com/sleeper-lfy/my-jellyfin/releases/tag/v0.4.43-preview.1)。

- Windows 10/11 x64 使用 [Lumen-Setup-x64.exe](https://github.com/sleeper-lfy/my-jellyfin/releases/download/v0.4.43-preview.1/Lumen-Setup-x64.exe)。
- Android 安装包沿用原签名，支持 Android 8.0+ 的 ARM 与 ARM64 设备，versionCode 为 63。[Lumen-android-debug.apk](https://github.com/sleeper-lfy/my-jellyfin/releases/download/v0.4.43-preview.1/Lumen-android-debug.apk)
- 发布页附带 SHA-256、Windows 安装验收和 Android 签名验证记录。

Windows 1266 项自动测试及安装、启动和卸载验收通过。Android 360 项自动测试、lint、签名和对齐检查通过。两个公开安装包均已重新下载并核对 SHA-256。[发布验证](https://github.com/sleeper-lfy/my-jellyfin/actions/runs/48992454746)

两端可从 GitHub 检查更新，并可在更新页单独配置 HTTP 或 SOCKS5 代理。使用旧版更新器的用户可从上述发布页手动安装一次。

下载资源的默认目录、HTTP 下载后自动入库及外部磁力工具设置见 [下载与影视入库](docs/downloads.md)。

## Windows 安装与启动

需要把当前源码重新打成 EXE 时，见 [一键打包文档](docs/one-click-exe.md)：准备好工具后，双击项目根目录 `Build-PC.cmd`，自动测试、构建和验证安装包。

提供 [EXE 安装包构建与下载说明](docs/windows-installer.md)。[0.4.11 安装包](target/README.md)已通过 Windows 构建与安装验证并保存到 target / Actions；以下为源码启动方式。

需要 Windows 10/11 x64、Python 3.12。源码运行需将 FFmpeg / FFprobe 加入 PATH（可用 Winget 或官方渠道安装）；打包版启动时若未检测到 FFmpeg，会引导配置本机目录或联网自动下载一次（SHA-256 锁定的官方 essentials 构建），也可在 设置 → 通用 随时修改。保持包签名/校验验证。

```powershell
cd my-jellyfin
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip install --no-deps -e .
.venv\Scripts\python -m lumen
```

也可运行 `scripts/start-windows.ps1`。默认数据目录 `%LOCALAPPDATA%\Lumen`；`--data-dir D:\MyLumenData` 可自定义。`LUMEN_DATA_DIR` 环境变量也可覆盖。相同目录使用单实例锁。

Windows 0.4.23 安装版可在 **设置 → 启动与后台** 启用开机自启动和独立静默启动开关。关闭主窗口回到托盘，已开启的 LAN 和目录监控继续工作；双击托盘重新打开，右键“退出 Lumen”完全退出。[操作与内存验证说明](docs/desktop-standby.md)。

已支持[编号影片 / VR 自动入库](docs/automatic-import.md)：目录监控接入识别、完整详情和整理，按目录保存规则，异常集中确认并支持重启恢复。

提供[影片管理与播放工具](docs/practical-tools.md)：编号来源与备用、缺失资料修复、VR目录预设、整理命名模板、版本对比、NFO导出和两端续播首页。

界面已按[导航与菜单层级](docs/navigation-and-layout.md)重新组织：PC 常驻分组侧栏与统一媒体管理，Android 四个底部主入口和想看清单；影片操作、列表多选和全局设置分别明确作用范围，并修复窄屏、大字体和短窗口下的多处裁切。手机可查看电脑任务，确认与重试仍在电脑完成。

## 手机 VR 手柄

在播放器的「蓝牙 / 手柄映射」里选择「VR 单键 / 双键 / 完整手柄」，按提示录入实际按键。预设只在 VR 播放中生效。切回完整手柄可继续使用原有映射，也可把「VR 快捷菜单」单独绑定到一个键。

| 操作 | 单键 | 双键 |
|---|---|---|
| 打开快捷菜单 | 单击 | 单击副键 |
| 播放或暂停 | 双击 | 单击主键 |
| 确认菜单项 | 单击 | 单击主键 |
| 退出菜单 | 长按 | 副键 |
| 播放中回正视角 | 长按 | 长按 |
| 添加书签 | 在菜单中选择 | 双击副键 |

菜单在当前视角打开。左右转头约 10 度切换选项，转回中心停止切换。没有陀螺仪或关闭跟踪时菜单自动轮选。选择进度后，转头瞄准时间点并停留 1.5 秒跳转，单击收起。书签需要媒体库内可定位进度的视频。打开「手柄输入诊断」可以查看按键、设备编号、摇杆轴值和组合映射。

## 手机 4K 副本

在 PC 电影或 VR 电影列表中打开「更多 → 8K 转手机 4K 副本」。默认检查当前列表，多选时只处理选中的影片。可选择空间充足的磁盘目录，副本和断点片段保存在其下的 `.lumen-mobile-4k` 目录。已完成的视频会跳过，原片不改动。合并时建议预留至少两倍成品大小的空间。

- 支持长边至少 7000 像素的视频。使用 FFmpeg 生成最高 3840×2160 的 H.264 30 fps 副本，保持比例，第一条音轨转 AAC 双声道，不保留内嵌字幕。PC 继续播放原片，手机更新后重新打开影片会优先使用副本。
- 「转码设置」默认快速、GPU 优先，依次尝试 NVIDIA NVENC、Intel Quick Sync、AMD AMF，首段均不可用时自动使用 CPU。也可指定编码器，并选择低占用、均衡或快速。已完成首段的视频沿用原编码器和速度，避免拼接异常。
- 默认在 Windows 报告全屏游戏或演示时暂停。窗口化或无边框游戏可添加进程名（如 game.exe，多个用逗号分隔），进程退出且全屏状态解除约 10 秒后自动恢复。
- 任务中心可暂停、继续或停止。每 10 秒视频保存一个断点，暂停或退出时未完成的片段需重做。重新启动 PC 客户端后，在同一菜单点「继续上次队列」。播放和手动任务会让转码暂时让出资源。
- 手柄映射中点「双击」，按一次按钮、扳机或推动一次摇杆录入。播放时在 300 毫秒内同向推两次，中间回中，或连按两次同一按钮。只有已绑定双击的输入需要等待判断单击。

## PC 文件整理与后台任务

电影和 VR 电影按「扫描根目录 / 第一位女演员 / 番号 / 视频」整理。未匹配到扫描目录时，程序会从导入路径末尾去掉与当前影片匹配的番号和演员目录。可在批量预览中点「指定根目录…」为本次所有影片选择同一目标，点「恢复自动」重新匹配。请核对右侧目标路径后再确认。移动完成后只清理原路径上的空目录，保留扫描根目录及含其他文件的目录。

女演员和番号目录预览使用媒体库记录生成视频路径。已登记的目标冲突会在预览中跳过，磁盘上的其他文件和字幕在确认后检查。视频大小或修改时间与扫描记录不一致时先刷新目录再预览。任务中心可暂停和继续选中的后台任务，暂停在安全检查点生效。长时间无响应提示表示任务尚未到达下一检查点，大文件校验或离线盘也可能造成这种情况。

## 浏览、时间轴与接力播放

- PC 媒体库按住 Ctrl 点击海报进入多选，按住 Shift 连选，Esc 退出。Android 可双指缩放调整列数，横竖屏分别记忆，长按海报可加入手机队列。
- PC 悬停播放进度条、手机拖动进度条可预览对应画面。手机优先显示附近的书签截图。按需抽帧需要电脑端可用的 FFmpeg。
- 同一目录下的同名 CD1、CD2 等分片可在详情中查看合计时长、大小和观看进度。在「媒体管理」打开「文件与路径体检报告」可检查缺片、文件缺失和资料问题。体检只生成报告。
- 整理后打开「任务中心」，选择已完成的文件移动任务，进入「查看详情」并选择「撤销本次整理」。原位置被占用、文件已变化或旧任务缺少原目录记录时无法撤销。共用图片的副本会保留。
- 接力播放需要手机已连接电脑的局域网服务，电脑已开启手机遥控。播放媒体库视频时在手机播放器设置中选「接力到电脑」，电脑确认后手机暂停。从手机遥控页选「转到本机继续播放」，电脑会先暂停，手机从同一分片的对应位置开始播放。若手机加载失败，可在电脑继续播放。

## 实际使用

**目录扫描** 默认使用内置扫描。Windows 用户可运行 Everything，确认媒体目录已被索引，再在「设置 → 通用 / 数据安全 → 目录扫描方式」选择 Everything，指定 [官方命令行工具 ES.exe](https://www.voidtools.com/downloads/#cli)。目录导入、监控、手动刷新和单部作品重扫将向索引查询视频路径。文件状态和配套 NFO 仍从磁盘核实。查询失败或没有有效结果时自动回退。索引仅覆盖部分文件时可能漏项，可切回内置扫描补查。删除缺失记录前仍会检查实际目录。

**任务中心** 支持组合筛选类别与状态。暂停后台队列时，手动保存海报、缩略图、当前帧和本地演员头像仍可执行。这些操作按顺序保存，不占用后台并发名额。

1. 在 Windows 上，将视频或文件夹拖到侧栏分类、首页媒体库卡片或当前媒体库。确认面板会显示目标库，默认「保留原位置」。要把影片连同字幕、海报一起搬进库，选「移动整个文件夹」，核对源路径和目标路径，再点「移动文件夹并导入」。一次可拖入多项。也可点「添加媒体」手动指定刮削器和整理目录。[拖入范围与示例](docs/automatic-import.md#拖入视频和文件夹)

   入库时先读取 NFO 和海报，时长与缺失缩略图在后台补充。退出扫描会保留已完成记录，再次扫描会跳过未变化的文件。分批巡检会报告缺集、恢复改名文件、导入新增季集。详情页「扫描本地文件变化」可重扫单部作品。电视剧推荐使用 `剧名.S01E01.mkv` 或 `剧名/Season 1/01 标题.mp4`，无法识别季集时会记录原因。

2. 点击卡片在主窗口查看详情，点击标签或演员直接筛选媒体库。海报／缩略图可切换，卡片显示来源评分、个人评分和喜欢状态。播放器左右按钮及键盘方向键每次快进／回退 10 秒，空格暂停／继续；齿轮设置可选内嵌字幕和音轨；自动读取同名外挂 SRT/ASS/SSA/VTT，也可手选。字幕转换保留文本和时间，不承诺完整 ASS 特效渲染。
3. 设置 → 第三方插件 → 安装 `plugins/tvmaze`，检查声明的域名后启用。关键词搜索或粘贴 TVmaze 详情页，确认候选再入库；影片来源按钮可打开浏览器。
4. 设置 → 导入规则，可指定分区自动刮削插件和整理目标。**保存带目标的规则需要确认，之后自动匹配（编号或标题、年份、类型唯一匹配）成功才会移动原文件。** 未匹配/多候选进入任务列表；也可在详情中手动整理并查看文件计划。导入对话框中可按次覆盖这些设置。
5. 全局搜索或组合筛选后创建随机队列。全部匹配对象等概率洗牌，不局限当前显示页；整部电视剧算一个对象。上一/下一作品与剧内下一集分开，队列结束停止，重启可继续。
6. 电影/电视剧可评 1–10 分、收藏、想看或不感兴趣。电影和 VR 电影的未知演员性别默认按女性展示，已明确的男性资料不变；电视剧保留原值。均分排除未评分、同作品多版本只计一次。
7. Windows「影片发现」页支持刷新插件数据、按来源或分类筛选，程序运行时才会定期刷新。将鼠标移到海报上，点击「下载…」即可选择资源、媒体库和保存位置。勾选「记住此类型的默认媒体库」后，只有一条资源的影片可以直接点击「下载到」开始。直链下载完成后自动入库。磁力下载由外部下载器完成，再回到影片卡片点「检查并入库」。[下载与影视入库](docs/downloads.md)
8. 统计页展示实际观看时间、严格超过 600 秒的有效播放、日周月年趋势、偏好和年报。暂停、缓冲与跳转不增加观看时间。

## 可选按需番号刮削

设置 → **按需刮削引擎** 可下载并启用 Javinizer-Go，在电影 / VR 电影详情或导入时按番号查询。组件任务结束后退出，无需常驻服务；支持来源回退、代理、缓存、取消和超时，图片失败不影响已获取的资料。[安装与资源占用说明](docs/javinizer-go.md)。

## PC 影片发现（0.4.44 Preview 1）

- 先浏览已缓存的海报墙。「新发布」按上映或首播日期排序，「高分」按来源评分排序。「为我推荐」利用收藏、观看、演员和标签偏好挑选未入库作品。可勾选「隐藏已入库」，重启后保留。
- 想浏览站点榜单时，点「安装 / 更新站点来源…」，更新并启用 [Internet Archive 1.2.0](plugins/internet-archive/README.md)。用「直达栏目」打开榜单，也可选择带「栏目」标记的来源，然后选栏目和在线分类，点「浏览栏目」。可不填关键词，也可组合名称、标签等来源支持的条件。普通「搜索站点」与本地分类筛选仍各自独立。
- 单击海报在右侧预览，支持收藏、想看、播放本地影片，点击演员或标签可继续筛选。「完整详情」保留原有操作。「选择来源补全资料…」按媒体类型记住上次选择，启用 Javinizer-Go 后可按番号确认匹配。仅浏览列表不会触发批量详情补全。
- 栏目结果默认保留站点顺序。PC 手动刷新和定期刷新按需加载封面，匹配本地文件时保留已有资料。开发新来源请参考[分页协议及示例](docs/plugin-search.md)。

## 第三方插件使用与排查

在「设置 → 第三方插件」安装来源，核对域名权限后启用。已安装的来源可通过「站点访问设置…」调整请求模式。遇到 403 或登录提示时，先查看[站点访问说明](docs/site-access.md)。

开发站点插件请先看[类别与标签搜索指南](docs/plugin-search.md)，其中包含可交给 Agent 的任务模板、示例代码和验收清单。类别通过分类刷新获取，在线搜索支持名称、标签和两者组合，具体取决于来源声明。

按用途查看[编号影片来源](docs/numbered-providers.md)、[演员头像](docs/actor-portraits.md)、[本地 JavSP](docs/javsp.md)或[插件开发与字段示例](docs/plugin-development.md)。

## 内置影视刮削

PC 在 **设置 → 影视刮削** 填入自己的 TMDB **API 读取访问令牌**，勾选启用并保存。详情页的“刮削”支持中文、原文片名和 TMDB 详情链接，可获得片名、年份、简介、类型、演员、海报、横图和来源评分。动画电影选择电影库，连载动画选择电视剧库。可在每个媒体库设为首选或备用来源，用于后续自动入库，也可在资料修复中选择 TMDB。[获取令牌](https://www.themoviedb.org/settings/api)

## 从 Jellyfin 接手本地媒体库

导入原有文件夹即可读取同名 NFO、本地海报、影片资料及季集；已入库目录再次导入可补读 NFO。原视频和 NFO 保留，不要求重新联网刮削。详情见 [Jellyfin 迁移说明](docs/jellyfin-migration.md)。

## Android 局域网客户端

已增加原生 Android 客户端（Android 8.0+）。在电脑端设置 → 局域网 / Android 中启用服务，手机填写电脑局域网地址与访问密钥，即可浏览媒体、播放视频并同步观看记录；手机端已有女演员墙（点击演员进入其影片筛选）与年份范围、评分下限、多标签组合筛选。安卓播放器使用 LibVLC，支持硬件优先、软件解码兜底和手动切换，可选择音轨与字幕。安装、构建和连接说明见 [Android 文档](docs/android.md)。

电影／VR 电影网格显示作品海报，继续观看使用对应视频文件的缩略图；缩略图缺失时显示占位。首页与“我的”提供全局随机入口，当前列表随机继续遵循搜索和筛选范围。普通播放支持单击显隐控件、长按画面临时 2×，松手恢复原速；0.4.20 已取消长按时的动态文字浮层。

**外部视频播放（0.4.20 起支持）**：在文件管理器或其他应用中选择视频 →“打开方式”→ Lumen。支持来源应用授予读取权限的本机视频，以及 HTTP／HTTPS 视频链接，无需先连接电脑。外部播放不写入媒体库队列、观看记录或个人状态，媒体库专属操作不可用；音轨、字幕、倍速与解码设置沿用现有播放器。实际来源应用兼容性仍待真机验证。

## 数据安全

- 文件操作不静默覆盖，跨卷先复制、同步并 SHA-256 校验，成功后才删除源文件。失败在任务页重试。
- 右键菜单的"删除本地文件"会先列出将要删除的视频及同名字幕 / NFO / 图片，确认后永久删除（不经过回收站）并把条目移出媒体库；文件缺失、所在磁盘离线或仍在播放时中止并保留条目。
- 元数据字段可锁定。个人评分和站点评分独立。
- 设置中支持数据库备份和恢复；恢复前自动备份当前库。数据库备份不包含视频、海报或插件；完整迁移须另外备份数据目录与视频。
- JS 插件在独立进程中运行，无文件/进程/网络原生 API；宿主提供限定域名、预算和代理的 GET 请求。不是任意 Python 插件执行器。
- PC 另提供固定的 [JavSP 辅助刮削入口](docs/javsp.md)，使用用户单独配置的本地 Python 环境，支持编号电影 / VR 的首选或备用来源；不调用其完整文件整理流程。此项已包含在当前安装包中。
- JavBus / JavDB 新增按需的浏览器兼容请求与独立站点会话配置，区分 403 验证 / 登录 / 拒绝及 429 限流，详见 [站点访问说明](docs/site-access.md)。真实站点仍需在用户网络中检测。

## 测试与打包

```powershell
.venv\Scripts\python -m pytest -q
./scripts/build-windows.ps1
```

Windows 打包输出 `dist\Lumen\Lumen.exe` 和 `dist\Lumen-windows-x64.zip`，使用 onedir 保留可替换的动态库。包含 FFmpeg/FFprobe 和插件示例，必须在 Windows 上构建。`.github/workflows/windows.yml` 定义手动测试、打包和 artifact；0.4.11 已完成 Windows 安装器验证并发布双端 Release。

Linux 云开发：

```bash
bash scripts/setup-cloud.sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest -q
QT_QPA_PLATFORM=offscreen .venv/bin/python -m lumen --smoke --data-dir .local/smoke
# 有桌面显示时：
.venv/bin/python -m lumen
```

Linux 运行可验证核心逻辑、真实解码和 UI，但不代表 Windows 音频、驱动和安装兼容性。当前验证范围和限制见 [进展记录](docs/progress.md)。

## 文档

[需求](docs/requirements.md) · [技术选型](docs/architecture-decision.md) · [架构](docs/architecture.md) · [插件开发](docs/plugin-development.md) · [UI 规范](docs/ui-design.md) · [媒体工具](docs/media-tools.md) · [阶段验收](docs/implementation-plan.md) · [第三方许可](THIRD_PARTY_NOTICES.md)

## 0.4.0 播放与媒体资料

Windows 使用 libmpv 原生 GPU 播放，保留 Qt 控制栏，可开启高质量缩放与轻度锐化。新增 VR电影分类，安卓打开该分类自动进入 VR180 左右 3D；支持标准／鱼眼、单屏／双眼、陀螺仪与立体声。其他分类默认普通播放。

剧照支持插件 `stills`、本地 NFO／extrafanart，以及 tvshow.nfo + 视频同名 NFO 的整剧与单集资料。下载资源列表支持磁力与 HTTP/HTTPS 直链；下载必须由用户点击启动。详见 [插件字段文档](docs/plugin-development.md)、[安卓 VR](docs/android-vr.md) 与 [播放内核说明](docs/mpv-runtime.md)。

Android 0.4.1 改善全屏浮层控制，按视频显示比例自动横竖屏；VR 支持一键回正、双指／按钮缩放，以及蓝牙耳机、遥控器、手柄自定义映射，入口为播放设置 → 蓝牙 / 手柄映射。

0.4.1 同时修复 PC 剧照与发现页资源展示，提供本地 NFO 图片“仅补充缺失／强制覆盖”，网页来源默认用无痕方式打开。大媒体库查询与图片解码放到后台，首页海报行不再拦截普通垂直滚轮。用法见 [NFO 迁移与图片更新](docs/jellyfin-migration.md)。

数据库升级保护和诊断包见 [数据安全说明](docs/data-safety.md)；安装包自动验收和人工发布门槛见 [发布验收](docs/release-acceptance.md)。

PC 支持按插件批量获取演员头像，以及将本地图片拖到演员卡片替换头像，详见 [演员头像](docs/actor-portraits.md)。

PC / Android 实时视频美颜支持本地 GPU 磨皮和肤色提亮，默认关闭，详见 [使用说明](docs/video-beauty.md)。0.4.12 首次以测试预发布提供，设备验收范围和手机签名变化见 [版本说明](docs/releases/0.4.12.md)。

[历史 0.4.12 版本说明](docs/releases/0.4.12.md) · [0.4.15 版本说明](docs/releases/0.4.15.md)。当前公开下载见上方“下载”章节。
