"""软件缓存与数据目录白名单

体检（``soft_scan``）与迁移（``soft_migrate``）共用这一张表。

**为什么是白名单而不是"扫出大目录就搬"**

C 盘上占空间的目录分三种，长得一模一样：

* 纯缓存   —— 删了重下、搬了不影响功能
* 用户数据 —— 聊天记录、草稿、工程文件，搬了要出事
* 程序本体 —— 路径写死在注册表/服务/COM 里，挪了软件就废

靠目录名猜是哪一种，一定会猜错（``\\AppData\\Local\\Doubao`` 里既有程序模块
也有聊天数据）。所以只对**人工确认过的路径**动手，表里没有的一律只报告、不动作。

**四种策略**

==========  ==========================================  ==========================
strategy    含义                                        工具是否动手
==========  ==========================================  ==========================
config      软件认环境变量，改一下就行                  是（写用户环境变量）
junction    软件不给改路径，只能目录联接（应用无感知）     是（需二次确认）
official    只能走软件自己的设置界面                     否（给指引）
never       别动（书签密码/数据库/程序本体）              否（只提醒）
==========  ==========================================  ==========================
"""

import os

# ---------------------------------------------------------------------------
# 目标盘
# ---------------------------------------------------------------------------
# 默认落到 D:\AppData\<key>。D 盘不存在或空间不足时，按 D → E → F 顺序找。
ROOT_CANDIDATES = [r"D:\AppData", r"E:\AppData", r"F:\AppData"]
MIN_TARGET_FREE = 10 * 1024 ** 3  # 目标盘至少要有 10GB 余量才考虑


def _drive_free(drive):
    """某盘剩余空间（字节）"""
    try:
        import shutil
        return shutil.disk_usage(drive).free
    except OSError:
        return 0


def default_root():
    """选一个可用的迁移目标根目录

    Returns:
        str: 形如 ``D:\\AppData``；没有任何合适的目标盘时返回空字符串
    """
    for cand in ROOT_CANDIDATES:
        drive = os.path.splitdrive(cand)[0] + "\\"
        if not os.path.exists(drive):
            continue
        if _drive_free(drive) >= MIN_TARGET_FREE:
            return cand
    return ""


def resolve_paths(target):
    """解析一个 target 的候选路径（取第一个真实存在的）

    Args:
        target: TARGETS 中的一条

    Returns:
        str: 存在的绝对路径；都不存在返回空字符串
    """
    for base_env, rel in target.get("paths", []):
        base = os.environ.get(base_env, "")
        if not base:
            continue
        full = os.path.join(base, rel)
        if os.path.exists(full):
            return full

    # 部分数据目录会被软件搬到别的盘（例如微信把聊天记录改到 D 盘后，
    # USERPROFILE\Documents 下就没有了）。这类目录按同样的相对结构
    # 去 D/E/F 下找一遍，才能正确识别"已迁走"而不是"未安装"。
    if target.get("search_other_drives"):
        user = os.path.basename(os.environ.get("USERPROFILE", ""))
        if user:
            for drive in ("D:", "E:", "F:"):
                if not os.path.exists(drive + "\\"):
                    continue
                for _, rel in target.get("paths", []):
                    cand = os.path.join(drive + "\\", "Users", user, rel)
                    if os.path.exists(cand):
                        return cand

    return ""


def first_path(target):
    """不要求存在，返回第一个候选路径（用于"未安装也想知道该去哪看"）"""
    for base_env, rel in target.get("paths", []):
        base = os.environ.get(base_env, "")
        if base:
            return os.path.join(base, rel)
    return ""


def get(key):
    """按 key 取一条定义"""
    for t in TARGETS:
        if t["key"] == key:
            return t
    return None


def by_strategy(*kinds):
    """取指定策略的全部条目"""
    return [t for t in TARGETS if t["strategy"] in kinds]


def migratable():
    """工具能自动执行的条目（config + junction）"""
    return by_strategy("config", "junction")


def all_keys():
    return [t["key"] for t in TARGETS]


# ---------------------------------------------------------------------------
# 白名单
# ---------------------------------------------------------------------------
# paths      : [(环境变量名, 相对路径), ...] 按顺序取第一个存在的
# strategy   : config / junction / official / never
# env_var    : config 策略写入的环境变量名
# procs      : 迁移前必须退出的进程名（小写比较）
# needs_admin: 是否需要管理员权限（Program Files 下的目录需要）

