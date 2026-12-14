"""清理档位（Profile）

按"删了以后能不能退回去"划分，而不是按"文件大不大"。
一键清理只跑 safe 档，因为它不改变任何系统状态。

safe     纯缓存：删了顶多重新下载、重新生成。系统、软件、数据一律不受影响。
standard 加上系统日志、更新下载包、WPS 备份：会丢掉诊断线索和历史备份，
         但系统仍可正常运行、可更新、可回滚。
deep     加上还原点、Windows.old、WinSxS 组件、Prefetch：会削弱
         "出问题能退回去"的能力，默认不跑，必须二次确认。

不进入任何档位的模块（只能 --only 单独指定）：
  huggingface / ollama —— 模型缓存，删掉要重下几个 GB，代价远大于收益
  dl_migrate           —— 这是迁移不是清理，会移动文件
"""

SAFE_MODULES = [
    # 临时文件
    "temp_win",
    "temp_user",
    # 浏览器缓存（不含书签/密码/历史，只清 Cache 目录）
    "ie_cache",
    "edge_cache",
    "chrome_cache",
    "qq_browser",
    "firefox",
    "brave",
    "opera",
    "sogou",
    "browser_360",
    # 系统轻量项
    "dns",
    "delivery_opt",
    "crash_dump",
    "thumbnail",
    # 开发缓存（下次装包自动重下）
    "pip_cache",
    "npm_cache",
    "yarn_cache",
    "nuget",
    # 应用缓存
    "bilibili",
    "baidunetdisk",
    # 回收站（不可撤销，但本来就是用户主动丢弃的东西）
    "recycle",
    # WPS 运行产物（不含文档备份）
    "wps_logs",
    "wps_cache",
    "wps_temp",
]

STANDARD_EXTRA = [
    # 系统日志与更新下载包
    "sw_dist",
    "cbs_logs",
    "win_logs",
    "event_logs",
    "defender",
    "font_cache",
    # WPS 备份与历史（会丢掉可恢复的文档副本）
    "wps_backup",
    "wps_recovery",
    "wps_cloud",
    "wps_recent",
]

DEEP_EXTRA = [
    # 削弱可回退性
    "system_restore",
    "win_old",
    "dism",
    "old_drivers",
    # Prefetch 删了对性能只有坏处，收益接近 0
    "prefetch",
]

# 任何档位都不含
EXCLUDED_ALWAYS = [
    "huggingface",
    "ollama",
    "dl_migrate",
]

PROFILES = {
    "safe": {
        "label": "安全档",
        "desc": "临时文件、浏览器缓存、应用缓存、开发缓存、回收站",
        "modules": SAFE_MODULES,
        "confirm_word": None,
        "risk": "无风险：删了只会重新生成，不动系统状态、不动文档",
    },
    "standard": {
        "label": "标准档",
        "desc": "安全档 + 系统日志、更新下载包、WPS 备份与历史",
        "modules": SAFE_MODULES + STANDARD_EXTRA,
        "confirm_word": None,
        "risk": "低风险：会丢掉系统诊断日志和 WPS 历史备份，系统功能不受影响",
    },
    "deep": {
        "label": "深度档",
        "desc": "标准档 + 系统还原点、Windows.old、WinSxS 组件、Prefetch",
        "modules": SAFE_MODULES + STANDARD_EXTRA + DEEP_EXTRA,
        "confirm_word": "DEEP",
        "risk": "有风险：会删除还原点与旧系统备份，出问题将无法回滚到之前状态",
    },
}

DEFAULT_PROFILE = "safe"


def get_profile(name):
    """取档位定义，未知名字抛 KeyError"""
    return PROFILES[name]


def expand(name):
    """展开为模块名列表（保持 PROFILES 内的顺序）"""
    return list(PROFILES[name]["modules"])


def profile_of(module_name):
    """反查某模块属于哪一档（用于输出标注）"""
    if module_name in DEEP_EXTRA:
        return "deep"
    if module_name in STANDARD_EXTRA:
        return "standard"
    if module_name in SAFE_MODULES:
        return "safe"
    return "only"
