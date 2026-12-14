# AI生成
#!/usr/bin/env python3
"""Windows 系统垃圾清理工具

安全、高效地清理 Windows 系统中的垃圾文件和缓存。

用法:
    python cleaner.py                    # 一键安全清理（safe 档）
    python cleaner.py --profile standard # 标准档：再加系统日志与更新下载包
    python cleaner.py --profile deep     # 深度档：含还原点/旧系统，需确认
    python cleaner.py --dry-run          # 预览模式，只统计不删除
    python cleaner.py --quiet            # 静默模式，只输出汇总
    python cleaner.py --keep-recycle     # 保留回收站
    python cleaner.py --skip recycle     # 跳过回收站清空
    python cleaner.py --only temp        # 只清理指定模块（可越过档位限制）
    python cleaner.py --days 7           # 只删除 7 天前的文件
    python cleaner.py --no-confirm       # 跳过确认提示（适合定时任务）
    python cleaner.py --report report.txt # 保存报告到文件
    python cleaner.py --list-profiles    # 查看三档策略
    python cleaner.py --soft-scan        # 软件缓存体检（只读，看能搬什么）
    python cleaner.py --list-soft        # 查看可迁移白名单
    python cleaner.py --migrate          # 只出迁移计划，不动手
    python cleaner.py --migrate pip,npm  # 迁移指定缓存到 D 盘

注意：
    - 需要以管理员身份运行
    - 默认只删除超过 1 天未修改的文件
    - 不会删除正在使用的文件
    - 操作日志记录在 cleaner.log 中
"""

import sys
import os
import argparse
import time
import inspect

# 让 Python 自动适配控制台编码（Win 中文系统默认 GBK）
# 如果输出被重定向，由 PYTHONIOENCODING 环境变量控制