TARGETS = [
    # ===================== 开发工具缓存（config：改环境变量） =====================
    {
        "key": "pip",
        "label": "pip 下载缓存",
        "paths": [("LOCALAPPDATA", r"pip\Cache")],
        "strategy": "config",
        "env_var": "PIP_CACHE_DIR",
        "target_rel": r"DevCache\pip",
        "how": "设置用户环境变量 PIP_CACHE_DIR，之后 pip 自动往新位置写",
        "note": "纯 wheel/sdist 缓存，删了下次装包重下",
        "procs": [],
    },
    {
        "key": "npm",
        "label": "npm 全局缓存",
        "paths": [("LOCALAPPDATA", r"npm-cache"), ("APPDATA", r"npm-cache")],
        "strategy": "config",
        "env_var": "npm_config_cache",
        "target_rel": r"DevCache\npm",
        "how": "设置用户环境变量 npm_config_cache",
        "note": "变量名是小写开头的 npm_config_cache，写错不生效",
        "procs": [],
    },
    {
        "key": "yarn",
        "label": "yarn 包缓存",
        "paths": [("LOCALAPPDATA", r"Yarn\Cache"), ("LOCALAPPDATA", r"Yarn\Berry\cache")],
        "strategy": "config",
        "env_var": "YARN_CACHE_FOLDER",
        "target_rel": r"DevCache\yarn",
        "how": "设置用户环境变量 YARN_CACHE_FOLDER",
        "note": "cache v1 与 berry 路径不同，表里两个都列了",
        "procs": [],
    },
    {
        "key": "pnpm",
        "label": "pnpm 包存储",
        "paths": [("LOCALAPPDATA", r"pnpm\store"), ("LOCALAPPDATA", r"pnpm-store")],
        "strategy": "config",
        "env_var": "npm_config_store_dir",
        "target_rel": r"DevCache\pnpm",
        "how": "设置 npm_config_store_dir（pnpm 读 npm 风格环境变量）",
        "note": "已经建过 node_modules 的项目会因 store 变更重新链接，属正常",
        "procs": [],
    },
    {
        "key": "uv",
        "label": "uv 缓存",
        "paths": [("LOCALAPPDATA", r"uv\cache")],
        "strategy": "config",
        "env_var": "UV_CACHE_DIR",
        "target_rel": r"DevCache\uv",
        "how": "设置用户环境变量 UV_CACHE_DIR",
        "note": "uv 的所有 wheel 与构建缓存都在这",
        "procs": [],
    },
    {
        "key": "nuget",
        "label": "NuGet 包缓存",
        "paths": [("USERPROFILE", r".nuget\packages")],
        "strategy": "config",
        "env_var": "NUGET_PACKAGES",
        "target_rel": r"DevCache\nuget",
        "how": "设置用户环境变量 NUGET_PACKAGES",
        "note": "改完 VS 首次还原会重新解包，慢一次",
        "procs": ["devenv.exe", "msbuild.exe"],
    },
    {
        "key": "huggingface",
        "label": "HuggingFace 模型缓存",
        "paths": [("USERPROFILE", r".cache\huggingface")],
        "strategy": "config",
        "env_var": "HF_HOME",
        "target_rel": r"AIModels\huggingface",
        "how": "设置用户环境变量 HF_HOME",
        "note": "搬家要连同已有模型一起搬，动辄几十 GB，先看清体积",
        "procs": [],
    },
    {
        "key": "ollama",
        "label": "Ollama 本地模型",
        "paths": [("USERPROFILE", r".ollama\models")],
        "strategy": "config",
        "env_var": "OLLAMA_MODELS",
        "target_rel": r"AIModels\ollama",
        "how": "设置用户环境变量 OLLAMA_MODELS，然后重启 Ollama 服务",
        "note": "单个模型 4-40GB；改完不重启服务不生效",
        "procs": ["ollama.exe"],
    },

    # ===================== 软件缓存（junction：目录联接） =====================
    {
        "key": "wechat",
        "label": "微信程序缓存",
        "paths": [("APPDATA", r"Tencent\xwechat")],
        "strategy": "junction",
        "target_rel": r"Tencent\xwechat",
        "how": "退出微信 → 复制到目标盘 → 原路径建目录联接",
        "note": "日志与媒体缓存，不含聊天记录；微信自更新有小概率冲掉联接",
        "procs": ["weixin.exe", "wechat.exe"],
    },
    {
        "key": "jianying",
        "label": "剪映用户数据",
        "paths": [("LOCALAPPDATA", r"JianyingPro\User Data")],
        "strategy": "junction",
        "target_rel": r"JianyingPro\User Data",
        "how": "退出剪映 → 复制到目标盘 → 原路径建目录联接",
        "note": "含草稿索引与缓存。草稿工程位置请在剪映设置里另改",
        "procs": ["jianyingpro.exe"],
    },
    {
        "key": "doubao",
        "label": "豆包客户端数据",
        "paths": [("LOCALAPPDATA", r"Doubao")],
        "strategy": "junction",
        "target_rel": r"Doubao",
        "how": "退出豆包 → 复制到目标盘 → 原路径建目录联接",
        "note": "含沙箱与更新包，历史上更新包能堆到 2GB+",
        "procs": ["doubao.exe"],
    },
    {
        "key": "bilibili",
        "label": "Bilibili 客户端",
        "paths": [("LOCALAPPDATA", r"bilibili"), ("LOCALAPPDATA", r"Bilibili")],
        "strategy": "junction",
        "target_rel": r"bilibili",
        "how": "退出客户端 → 复制到目标盘 → 原路径建目录联接",
        "note": "缓存的视频分片很占地方，直接清也能腾出空间",
        "procs": ["bilibili.exe"],
    },
    {
        "key": "baidunetdisk",
        "label": "百度网盘数据",
        "paths": [("APPDATA", r"baidu\BaiduNetdisk")],
        "strategy": "junction",
        "target_rel": r"baidu\BaiduNetdisk",
        "how": "退出网盘 → 复制到目标盘 → 原路径建目录联接",
        "note": "含程序模块与登录态，整体搬迁后需重新登录",
        "procs": ["baidunetdisk.exe"],
    },
    {
        "key": "androws",
        "label": "应用宝安卓运行环境",
        "paths": [("ProgramFiles", r"Tencent\Androws"), ("ProgramFiles", r"Tencent\AndrowsData")],
        "strategy": "junction",
        "target_rel": r"Tencent\Androws",
        "how": "停 AndrowsSvr 服务 → 复制到目标盘 → 原路径建目录联接",
        "note": "官方无迁移选项；自更新可能重写 C 盘目录，出事就重装到 D 盘",
        "procs": ["androwssvr.exe"],
        "needs_admin": True,
    },

    # ===================== 只能走软件设置（official） =====================
    {
        "key": "wechat_files",
        "label": "微信聊天记录与文件",
        "paths": [("USERPROFILE", r"Documents\xwechat_files"),
                  ("USERPROFILE", r"Documents\WeChat Files")],
        "strategy": "official",
        "search_other_drives": True,
        "how": "微信 → 设置 → 文件管理 → 更改（改完按提示重启微信）",
        "note": "含全部聊天文件，必须用户本人在微信里操作，工具不动",
        "procs": [],
    },
    {
        "key": "steam_library",
        "label": "Steam 游戏库",
        "paths": [("ProgramFiles(x86)", r"Steam\steamapps")],
        "strategy": "official",
        "how": "Steam → 设置 → 存储 → 添加库文件夹，再逐个移动游戏",
        "note": "官方支持的搬家方式，别手动挪 steamapps",
        "procs": ["steam.exe"],
    },
    {
        "key": "docker",
        "label": "Docker 镜像与容器",
        "paths": [("LOCALAPPDATA", r"Docker\wsl")],
        "strategy": "official",
        "how": "Docker Desktop → Settings → Resources → Disk image location",
        "note": "改完 Docker 会自己迁移，可能花十几分钟",
        "procs": ["docker desktop.exe"],
    },
    {
        "key": "adobe_scratch",
        "label": "Adobe 暂存盘",
        "paths": [],
        "strategy": "official",
        "how": "PS/AE → 编辑 → 首选项 → 暂存盘，取消 C 盘、勾 D 盘",
        "note": "暂存盘是运行期临时文件，换个盘立刻见效，无需迁移",
        "procs": [],
    },

    # ===================== 别动（never） =====================
    {
        "key": "chrome_userdata",
        "label": "Chrome 用户数据",
        "paths": [("LOCALAPPDATA", r"Google\Chrome\User Data")],
        "strategy": "never",
        "how": "不要整体搬：书签、密码、扩展都在里面，搬坏会丢账号",
        "note": "只清里面的 Cache 子目录（工具的安全档已包含）",
        "procs": [],
    },
    {
        "key": "edge_userdata",
        "label": "Edge 用户数据",
        "paths": [("LOCALAPPDATA", r"Microsoft\Edge\User Data")],
        "strategy": "never",
        "how": "同上，别整体搬",
        "note": "只清 Cache 子目录",
        "procs": [],
    },
    {
        "key": "windowsapps",
        "label": "商店应用（WindowsApps）",
        "paths": [("ProgramFiles", r"WindowsApps")],
        "strategy": "never",
        "how": "只能通过「设置 → 应用 → 已安装的应用 → 移动」逐个挪，或卸载重装",
        "note": "目录 ACL 归 TrustedInstaller，手删会破坏注册状态",
        "procs": [],
        "needs_admin": True,
    },
]

STRATEGY_LABELS = {
    "config": "改环境变量",
    "junction": "目录联接",
    "official": "走软件设置",
    "never": "别动",
}
