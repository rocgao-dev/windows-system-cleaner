# Windows 系统垃圾清理工具

安全、高效地清理 Windows 系统中的垃圾文件和缓存。不影响系统和软件正常运行。

## 三档清理策略（v3.0）

按"删了以后能不能退回去"分档，不按"文件大不大"分档。**一键清理只跑安全档**，因为它不改变任何系统状态。

| 档位 | 含什么 | 代价 | 确认方式 |
|---|---|---|---|
| **safe**（默认） | 临时文件、浏览器缓存、应用缓存、开发缓存、回收站 | 删了只会重新生成，不动系统状态、不动文档 | 直接执行 |
| **standard** | 安全档 + 系统日志、更新下载包、WPS 备份与历史 | 丢掉系统诊断日志和 WPS 可恢复副本，系统功能不受影响 | Y/N |
| **deep** | 标准档 + 系统还原点、Windows.old、WinSxS 组件、Prefetch | 删除还原点与旧系统备份，出问题无法回滚 | 输入 `DEEP` |

以下模块**不进入任何档位**，只能用 `--only` 单独指定：

- `huggingface` / `ollama` —— 模型缓存，删掉要重下几个 GB，代价远大于收益
- `dl_migrate` —— 这是迁移不是清理，会移动文件

## 功能

| 模块 | 清理内容 | 说明 |
|------|---------|------|
| `temp_win` | `C:\Windows\Temp` | Windows 临时文件 |
| `temp_user` | `%TEMP%` (用户临时文件) | 应用临时文件 |
| `prefetch` | `C:\Windows\Prefetch` | 预读取缓存（默认仅清理 7 天前的） |
| `dism` | Windows 组件存储 | 通过 DISM 清理 WinSxS 冗余组件（带进度显示） |
| `sw_dist` | `SoftwareDistribution\Download` | Windows Update 下载包 |
| `win_old` | `C:\Windows.old` | 旧版 Windows 备份（清理后无法回滚） |
| `system_restore` | 系统还原点 | 清理旧的卷影副本，默认保留最新 1 个（v2.1 新增） |
| `old_drivers` | 旧驱动程序包 | 通过 DISM 清理被取代的驱动包（v2.1 新增） |
| `ie_cache` | IE 浏览器缓存 | Internet Explorer 缓存 |
| `edge_cache` | Edge 浏览器缓存 | Microsoft Edge 缓存和 Service Worker |
| `chrome_cache` | Chrome 浏览器缓存 | Google Chrome 缓存和 Service Worker |
| `qq_browser` | QQ 浏览器缓存 | QQ 浏览器缓存和 Service Worker |
| `firefox` | Firefox 缓存 | Firefox cache2/thumbnails（v2.0 新增） |
| `brave` | Brave 缓存 | Brave 浏览器缓存（v2.0 新增） |
| `opera` | Opera 缓存 | Opera / Opera GX 缓存（v2.0 新增） |
| `sogou` | 搜狗浏览器缓存 | 搜狗高速浏览器缓存（v2.0 新增） |
| `browser_360` | 360 浏览器缓存 | 360 安全/极速浏览器缓存（v2.0 新增） |
| `dns` | DNS 缓存 | 刷新 DNS 解析缓存 |
| `delivery_opt` | 传递优化文件 | Windows P2P 更新分发缓存 |
| `recycle` | 回收站 | 清空回收站（默认仅 C 盘，`--recycle-all` 清全部） |
| `cbs_logs` | CBS 日志 | 组件服务日志文件 |
| `win_logs` | 系统日志目录 | `C:\Windows\Logs` 全目录日志（CBS 除外，v2.1 新增） |
| `event_logs` | 事件日志备份 | Windows 事件日志的备份/存档文件（v2.1 新增） |
| `crash_dump` | 崩溃转储/WER | 蓝屏转储、崩溃转储、错误报告 |
| `thumbnail` | 缩略图缓存 | 资源管理器缩略图数据库 |
| `font_cache` | 字体缓存 | Windows 字体缓存文件 |
| `defender` | Defender 缓存 | Windows Defender 扫描历史和支持日志（v2.1 新增） |
| `wps_backup` | WPS 文档备份 | WPS Office 自动备份文件（.bak） |
| `wps_logs` | WPS 日志 | WPS Office 运行日志 |
| `wps_cache` | WPS 缓存 | WPS 字体缓存、加载项缓存等 |
| `wps_recent` | WPS 最近文件 | 清除最近打开文件历史 |
| `wps_temp` | WPS 临时文件 | WPS 编辑过程临时文件 |
| `wps_recovery` | WPS 崩溃恢复 | 异常退出自动恢复文件 |
| `wps_cloud` | WPS 云文档缓存 | WPS 云文档本地同步缓存 |
| `pip_cache` | pip 缓存 | Python pip 下载缓存（v2.0 新增） |
| `npm_cache` | npm 全局缓存 | Node.js npm _cacache（v2.0 新增） |
| `yarn_cache` | yarn 包缓存 | Yarn v1/v2 缓存（v2.0 新增） |
| `huggingface` | HuggingFace 模型缓存 | Hub 模型下载缓存（v2.0 新增） |
| `ollama` | Ollama 本地模型 | Ollama 模型缓存（v2.0 新增） |
| `nuget` | NuGet 缓存 | .NET 包管理器缓存（v2.0 新增） |
| `bilibili` | Bilibili 缓存 | B 站客户端更新器缓存（v2.0 新增） |
| `baidunetdisk` | 百度网盘缓存 | 下载临时目录和日志缓存（v2.0 新增） |

