# AI生成
r"""下载路径迁移模块

将系统默认下载路径从 C 盘迁移到 D 盘，通过修改注册表实现。

注册表位置:
    HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders
    HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders
    值名: {374DE290-123F-4565-9164-39C4925E467B}  (Downloads 的 KnownFolderID)
"""

import os
import shutil
import winreg

from cleaner.utils import logger, format_size

# Downloads 文件夹的 KnownFolderID（注册表值名）
DOWNLOADS_REG_VALUE = r"{374DE290-123F-4565-9164-39C4925E467B}"

# 注册表路径
USER_SHELL_FOLDERS = (
    winreg.HKEY_CURRENT_USER,
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
)
SHELL_FOLDERS = (
    winreg.HKEY_CURRENT_USER,
    r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
)

# 默认路径
DEFAULT_SOURCE = os.path.join(os.environ.get("USERPROFILE", r"C:\Users\Administrator"), "Downloads")
DEFAULT_TARGET = r"D:\Users\Administrator\Downloads"


def _read_reg(root, subkey, value_name):
    """读取注册表字符串值，失败返回 None"""
    try:
        with winreg.OpenKey(root, subkey) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return val
    except (FileNotFoundError, OSError):
        return None


def _write_reg(root, subkey, value_name, value):
    """写入注册表字符串值"""
    with winreg.OpenKey(root, subkey, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, value)


def _notify_shell():
    """通知 Shell 路径已变更，使更改立即生效"""
    import ctypes
    # SHChangeNotify: SHCNE_ASSOCCHANGES = 0x08000000, SHCNF_IDLIST = 0x0000
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x0000, None, None)
    except OSError:
        pass


def migrate_download_path(
    source=DEFAULT_SOURCE,
    target=DEFAULT_TARGET,
    move_files=True,
    dry_run=False,
):
    """迁移下载路径

    Args:
        source: 原始下载目录路径
        target: 目标下载目录路径
        move_files: 是否移动已有文件到新路径
        dry_run: 预览模式，只统计不执行

    Returns:
        dict: {
            "source": 原路径,
            "target": 新路径,
            "moved_files": 移动文件数,
            "moved_size": 移动字节数,
            "registry_updated": 注册表是否已更新,
        }
    """
    result = {
        "source": source,
        "target": target,
        "moved_files": 0,
        "moved_size": 0,
        "registry_updated": False,
    }

    print(f"  原路径: {source}")
    print(f"  新路径: {target}")

    # 1. 创建目标目录
    if not dry_run:
        os.makedirs(target, exist_ok=True)
        print(f"  [OK] 目标目录已就绪: {target}")
    else:
        print(f"  [预览] 将创建目标目录: {target}")

    # 2. 移动已有文件
    if move_files and os.path.isdir(source):
        items = os.listdir(source)
        if items:
            print(f"  源目录有 {len(items)} 个项目")
            for item in items:
                src_path = os.path.join(source, item)
                dst_path = os.path.join(target, item)

                if os.path.exists(dst_path):
                    print(f"    [跳过] 已存在: {item}")
                    continue

                if dry_run:
                    if os.path.isfile(src_path):
                        result["moved_size"] += os.path.getsize(src_path)
                    result["moved_files"] += 1
                    print(f"    [预览] 将移动: {item}")
                    continue

                try:
                    if os.path.isfile(src_path):
                        size = os.path.getsize(src_path)
                        shutil.move(src_path, dst_path)
                        result["moved_size"] += size
                    else:
                        shutil.move(src_path, dst_path)
                    result["moved_files"] += 1
                    print(f"    [OK] 已移动: {item}")
                except (OSError, shutil.Error) as e:
                    print(f"    [FAIL] 移动失败: {item} - {e}")
                    logger.error(f"移动文件失败 {src_path}: {e}")

            if result["moved_files"]:
                print(f"  共移动 {result['moved_files']} 个项目, {format_size(result['moved_size'])}")
        else:
            print(f"  源目录为空，无需移动文件")
    elif move_files:
        print(f"  源目录不存在，跳过文件移动")

    # 3. 修改注册表
    if not dry_run:
        try:
            # User Shell Folders（使用环境变量格式 %USERPROFILE%）
            _write_reg(USER_SHELL_FOLDERS[0], USER_SHELL_FOLDERS[1],
                       DOWNLOADS_REG_VALUE, target)
            # Shell Folders（使用绝对路径）
            _write_reg(SHELL_FOLDERS[0], SHELL_FOLDERS[1],
                       DOWNLOADS_REG_VALUE, target)

            result["registry_updated"] = True
            print(f"  [OK] 注册表已更新")
            print(f"    User Shell Folders -> {target}")
            print(f"    Shell Folders -> {target}")

            # 通知 Shell 刷新
            _notify_shell()
            print(f"  [OK] 已通知系统刷新路径")

        except OSError as e:
            print(f"  [FAIL] 注册表更新失败: {e}")
            logger.error(f"注册表更新失败: {e}")
    else:
        print(f"  [预览] 将更新注册表:")
        print(f"    User Shell Folders -> {target}")
        print(f"    Shell Folders -> {target}")

    return result


def clean_download_migrate(dry_run=False, **kwargs):
    """清理模块接口：迁移下载路径

    作为 cleaner.py MODULES 中的标准模块入口。
    """
    print()
    print("  >>> 下载路径迁移: C 盘 -> D 盘")
    print()

    # 检查当前注册表值
    current = _read_reg(USER_SHELL_FOLDERS[0], USER_SHELL_FOLDERS[1], DOWNLOADS_REG_VALUE)
    if current:
        print(f"  当前下载路径: {current}")

    result = migrate_download_path(
        source=DEFAULT_SOURCE,
        target=DEFAULT_TARGET,
        move_files=True,
        dry_run=dry_run,
    )

    # 返回标准格式供 report 使用
    return {
        "deleted_count": result["moved_files"],
        "deleted_size": result["moved_size"],
        "scanned_count": result["moved_files"],
        "message": f"迁移 {result['moved_files']} 个文件, "
                   f"注册表{'已更新' if result['registry_updated'] else '未更新'}",
    }
