"""公共工具函数"""

import os
import sys
import stat
import shutil
import ctypes
import logging
from datetime import datetime, timedelta

from .safety import check_target, is_reparse_point

# ---------------------------------------------------------------------------
# 日志：固定在脚本目录，并做大小轮转
# ---------------------------------------------------------------------------
# 原来用相对路径 "cleaner.log"，日志位置取决于工作目录，从别的目录调用时
# 会散落到各处；且从不轮转，实测一个日志能涨到 34MB。这里改为：
#   - 始终写在项目根目录（cleaner/ 的上一级）
#   - 超过 5MB 自动轮转为 cleaner.log.1 / .2
LOG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cleaner.log"
)
LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUPS = 2


def rotate_log(path=LOG_PATH, max_bytes=LOG_MAX_BYTES, backups=LOG_BACKUPS):
    """日志超过阈值时轮转，避免无限增长"""
    try:
        if not os.path.exists(path) or os.path.getsize(path) <= max_bytes:
            return False
        for i in range(backups - 1, 0, -1):
            src, dst = f"{path}.{i}", f"{path}.{i + 1}"
            if os.path.exists(src):
                if os.path.exists(dst):
                    os.remove(dst)
                os.replace(src, dst)
        oldest = f"{path}.1"
        if os.path.exists(oldest):
            os.remove(oldest)
        os.replace(path, oldest)
        return True
    except OSError:
        return False


rotate_log()

# 设置日志
logger = logging.getLogger("cleaner")
logger.setLevel(logging.DEBUG)
logger.propagate = False

# 避免重复运行（测试/重复导入）时叠加 handler
if not logger.handlers:
    # 控制台输出
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter("%(message)s")
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # 文件日志
    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)
else:
    console_handler = next(
        (h for h in logger.handlers if isinstance(h, logging.StreamHandler)
         and not isinstance(h, logging.FileHandler)),
        logger.handlers[0],
    )


def is_admin():
    """检查是否以管理员权限运行"""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def get_size(path):
    """计算文件或目录的大小（字节）

    Args:
        path: 文件或目录路径

    Returns:
        int: 大小（字节），路径不存在返回 0
    """
    if not os.path.exists(path):
        return 0

    if os.path.isfile(path):
        try:
            return os.path.getsize(path)
        except OSError:
            return 0

    total = 0
    try:
        for dirpath, dirnames, filenames in os.walk(path):
            for f in filenames:
                fp = os.path.join(dirpath, f)
                try:
                    if os.path.exists(fp):
                        total += os.path.getsize(fp)
                except OSError:
                    pass
    except OSError:
        pass
    return total


def format_size(size_bytes):
    """将字节数转换为可读的格式

    Args:
        size_bytes: 字节数

    Returns:
        str: 格式化后的大小字符串
    """
    if size_bytes == 0:
        return "0 B"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    size = float(size_bytes)
    while size >= 1024 and i < len(units) - 1:
        size /= 1024
        i += 1
    return f"{size:.2f} {units[i]}"


def get_disk_free(path="C:\\"):
    """获取磁盘剩余空间

    Args:
        path: 磁盘路径，默认 C 盘

    Returns:
        int: 剩余空间（字节）
    """
    try:
        usage = shutil.disk_usage(path)
        return usage.free
    except OSError:
        return 0


def get_disk_total(path="C:\\"):
    """获取磁盘总空间"""
    try:
        usage = shutil.disk_usage(path)
        return usage.total
    except OSError:
        return 0


def is_file_locked(filepath):
    """检测文件是否被锁定（正在使用）

    Args:
        filepath: 文件路径

    Returns:
        bool: 被锁定返回 True
    """
    try:
        if not os.path.exists(filepath):
            return False
        # 尝试以独占模式打开文件
        fd = os.open(filepath, os.O_RDONLY | os.O_EXCL)
        os.close(fd)
        return False
    except OSError:
        return True


def safe_delete(filepath, dry_run=False):
    """安全删除单个文件

    Args:
        filepath: 文件路径
        dry_run: 是否为预览模式

    Returns:
        tuple: (是否成功, 文件大小(字节))
    """
    try:
        if not os.path.exists(filepath):
            return False, 0

        size = os.path.getsize(filepath)

        if dry_run:
            logger.debug(f"[DRY-RUN] 将删除文件: {filepath} ({format_size(size)})")
            return True, size

        # 先尝试移除只读属性
        try:
            os.chmod(filepath, stat.S_IWRITE)
        except OSError:
            pass

        os.remove(filepath)
        logger.debug(f"已删除文件: {filepath} ({format_size(size)})")
        return True, size

    except PermissionError:
        logger.debug(f"跳过（权限不足/文件占用）: {filepath}")
        return False, 0
    except OSError as e:
        logger.debug(f"跳过（{e}）: {filepath}")
        return False, 0