## 软件缓存体检与迁移（v3.1）

清理只能回收"能重新生成的东西"。真正吃 C 盘的常常是**软件缓存和用户数据**——豆包 8GB、
开发工具缓存几 GB、微信程序缓存几个 GB。删了要重下，不删又一直占着。这类东西该做的是**搬家**。

### 先说清楚：不做「软件安装目录移动」

工具**没有**、也**不会有**"把已安装软件从 C 盘搬到 D 盘"的功能。不是偷懒：

Windows 上"已安装的软件"是五处东西的集合——程序目录、注册表 `Uninstall` 项、服务 `ImagePath`、
COM 注册（`InprocServer32`）、快捷方式与计划任务。**只挪第一项，后四项全断**：软件起不来、
卸载不掉、自更新时又把文件复制回 C 盘。市面上那些"软件搬家"工具，本质是挪完再去修注册表，
修不全就留一堆烂账。

唯一可靠的办法是**卸载后重装到 D 盘**。这属于用户决策，不该自动化。

### 能做的是缓存迁移，四种策略

| 策略 | 含义 | 工具是否动手 |
|---|---|---|
| `config` | 软件认环境变量（`PIP_CACHE_DIR` / `HF_HOME` / `OLLAMA_MODELS` …） | 是，写用户环境变量 |
| `junction` | 软件不给改路径，只能目录联接 | 是，需输入 `MOVE` 二次确认 |
| `official` | 只能走软件自己的设置界面 | 否，给指引 |
| `never` | 别动（书签密码、程序本体） | 否，只提醒 |

**为什么是白名单，不是"扫出大目录就搬"**：`AppData\Local\Doubao` 里既有程序模块也有聊天数据，
`Chrome\User Data` 里有书签和密码。靠目录名猜哪能搬，一定会猜错。所以只对人工确认过的 21 条路径
动手，表外的一律只报告、不动作。

### 体检：先看清楚（只读）

```bash
python cleaner.py --soft-scan        # 完整体检，含 AppData 大目录发现（1-3 分钟）
python cleaner.py --soft-scan --fast # 只扫白名单，几秒出结果
python cleaner.py --list-soft        # 看白名单 21 条分别是什么
```

输出形如：

```
  项目                       占用      现状        建议
  --------------------------------------------------------------------------
  pip 下载缓存               0 B      在 C 盘      可迁（改环境变量）
  豆包客户端数据          8.17 GB      在 C 盘      可迁（目录联接）
  微信程序缓存               -         已迁移       无需处理
  微信聊天记录与文件     13.47 GB      在其他盘     只能走软件设置
  Chrome 用户数据       157.47 MB      在 C 盘      别动
```

已建立联接的项会把目标位置标出来（如 `C:\...\xwechat -> D:\Tencent\xwechat`），
这样你能确认它到底落在哪。体检全程只读，一个字节都不写。

### 迁移：先出计划，再动手