# 将项目根目录加入路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cleaner.utils import (
    logger, is_admin, get_disk_free, format_size,
    set_console_quiet, set_console_verbose,
)
from cleaner.report import CleanupReport
from cleaner.temp_files import clean_windows_temp, clean_user_temp, clean_prefetch
from cleaner.windows_update import (
    clean_dism_component_store, clean_software_distribution,
    clean_delivery_optimization_files, clean_windows_old,
    clean_system_restore_points, clean_old_drivers,
)
from cleaner.internet_cache import (
    clean_ie_cache, clean_edge_cache, clean_chrome_cache,
    clean_qq_browser_cache, flush_dns_cache,
)
from cleaner.delivery_opt import clean_delivery_optimization
from cleaner.recycle_bin import empty_recycle_bin, get_recycle_bin_info, set_all_drives
from cleaner.system_temp import (
    clean_cbs_logs, clean_crash_dumps, clean_thumbnail_cache,
    clean_font_cache, clean_event_logs, clean_windows_logs,
    clean_defender_cache,
)
from cleaner.wps_cleaner import (
    clean_wps_backup, clean_wps_logs, clean_wps_cache,
    clean_wps_recent, clean_wps_temp, clean_wps_recovery,
    clean_wps_cloud_cache,
)
from cleaner.dev_caches import (
    clean_pip_cache, clean_npm_cache, clean_yarn_cache,
    clean_huggingface_cache, clean_ollama_models,
    clean_nuget_cache,
)
from cleaner.browser_caches import (
    clean_firefox_cache, clean_brave_cache, clean_opera_cache,
    clean_sogou_cache, clean_360_cache,
)
from cleaner.app_caches import (
    clean_bilibili_cache, clean_baidunetdisk_cache,
)
from cleaner.download_migrate import clean_download_migrate
from cleaner import profiles
from cleaner import soft_targets, soft_scan, soft_migrate
from cleaner.safety import describe_guard
# 定义所有清理模块
MODULES = [
    # (name, label, function, kwargs)
    ("temp_win", "Windows\\Temp", clean_windows_temp, {}),
    ("temp_user", "用户 Temp", clean_user_temp, {}),
    ("prefetch", "Prefetch 预读取", clean_prefetch, {"days_old": 7}),
    ("dism", "DISM 组件存储", clean_dism_component_store, {}),
    ("sw_dist", "SoftwareDistribution", clean_software_distribution, {}),
    ("win_old", "Windows.old", clean_windows_old, {}),
    ("system_restore", "系统还原点", clean_system_restore_points, {}),
    ("old_drivers", "旧驱动程序包", clean_old_drivers, {}),
    ("ie_cache", "IE 浏览器缓存", clean_ie_cache, {}),
    ("edge_cache", "Edge 浏览器缓存", clean_edge_cache, {}),
    ("chrome_cache", "Chrome 浏览器缓存", clean_chrome_cache, {}),
    ("qq_browser", "QQ 浏览器缓存", clean_qq_browser_cache, {}),
    ("dns", "DNS 缓存刷新", flush_dns_cache, {}),
    ("delivery_opt", "传递优化文件", clean_delivery_optimization, {}),
    ("recycle", "回收站", empty_recycle_bin, {}),
    ("cbs_logs", "CBS 日志", clean_cbs_logs, {"days_old": 7}),
    ("win_logs", "系统日志目录", clean_windows_logs, {"days_old": 7}),
    ("event_logs", "事件日志备份", clean_event_logs, {}),
    ("crash_dump", "崩溃转储/WER", clean_crash_dumps, {"days_old": 7}),
    ("thumbnail", "缩略图缓存", clean_thumbnail_cache, {}),
    ("font_cache", "字体缓存", clean_font_cache, {}),
    ("defender", "Defender 缓存", clean_defender_cache, {"days_old": 7}),
    ("wps_backup", "WPS 文档备份", clean_wps_backup, {"days_old": 3}),
    ("wps_logs", "WPS 日志文件", clean_wps_logs, {"days_old": 1}),
    ("wps_cache", "WPS 缓存", clean_wps_cache, {"days_old": 1}),
    ("wps_recent", "WPS 最近文件列表", clean_wps_recent, {}),
    ("wps_temp", "WPS 临时文件", clean_wps_temp, {}),
    ("wps_recovery", "WPS 崩溃恢复", clean_wps_recovery, {"days_old": 3}),
    ("wps_cloud", "WPS 云文档缓存", clean_wps_cloud_cache, {"days_old": 3}),

    # ---- 开发者缓存（v2.0） ----
    ("pip_cache", "pip 下载缓存", clean_pip_cache, {}),
    ("npm_cache", "npm 全局缓存", clean_npm_cache, {}),
    ("yarn_cache", "yarn 包缓存", clean_yarn_cache, {}),
    ("huggingface", "HuggingFace 模型缓存", clean_huggingface_cache, {}),
    ("ollama", "Ollama 本地模型", clean_ollama_models, {}),
    ("nuget", "NuGet 缓存", clean_nuget_cache, {}),

    # ---- 额外浏览器缓存（v2.0） ----
    ("firefox", "Firefox 缓存", clean_firefox_cache, {}),
    ("brave", "Brave 缓存", clean_brave_cache, {}),
    ("opera", "Opera 缓存", clean_opera_cache, {}),
    ("sogou", "搜狗浏览器缓存", clean_sogou_cache, {}),
    ("browser_360", "360 浏览器缓存", clean_360_cache, {}),

    # ---- 应用缓存（v2.0） ----
    ("bilibili", "Bilibili 缓存", clean_bilibili_cache, {}),
    ("baidunetdisk", "百度网盘缓存", clean_baidunetdisk_cache, {}),

    # ---- 系统优化（v2.3） ----
    ("dl_migrate", "下载路径迁移到D盘", clean_download_migrate, {}),
]