def safe_rmtree(dirpath, days_old=1, dry_run=False, skip_extensions=None,
                respect_guard=True):
    """安全删除目录中的所有文件和子目录

    三重保护：
      1. 目标本身过一遍护栏（驱动器根 / 系统目录 / 个人目录 / 联接一律拒绝）
      2. 遍历时跳过所有目录联接与符号链接，绝不穿越到别的卷
      3. 只删超过 days_old 天未修改的文件，占用中的文件自动跳过

    Args:
        dirpath: 目录路径
        days_old: 只删除超过多少天未修改的文件（默认 1 天）
        dry_run: 是否为预览模式
        skip_extensions: 跳过的文件扩展名集合（如 {'.lock'}）
        respect_guard: 是否执行护栏校验（内部测试可关掉）

    Returns:
        dict: {'deleted_count', 'deleted_size', 'skipped_count', 'dirs_removed',
               'skipped_reparse', 'blocked', 'block_reason'}
    """
    if skip_extensions is None:
        skip_extensions = set()

    result = {
        "deleted_count": 0,
        "deleted_size": 0,
        "skipped_count": 0,
        "dirs_removed": 0,
        "skipped_reparse": 0,
        "blocked": False,
        "block_reason": "",
    }

    if not os.path.exists(dirpath):
        return result

    # ---- 护栏 1：目标合法性 ----
    if respect_guard:
        ok, reason = check_target(dirpath)
        if not ok:
            logger.warning(f"  [护栏] 已跳过 {dirpath} —— {reason}")
            result["blocked"] = True
            result["block_reason"] = reason
            return result

    cutoff_timestamp = (datetime.now() - timedelta(days=days_old)).timestamp()

    # 收集要删除的文件和目录
    files_to_delete = []
    dirs_to_delete = []

    try:
        # topdown=True 才能裁剪 dirs；用后序反转处理目录删除
        for root, dirs, files in os.walk(dirpath, topdown=True):
            # ---- 护栏 2：剔除联接/链接目录，避免穿越到其它盘 ----
            kept_dirs = []
            for name in dirs:
                full = os.path.join(root, name)
                if is_reparse_point(full):
                    result["skipped_reparse"] += 1
                    logger.debug(f"跳过联接/链接目录（不穿越）: {full}")
                    continue
                kept_dirs.append(name)
                dirs_to_delete.append(full)
            dirs[:] = kept_dirs

            for name in files:
                filepath = os.path.join(root, name)

                # 跳过特定扩展名
                ext = os.path.splitext(name)[1].lower()
                if ext in skip_extensions:
                    result["skipped_count"] += 1
                    continue

                try:
                    if os.path.getmtime(filepath) > cutoff_timestamp:
                        # 文件太新，跳过
                        result["skipped_count"] += 1
                        continue
                except OSError:
                    pass

                files_to_delete.append(filepath)

    except OSError as e:
        logger.debug(f"遍历目录失败: {dirpath} - {e}")
        return result

    # 删除文件
    for filepath in files_to_delete:
        success, size = safe_delete(filepath, dry_run=dry_run)
        if success:
            result["deleted_count"] += 1
            result["deleted_size"] += size
        else:
            result["skipped_count"] += 1

    # 自底向上删除空目录（topdown 收集为先序，反转即后序）
    for full in reversed(dirs_to_delete):
        if not os.path.exists(full):
            continue
        try:
            if dry_run:
                if not os.listdir(full):
                    result["dirs_removed"] += 1
            else:
                os.rmdir(full)
                result["dirs_removed"] += 1
                logger.debug(f"已删除空目录: {full}")
        except OSError:
            pass  # 目录非空，跳过

    return result


def _empty_result():
    """空结果模板（保持所有调用方拿到的键一致）"""
    return {
        "deleted_count": 0,
        "deleted_size": 0,
        "skipped_count": 0,
        "dirs_removed": 0,
        "skipped_reparse": 0,
        "blocked": False,
        "block_reason": "",
    }