```bash
python cleaner.py --migrate                    # 只出计划：体积 + 前置检查结论
python cleaner.py --migrate doubao --dry-run   # 预览单项，不执行
python cleaner.py --migrate pip,npm            # 执行 config 类（改环境变量）
python cleaner.py --migrate doubao,wechat      # 执行 junction 类（会要求输入 MOVE）
```

执行顺序严格是 **复制 → 校验文件数 → 原目录改名 → 建联接 → 删旧目录**。
绝不"先删再搬"——搬到一半失败就没退路了。任何一步失败自动回滚到动手前状态。

三道前置检查，任一不过就不动手：

1. **相关进程未运行**——跑着的时候文件被锁，复制出来的是不完整快照
2. **目标盘空间够**——至少 1.05 倍 + 1GB 缓冲
3. **源目录不是联接**——已经是联接说明迁过了，不重复套娃

另外，`junction` 类还要求目标目录不存在或为空，避免覆盖上次的残留。

### 迁移之后

- **改环境变量只影响新启动的进程**。已经开着的 pip / python 仍用旧路径，重启即生效
- **目录联接可能被软件自更新冲掉**。微信、应用宝更新后若缓存又回到 C 盘，重做联接或干脆重装到 D 盘
- **整盘备份工具看不到联接里的内容**。Ghost、ATI 备份 C 盘时，D 盘那份数据要单独备份
- **想撤销**：删掉 C 盘的联接（用 `rmdir` / `Remove-Item` 不加 `-Recurse`），再把 D 盘目录搬回来

## 安全策略

### 三层护栏（v3.0 新增）

1. **联接穿透防护** — 这是最容易出事的一项。
   Windows 的目录联接（junction）在程序看来就是一个普通目录，`os.walk` 会直接走进去。
   如果有人在 `C:\Users\...\AppData\Roaming\Tencent\xwechat` 建了指向 `D:\Tencent\xwechat` 的联接，
   递归删除这个 C 盘"目录"就等于删 D 盘的真实数据。本工具用 Win32 `GetFileAttributesW`
   检查 `FILE_ATTRIBUTE_REPARSE_POINT`，命中即跳过整棵子树。
2. **系统与个人目录保护** — System32、SysWOW64、WinSxS、Fonts、Program Files、
   `$Recycle.Bin`、System Volume Information 一律拒绝；用户的桌面、文档、图片、视频、
   音乐、下载目录及其子目录一律拒绝；驱动器根、盘符下一级目录、用户主目录本身也拒绝。
3. **时间阈值** — 只删除超过 1 天（`--days`）未修改的文件，正在被程序写入的东西不碰。

### 其它保护

- **管理员权限检查**：未以管理员运行时自动提权
- **跳过占用文件**：文件被锁定时自动跳过，不会报错中断
- **回收站只清 C 盘**：清空回收站不可撤销，默认只清 C 盘；要清全部盘需显式 `--recycle-all`
- **只读属性处理**：自动移除只读属性后删除
- **日志轮转**：`cleaner.log` 超过 5MB 自动轮转为 `cleaner.log.1` / `.2`，不会无限膨胀
- **完整日志记录**：所有操作记录在 `cleaner.log`
- **Dry-run 预览**：先预览再执行

## 使用方法

### 一键清理（推荐）

双击 **`run.bat`**（自动提权），菜单里选 **`1`** 就是一键安全清理——不再有任何确认。

```
============================================================
  Windows 系统清理工具 v3.1
============================================================

   [1] 一键清理          安全档：临时文件/浏览器缓存/回收站
   [2] 标准清理          安全档 + 系统日志 + 更新下载包
   [3] 深度清理          再含还原点/Windows.old（需输入 DEEP）

   [4] 预览能清多少      只统计，不删除任何文件
   [5] 清理项目清单      查看三档各含哪些模块
   [6] 迁移下载目录到 D 盘

   [7] 软件缓存体检      看各软件缓存在哪、多大、能不能搬（只读）
   [8] 缓存迁移到 D 盘    按白名单搬：改环境变量 / 目录联接

   [0] 退出
```

### 静默一键（快捷方式 / 计划任务用）

```
run.bat auto        # 安全档，无输出无确认，直接清完退出
run.bat preview     # 安全档预览，不删除
run.bat standard    # 标准档
run.bat deep        # 深度档
```

把 `run.bat auto` 做成桌面快捷方式，就是真正的"双击一下清完"。