def parse_args():
    """解析命令行参数"""
    parser = argparse.ArgumentParser(
        description="Windows 系统垃圾清理工具 - 安全清理系统缓存和垃圾文件",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python cleaner.py                       交互式运行
  python cleaner.py --dry-run             预览不删除
  python cleaner.py --quiet --no-confirm  静默自动运行
  python cleaner.py --only temp_win --days 3   只清理 Windows\\Temp, 3天前的文件
  python cleaner.py --skip recycle,dism   跳过回收站和 DISM
  python cleaner.py --report report.txt   保存报告
        """,
    )

    parser.add_argument(
        "--dry-run", action="store_true",
        help="预览模式，只统计不删除任何文件",
    )
    parser.add_argument(
        "--quiet", "-q", action="store_true",
        help="静默模式，只输出最终汇总",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="详细模式，输出每个文件的处理细节",
    )
    parser.add_argument(
        "--skip", type=str, default="",
        help="跳过指定模块，多个用逗号分隔（可用名称见下方模块列表）",
    )
    parser.add_argument(
        "--only", type=str, default="",
        help="只运行指定模块，多个用逗号分隔",
    )
    parser.add_argument(
        "--days", type=int, default=1,
        help="只删除 N 天前的文件（默认 1，对 Prefetch/CBS/崩溃转储默认 7）",
    )
    parser.add_argument(
        "--report", type=str, default="",
        help="将报告保存到指定文件",
    )
    parser.add_argument(
        "--no-confirm", action="store_true",
        help="跳过确认提示（适合定时任务/脚本调用）",
    )
    parser.add_argument(
        "--yes", "-y", action="store_true",
        help="全自动模式：等价于 --quiet --no-confirm --days 1 的快捷方式",
    )
    parser.add_argument(
        "--profile", type=str, default="", choices=["safe", "standard", "deep"],
        help="按档位选择模块（默认 safe）：safe=纯缓存 / standard=含系统日志 / deep=含还原点与旧系统",
    )
    parser.add_argument(
        "--keep-recycle", action="store_true",
        help="保留回收站不清空（其余照常）",
    )
    parser.add_argument(
        "--recycle-all", action="store_true",
        help="清空所有驱动器的回收站（默认只清 C 盘）",
    )
    parser.add_argument(
        "--list-profiles", action="store_true",
        help="列出三档清理策略及其包含的模块",
    )
    parser.add_argument(
        "--list-modules", action="store_true",
        help="列出所有可用的清理模块",
    )
    # ---- 软件缓存体检与迁移（v3.1，不属于清理档位）----
    parser.add_argument(
        "--soft-scan", action="store_true",
        help="软件缓存体检：列出各软件缓存在哪、多大、能不能迁（只读，不动文件）",
    )
    parser.add_argument(
        "--fast", action="store_true",
        help="配合 --soft-scan：只扫白名单目录，跳过 AppData 大目录发现",
    )
    parser.add_argument(
        "--list-soft", action="store_true",
        help="列出可迁移白名单（--migrate 只能点名这里面的条目）",
    )
    parser.add_argument(
        "--migrate", nargs="?", const="", default=None, metavar="KEYS",
        help="迁移缓存到其它盘，逗号分隔；不带值则只输出计划",
    )
    parser.add_argument(
        "--migrate-root", type=str, default="",
        help="迁移目标根目录（默认自动选 D:\\AppData）",
    )
    parser.add_argument(
        "--yes-migrate", action="store_true",
        help="目录联接类不再单独二次确认（仍会走 --no-confirm 的总确认）",
    )
    return parser.parse_args()


def list_modules():
    """列出所有清理模块"""
    from cleaner.utils import Colors

    groups = [
        ("系统临时文件", ["temp_win", "temp_user", "prefetch"]),
        ("Windows 更新", ["dism", "sw_dist", "win_old", "delivery_opt", "system_restore", "old_drivers"]),
        ("浏览器缓存", ["ie_cache", "edge_cache", "chrome_cache", "qq_browser", "firefox", "brave", "opera", "sogou", "browser_360"]),
        ("系统组件", ["dns", "recycle", "cbs_logs", "win_logs", "event_logs", "crash_dump", "thumbnail", "font_cache", "defender"]),
        ("WPS Office", ["wps_backup", "wps_logs", "wps_cache", "wps_recent", "wps_temp", "wps_recovery", "wps_cloud"]),
        ("开发者缓存", ["pip_cache", "npm_cache", "yarn_cache", "huggingface", "ollama", "nuget"]),
        ("应用缓存", ["bilibili", "baidunetdisk"]),
        ("系统优化", ["dl_migrate"]),
    ]

    mod_map = {m[0]: m[1] for m in MODULES}

    print(f"\n{Colors.bold('可用的清理模块') if Colors else '可用的清理模块'}")
    print(f"{'名称':<20} {'说明':<30}")
    print("-" * 52)

    for group_name, mods in groups:
        print(f"  {Colors.cyan('[' + group_name + ']') if Colors else '  [' + group_name + ']'}")
        for name in mods:
            label = mod_map.get(name, "")
            if label:
                print(f"    {name:<18} {label}")
    print()


def list_profiles():
    """列出三档清理策略"""
    from cleaner.utils import Colors

    def c(text, color):
        return getattr(Colors, color)(text)

    mod_map = {m[0]: m[1] for m in MODULES}

    print()
    print("=" * 62)
    print("  清理档位（--profile）")
    print("=" * 62)
    for key in ("safe", "standard", "deep"):
        p = profiles.PROFILES[key]
        mark = " ← 默认" if key == profiles.DEFAULT_PROFILE else ""
        print()
        print(c(f"  [{key}] {p['label']}{mark}", "bold"))
        print(f"    {p['desc']}")
        print(c(f"    {p['risk']}", "yellow" if key == "deep" else "green"))
        if p["confirm_word"]:
            print(f"    需要二次确认：输入 {p['confirm_word']}")
        print(f"    共 {len(p['modules'])} 个模块：")
        for name in p["modules"]:
            print(f"      - {name:<14} {mod_map.get(name, '')}")

    print()
    print("-" * 62)
    print("  不进入任何档位（只能用 --only 单独指定）：")
    for name in profiles.EXCLUDED_ALWAYS:
        print(f"      - {name:<14} {mod_map.get(name, '')}")
    print()
    print("  安全护栏：")
    guard = describe_guard()
    print(f"      联接/链接穿越防护: {'已启用' if guard['reparse_protection'] else '不可用'}")
    print(f"      系统保护目录: {len(guard['system_blocked'])} 个")
    print(f"      个人目录保护: {len(guard['personal_roots'])} 个")
    print("=" * 62)
    print()


def list_soft_targets():
    """列出软件缓存白名单"""
    from cleaner.report import _pad

    root = soft_targets.default_root() or "(未找到可用目标盘)"

    print()
    print("=" * 82)
    print("  软件缓存白名单（--migrate 只能点名这里面的条目）")
    print("=" * 82)
    print(f"  目标根目录: {root}")
    print()
    print(f"  {_pad('key', 16)} {_pad('项目', 22)} {_pad('策略', 12)} 目标位置")
    print("  " + "-" * 78)
    for t in soft_targets.TARGETS:
        strat = soft_targets.STRATEGY_LABELS.get(t["strategy"], t["strategy"])
        dest = t.get("target_rel", "") or "见「how」"
        print(f"  {_pad(t['key'], 16)} {_pad(t['label'], 22)} {_pad(strat, 12)} {dest}")

    print()
    print("  说明：")
    print("    · 改环境变量 / 目录联接 —— 工具能自动执行")
    print("    · 走软件设置 —— 工具给指引，不代劳")
    print("    · 别动 —— 含书签密码或程序本体，整体搬迁会丢数据")
    print()
    print("  体检：  python cleaner.py --soft-scan")
    print("  计划：  python cleaner.py --migrate")
    print("=" * 82)
    print()


def run_migrate(args):
    """执行缓存迁移（含计划、确认、结果）"""
    keys = None
    if args.migrate:
        keys = [k.strip() for k in args.migrate.split(",") if k.strip()]

    root = args.migrate_root or soft_targets.default_root()
    plan, errors = soft_migrate.make_plan(keys, root)
    soft_migrate.print_plan(plan, errors, root)

    ready = [p for p in plan if p["ok"]]
    if not ready:
        print("  没有就绪的条目，结束。")
        print()
        return

    # 不带值 = 只出计划
    if not args.migrate:
        print("  以上只是计划。确认无误后执行：")
        print(f"    python cleaner.py --migrate {','.join(p['key'] for p in ready)}")
        print()
        return

    if args.dry_run:
        result = soft_migrate.migrate(keys, root, dry_run=True)
        soft_migrate.print_result(result)
        return

    has_junction = any(p["strategy"] == "junction" for p in ready)
    confirm_junction = args.yes_migrate

    if not args.no_confirm:
        choice = input("  确认按以上计划迁移？(y/N): ")
        if choice.lower() != "y":
            print("  已取消")
            return

        if has_junction and not confirm_junction:
            print()
            print("  其中含「目录联接」项：文件会真的搬到目标盘，C 盘原位置只留传送门。")
            print("  输入 MOVE 确认；直接回车则跳过联接类，只执行改环境变量类。")
            if input("  > ").strip().upper() == "MOVE":
                confirm_junction = True
            else:
                print("  已跳过目录联接类。")

    result = soft_migrate.migrate(keys, root, dry_run=False,
                                  confirm_junction=confirm_junction)
    soft_migrate.print_result(result)


def run_module(module_tuple, days_old, dry_run, quiet):
    """运行单个清理模块

    Args:
        module_tuple: (name, label, func, kwargs)
        days_old: 天数阈值
        dry_run: 预览模式
        quiet: 静默模式

    Returns:
        tuple: (name, label, result, error)
    """
    name, label, func, kwargs = module_tuple

    if not quiet:
        print()
        print(f"{'─' * 50}")
        print(f"  [{label}]")
        print(f"{'─' * 50}")

    try:
        # 合并 kwargs 和默认参数
        merged_kwargs = {"days_old": days_old, "dry_run": dry_run}
        merged_kwargs.update(kwargs)

        # 只传递函数接受的参数
        sig = inspect.signature(func)
        filtered_kwargs = {k: v for k, v in merged_kwargs.items() if k in sig.parameters}

        result = func(**filtered_kwargs)
        return name, label, result, None
    except Exception as e:
        logger.error(f"  [FAIL] [{label}] 清理失败: {e}")
        return name, label, None, str(e)


def main():
    """主函数"""
    args = parse_args()

    # 列出模块
    if args.list_modules:
        list_modules()
        return

    # 列出档位
    if args.list_profiles:
        list_profiles()
        return

    # 软件缓存白名单
    if args.list_soft:
        list_soft_targets()
        return

    # 软件缓存体检（只读）
    if args.soft_scan:
        rows, unknown = soft_scan.run_scan(deep=not args.fast)
        soft_scan.print_report(rows, unknown)
        return

    # 缓存迁移（迁移不是清理，独立于档位）
    if args.migrate is not None:
        if not is_admin():
            print()
            print("  [WARN] 未以管理员身份运行。")
            print("  Program Files 下的项会因权限不足受阻，用户目录下的项不受影响。")
            print()
        run_migrate(args)
        return

    # 配置日志级别
    if args.quiet:
        set_console_quiet(True)
    elif args.verbose:
        set_console_verbose(True)

    # 打印标题
    print("=" * 60)
    print("  Windows 系统垃圾清理工具 v3.0")
    print("=" * 60)

    # 检查管理员权限
    if not is_admin():
        print()
        print("  [WARN] 未以管理员身份运行!")
        print("  许多清理操作需要管理员权限，请以管理员身份重新运行此脚本。")
        print("  右键点击命令提示符/PowerShell → 以管理员身份运行")
        print()
        if not args.dry_run and not args.no_confirm:
            choice = input("  是否继续以普通权限运行？(y/N): ")
            if choice.lower() != "y":
                print("  已取消")
                return
        else:
            print("  将以普通权限继续...")
            print()

    # --yes 模式：全自动，不交互
    if args.yes:
        args.quiet = True
        args.no_confirm = True

    # 回收站范围：默认只清 C 盘，--recycle-all 才动其它盘
    set_all_drives(args.recycle_all)

    # 解析 --skip 和 --only
    skip_list = [s.strip() for s in args.skip.split(",") if s.strip()]
    only_list = [s.strip() for s in args.only.split(",") if s.strip()]

    # 决定用哪个档位
    profile_key = args.profile or profiles.DEFAULT_PROFILE
    profile_def = profiles.PROFILES[profile_key]
    allowed = set(profiles.expand(profile_key))

    # --only 优先于档位；否则按档位白名单过滤
    modules_to_run = []
    for mod in MODULES:
        name = mod[0]
        if only_list:
            if name in only_list:
                modules_to_run.append(mod)
            continue
        if name not in allowed:
            continue
        if name in skip_list:
            continue
        if args.keep_recycle and name == "recycle":
            continue
        modules_to_run.append(mod)

    # --only 里写了拼错的名字，得让用户知道，而不是静默少跑
    if only_list:
        known = {m[0] for m in MODULES}
        unknown = [n for n in only_list if n not in known]
        if unknown:
            print(f"  [WARN] 未知模块名已忽略: {', '.join(unknown)}")

    if not modules_to_run:
        print("  没有需要运行的模块。")
        return

    # 打印运行信息
    print(f"\n  运行模式: {'预览 (dry-run)' if args.dry_run else '实际清理'}")
    print(f"  清理档位: {profile_def['label']} ({profile_key}) —— {profile_def['desc']}")
    print(f"  文件天数阈值: {args.days} 天")
    print(f"  将要运行 {len(modules_to_run)} 个模块:")
    for name, label, _, _ in modules_to_run:
        print(f"    - [{profiles.profile_of(name)}] {label}")
    print()

    # 显示清理前磁盘空间
    disk_free = get_disk_free()
    print(f"  C 盘当前剩余空间: {format_size(disk_free)}")
    print()

    # 深度档的二次确认
    confirm_word = profile_def.get("confirm_word")
    if confirm_word and not args.dry_run and not args.no_confirm:
        print(f"  [警告] {profile_def['risk']}")
        print(f"  确认请完整输入 {confirm_word}，其他任意输入将取消：")
        if input("  > ").strip() != confirm_word:
            print("  已取消（未执行深度清理）")
            return
        print()

    # 确认
    if not args.dry_run and not args.no_confirm and not confirm_word:
        choice = input("  是否开始清理？(Y/n): ")
        if choice.lower() not in ("", "y", "yes"):
            print("  已取消")
            return

    # 显示回收站信息（预览模式下）
    if args.dry_run and "recycle" not in skip_list and not args.keep_recycle:
        recycle_size = get_recycle_bin_info()
        if recycle_size > 0:
            print(f"  [回收站] 估算大小: {format_size(recycle_size)}（清空后不可恢复）")
            print()

    # 初始化报告
    report = CleanupReport()

    # 记录清理前空间
    disk_before = get_disk_free()

    # 逐个运行模块
    for i, mod in enumerate(modules_to_run):
        name, label, result, error = run_module(
            mod, args.days, args.dry_run, args.quiet
        )
        report.add_module_result(name, label, result, error)

    # 打印报告
    report.print_summary(quiet=args.quiet)
    if not args.quiet:
        report.print_top(5)

    # 对比清理前后
    disk_after = get_disk_free()
    freed = disk_after - disk_before
    if freed > 0 and not args.dry_run:
        print(f"  磁盘空间变化: +{format_size(freed)}")
    elif freed < 0 and not args.dry_run:
        # 某些操作（如缩略图缓存重建）可能暂时占用更多空间
        print(f"  磁盘空间变化: {format_size(freed)}")

    # 保存报告到文件
    if args.report:
        report.save_to_file(args.report)
        print(f"\n  报告已保存到: {args.report}")

    # 静默模式下的简洁输出
    if args.quiet:
        freed_str = format_size(report.total_deleted_size)
        print(f"清理完成: 释放 {freed_str}, 耗时 {report.elapsed:.1f}s")

    print()


if __name__ == "__main__":
    main()