def safe_remove_file_or_dir(path, days_old=1, dry_run=False):
    """安全删除文件或目录（自动判断类型）

    Args:
        path: 文件或目录路径
        days_old: 针对目录内的文件，只删除超过多少天未修改的
        dry_run: 是否为预览模式

    Returns:
        dict: 与 safe_rmtree 相同格式
    """
    if not os.path.exists(path):
        return _empty_result()

    if os.path.isfile(path):
        success, size = safe_delete(path, dry_run=dry_run)
        result = _empty_result()
        result["deleted_count"] = 1 if success else 0
        result["deleted_size"] = size if success else 0
        result["skipped_count"] = 0 if success else 1
        return result

    return safe_rmtree(path, days_old=days_old, dry_run=dry_run)


def set_console_quiet(quiet=True):
    """设置控制台日志级别

    Args:
        quiet: True 时只输出 WARNING 及以上
    """
    if quiet:
        console_handler.setLevel(logging.WARNING)
    else:
        console_handler.setLevel(logging.INFO)


def set_console_verbose(verbose=True):
    """设置控制台日志为详细模式

    Args:
        verbose: True 时输出 DEBUG 及以上
    """
    if verbose:
        console_handler.setLevel(logging.DEBUG)
    else:
        console_handler.setLevel(logging.INFO)


# ---------------------------------------------------------------------------
# 彩色输出支持
# ---------------------------------------------------------------------------

class Colors:
    """ANSI 颜色常量，自动检测并启用 Windows 终端彩色输出"""
    _enabled = None

    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    BOLD = "\033[1m"
    RESET = "\033[0m"

    @classmethod
    def _enable(cls):
        """启用 Windows 10+ ANSI 支持"""
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(
                kernel32.GetStdHandle(-11),
                0x0004 | 0x0001 | 0x0002 | 0x0008,
            )
            cls._enabled = True
        except Exception:
            cls._enabled = False

    @classmethod
    def colorize(cls, text, color):
        if cls._enabled is None:
            cls._enable()
        if cls._enabled:
            return f"{color}{text}{cls.RESET}"
        return text

    @classmethod
    def green(cls, text):
        return cls.colorize(text, cls.GREEN)

    @classmethod
    def yellow(cls, text):
        return cls.colorize(text, cls.YELLOW)

    @classmethod
    def red(cls, text):
        return cls.colorize(text, cls.RED)

    @classmethod
    def cyan(cls, text):
        return cls.colorize(text, cls.CYAN)

    @classmethod
    def bold(cls, text):
        return cls.colorize(text, cls.BOLD)


# ---------------------------------------------------------------------------
# 清理模块通用装饰器 — 自动处理：日志 -> 量大小 -> safe_rmtree -> 报告结果
# ---------------------------------------------------------------------------

def clean_module(label, days_old=None, skip_extensions=None):
    """装饰器：将返回路径列表的函数包装为标准清理模块

    用法:
        @clean_module("pip 缓存", days_old=1)
        def clean_pip_cache(dry_run=False):
            return ["path/to/cache"]

    Args:
        label: 模块中文标签
        days_old: 默认天数阈值（None 表示由 CLI --days 控制）
        skip_extensions: 跳过的文件扩展名集合
    """
    def decorator(func):
        import functools

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            dry_run = kwargs.get("dry_run", False)
            days = kwargs.get("days_old", days_old or 1)
            use_days = days_old if days_old is not None else days

            paths = func(*args, **kwargs)

            if not paths:
                logger.info(f"[{label}] 无需清理")
                return _empty_result()

            total = _empty_result()

            if isinstance(paths, (str, bytes)):
                paths = [paths]

            for path in paths:
                if not os.path.exists(path):
                    continue

                logger.info(f"[{label}] 清理: {path}")
                size_before = get_size(path)
                if size_before > 0:
                    logger.info(f"  当前大小: {format_size(size_before)}")

                result = safe_rmtree(path, days_old=use_days, dry_run=dry_run,
                                     skip_extensions=skip_extensions or set())
                for key in total:
                    if isinstance(result.get(key), (int, float)):
                        total[key] += result[key]
                if result.get("blocked"):
                    total["blocked"] = True
                    total["block_reason"] = result.get("block_reason", "")

                if not dry_run:
                    size_after = get_size(path)
                    logger.info(f"  清理前: {format_size(size_before)}, "
                                f"清理后: {format_size(size_after)}")
                else:
                    logger.info(f"  [预览] 将释放: {format_size(result['deleted_size'])}")

            if total["skipped_reparse"] > 0:
                logger.info(f"[{label}] 跳过 {total['skipped_reparse']} 个联接/链接目录（不穿越）")

            if total["deleted_size"] > 0 or total["deleted_count"] > 0:
                logger.info(f"[{label}] 小计: 删除 {total['deleted_count']} 个文件, "
                            f"释放 {format_size(total['deleted_size'])}")

            return total
        return wrapper
    return decorator