### 创建桌面快捷方式

右键 `run.bat` → 发送到 → 桌面快捷方式 → 右键属性 → 目标末尾加 ` auto`。
（`run.bat` 自带提权逻辑，不需要手动勾"以管理员身份运行"）

### 命令行用法

```bash
python cleaner.py                      # 一键安全清理
python cleaner.py --profile standard   # 标准档
python cleaner.py --profile deep       # 深度档（会要求输入 DEEP）
python cleaner.py --dry-run            # 预览模式，只统计不删除
python cleaner.py --keep-recycle       # 保留回收站
python cleaner.py --list-profiles      # 看三档各含什么
python cleaner.py --soft-scan          # 软件缓存体检（只读）
python cleaner.py --list-soft          # 看可迁移白名单
python cleaner.py --migrate            # 出迁移计划（不动手）
python cleaner.py --migrate pip,npm    # 迁移指定缓存
```

### 高级用法

```bash
# 只清理临时文件
python cleaner.py --only temp_win,temp_user

# 跳过回收站和 DISM 清理
python cleaner.py --skip recycle,dism

# 只清理 7 天前的文件
python cleaner.py --days 7

# 清空所有驱动器的回收站（默认只清 C 盘）
python cleaner.py --recycle-all

# 保存报告到文件
python cleaner.py --report 清理报告.txt
```

### 定时任务（计划任务）

右键 **`update_task.bat`** → 以管理员身份运行 → 自动创建/更新任务，默认每天 **15:27** 以 SYSTEM 身份跑**标准档**。

> **为什么不跑深度档**：还原点、Windows.old、WinSxS 组件属于"该由人判断"的操作，不该让定时任务在无人值守时决定。
>
> **关键**：定时任务以 SYSTEM 身份运行，SYSTEM 不认识 `python` 命令（不在其 PATH 中）。`update_task.bat` 会自动查找并使用 Python 的完整路径。

或者手动操作（注意用完整 python 路径，并按实际目录替换 `PROJECT`）：

```bash
# 查看当前配置
schtasks /query /tn SystemCleaner /v

# 删除旧任务
schtasks /delete /tn SystemCleaner /f

# 创建新任务（必须用完整 python 路径）
schtasks /create /tn SystemCleaner /tr "cmd /c <python.exe> <项目目录>\cleaner.py --profile standard --quiet --no-confirm >> <项目目录>\cleaner_report.log 2>&1" /sc daily /st 15:27 /ru SYSTEM /rl HIGHEST /f
```

### 迁移到新路径

如果想移动整个工具到其他目录：

1. 复制 `clear` 文件夹到新位置
2. 编辑 `update_task.bat`，把第 7 行 `PROJECT` 改为新路径
3. 右键 `update_task.bat` → 以管理员身份运行
4. 同步更新桌面快捷方式的「目标」和「起始位置」

## 依赖

- Python 3.7+
- Windows 10/11
- 标准库（无需额外安装第三方包）

## 项目结构

```
cleaner/
├── cleaner.py                 # 核心清理工具（CLI 入口）
├── run.bat                    # ★ 一键启动（双击运行，含菜单与 auto 静默模式）
├── update_task.bat            # 定时任务创建/更新（右键管理员运行，默认标准档）
├── README.md                  # 本文件
├── cleaner.log                # 运行日志（超 5MB 自动轮转）
├── cleaner_last.txt           # 最近一次清理报告
├── tests/
│   ├── __init__.py
│   ├── test_utils.py          # 13 个工具函数单元测试
│   ├── test_safety.py         # 24 个安全护栏与档位单元测试
│   └── test_soft.py           # 26 个缓存体检与迁移单元测试
└── cleaner/
    ├── __init__.py           # 包初始化
    ├── safety.py             # ★ 安全护栏：联接检测、受保护路径、check_target
    ├── profiles.py           # ★ 三档策略定义（safe / standard / deep）
    ├── soft_targets.py       # ★ 软件缓存白名单（21 条，四种迁移策略）
    ├── soft_scan.py          # ★ 软件缓存体检（只读，不穿越联接统计体积）
    ├── soft_migrate.py       # ★ 白名单迁移（config / junction，含回滚）
    ├── utils.py              # 公共工具 + Colors + clean_module 装饰器 + 日志轮转
    ├── report.py             # 清理报告（含释放空间排行）
    ├── temp_files.py         # 临时文件清理
    ├── windows_update.py     # Windows 更新清理（DISM 进度条）
    ├── internet_cache.py     # 浏览器缓存清理（IE/Edge/Chrome/QQ）
    ├── browser_caches.py     # 额外浏览器缓存（Firefox/Brave/Opera/搜狗/360）
    ├── delivery_opt.py       # 传递优化清理
    ├── recycle_bin.py        # 回收站清空（默认仅 C 盘）
    ├── system_temp.py        # 系统临时文件
    ├── wps_cleaner.py        # WPS Office 垃圾清理
    ├── dev_caches.py         # 开发者缓存（pip/npm/yarn/HuggingFace/Ollama/NuGet）
    ├── app_caches.py         # 应用缓存（Bilibili/百度网盘）
    └── download_migrate.py   # 下载路径迁移
```

