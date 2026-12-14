"""回收站清空模块

通过 Windows Shell API 清空回收站。

**默认只清 C 盘**。清空回收站不可撤销，而这个工具的职责是给 C 盘腾空间，
没理由顺手把 D/E 盘里用户还可能想恢复的文件一起删掉。
需要清全部驱动器时显式调用 ``set_all_drives(True)``（CLI 参数 ``--recycle-all``）。
"""

import ctypes
from .utils import logger, format_size


# Win32 API 常量
SHERB_NOCONFIRMATION = 0x00000001  # 不显示确认对话框
SHERB_NOPROGRESSUI = 0x00000002   # 不显示进度 UI
SHERB_NOSOUND = 0x00000004         # 不播放声音

# 默认是否清空所有驱动器（False = 只清 C 盘）
_ALL_DRIVES = False


def set_all_drives(enabled):
    """设置是否清空全部驱动器的回收站"""
    global _ALL_DRIVES
    _ALL_DRIVES = bool(enabled)


def empty_recycle_bin(dry_run=False):
    """清空回收站（默认仅 C 盘）

    使用 SHEmptyRecycleBinW API，静默清空（无确认、无进度、无声音）。

    Args:
        dry_run: 是否为预览模式

    Returns:
        dict: 清理结果
    """
    scope = "所有驱动器" if _ALL_DRIVES else "C 盘"
    logger.info(f"[回收站] 清空{scope}回收站...")

    if dry_run:
        logger.info(f"  [预览] 将清空{scope}回收站（不可撤销）")
        # 无法精确预览回收站内容
        return {"deleted_count": 0, "deleted_size": 0, "skipped_count": 0, "dirs_removed": 0}

    try:
        # SHEmptyRecycleBinW(HWND, pszRootPath, dwFlags)
        # pszRootPath 传 "C:\\" 时只清该盘；传 None 清全部
        root = None if _ALL_DRIVES else "C:\\"
        result = ctypes.windll.shell32.SHEmptyRecycleBinW(
            None,          # 当前窗口句柄
            root,          # 目标驱动器
            SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND,
        )

        if result == 0:  # S_OK
            logger.info(f"  [OK] {scope}回收站已清空")
        else:
            logger.warning(f"  [FAIL] 回收站清空返回代码: {result}")

        # API 不返回释放的空间，设为 0
        return {"deleted_count": 0, "deleted_size": 0, "skipped_count": 0, "dirs_removed": 0}

    except Exception as e:
        logger.warning(f"  [FAIL] 回收站清空失败: {e}")
        return {"deleted_count": 0, "deleted_size": 0, "skipped_count": 0, "dirs_removed": 0}


def get_recycle_bin_info(all_drives=None):
    """获取回收站信息（大小等）

    Args:
        all_drives: True 统计所有驱动器；None 时跟随默认设置（仅 C 盘）

    Returns:
        int: 回收站字节大小（估算）
    """
    import os

    if all_drives is None:
        all_drives = _ALL_DRIVES

    total_size = 0
    try:
        letters = "CDEFGHIJKLMNOPQRSTUVWXYZ" if all_drives else "C"
        for drive_letter in letters:
            drive_root = f"{drive_letter}:\\"
            if not os.path.exists(drive_root):
                continue

            recycle_path = os.path.join(drive_root, "$Recycle.Bin")
            if not os.path.exists(recycle_path):
                continue

            try:
                for root, dirs, files in os.walk(recycle_path):
                    for f in files:
                        fp = os.path.join(root, f)
                        try:
                            total_size += os.path.getsize(fp)
                        except OSError:
                            pass
            except OSError:
                pass

    except Exception:
        pass

    return total_size