## 注意事项

- **必须以管理员身份运行**（`run.bat` 会自动提权）
- 清理 `Windows.old` 后无法回滚 Windows 版本（属深度档）
- 清理 Prefetch 对性能只有坏处、收益接近 0（属深度档，不建议开）
- 清空回收站操作不可撤销，默认只清 C 盘
- **不要用脚本或命令直接把 `--profile` 提高到 deep 去做定时任务**，还原点和旧系统属于该由人判断的事
- 建议首次使用时先运行 `--dry-run` 预览效果
- `run.bat` 以 **GBK(936)** 编码保存，用编辑器改动时不要存成 UTF-8，否则中文菜单乱码
- **迁移缓存前先退出相关程序**（微信、剪映、豆包等），否则复制到的是被锁的不完整快照
- **工具不做软件安装目录移动**，已装软件要换盘请卸载后重装，原因见上文「软件缓存体检与迁移」

## 版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| **v3.1** | 2026-12-14 | 新增**软件缓存体检与迁移**：`soft_targets.py` 21 条白名单（config / junction / official / never 四种策略）；`soft_scan.py` 只读体检（统计体积时裁剪联接，避免把 D 盘算成 C 盘；识别跨盘已迁移的聊天记录）；`soft_migrate.py` 按白名单迁移，config 类写用户环境变量、junction 类走"复制→校验→改名→联接→删旧"并支持失败回滚；三道前置检查（进程 / 空间 / 已联接）；`run.bat` 菜单加 [7] 体检、[8] 迁移；新增 26 个单元测试（共 63 个）。**明确不做软件安装目录移动**，README 说明原因 |
| **v3.0** | 2026-12-14 | **安全性重做**：新增 `safety.py` 三层护栏（联接穿透防护 / 系统与个人目录保护 / 目标校验）；新增 `profiles.py` 三档策略，一键清理默认只跑安全档；回收站默认只清 C 盘（`--recycle-all` 才动其它盘）；`run.bat` 重写为菜单 + `auto` 静默模式；日志改为固定路径并 5MB 轮转；新增释放空间排行；新增 24 个安全测试（共 37 个）；修复 `--yes` 无实际作用的冗余赋值 |
| **v2.3** | 2026-09-05 | 新增下载路径迁移模块（C盘→D盘） |
| **v2.1** | 2026-07-20 | 新增 5 个清理模块：系统日志目录、事件日志备份、Defender 缓存、系统还原点清理、旧驱动程序包清理；启用已实现但未注册的事件日志模块 |
| **v2.0** | 2026-07-15 | 新增 13 个清理模块（6 个开发者缓存 + 5 个浏览器 + 2 个应用缓存）；新增 `--yes` 全自动模式；新增 DISM 进度条显示；新增彩色输出；新增 `@clean_module` 装饰器减少模板代码；新增单元测试（13 个测试） |
| **v1.1** | 2026-06-25 | 新增 WPS Office 清理（7 个模块：备份/日志/缓存/最近文件/临时文件/崩溃恢复/云文档缓存）、QQ 浏览器缓存清理；添加 `.gitignore` 忽略本地配置文件 |
| **v1.0** | 2026-06-25 | 初始版本：16 个清理模块（Temp/Prefetch/DISM/Update/IE/Edge/Chrome/DNS/传递优化/回收站/CBS/崩溃转储/缩略图/字体缓存） |
