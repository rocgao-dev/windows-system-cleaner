"""安全护栏

所有删除操作的前置防线。三条规则：

1. **绝不穿越目录联接 / 符号链接**
   Windows 的 junction 看起来就是普通目录，``os.walk`` 很容易走进去。
   一旦有人在 ``C:\\Users\\x\\AppData\\Roaming\\Tencent\\xwechat`` 建了指向
   ``D:\\Tencent\\xwechat`` 的联接，递归删除 C 盘那个"目录"就等于删 D 盘的真实数据。
   这里用 Win32 ``GetFileAttributesW`` 检查 ``FILE_ATTRIBUTE_REPARSE_POINT``，
   命中即跳过 —— 比 Python 的 ``os.path.islink`` 更可靠（后者对 junction 的行为随版本变化）。

2. **受保护路径永不删除**
   盘符根、盘符下的一级目录、System32 / WinSxS / Program Files、
   用户桌面 / 文档 / 图片 / 视频 / 音乐 / 下载，一律拒绝。

3. **拒绝操作用户主目录自身**
   ``C:\\Users\\Administrator`` 是受保护目录的祖先，任何"清理"它都是误操作。
"""

import os
import ctypes

# ---------------------------------------------------------------------------
# Win32 常量与 API
# ---------------------------------------------------------------------------

FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF

try:
    _GetFileAttributesW = ctypes.windll.kernel32.GetFileAttributesW
    _GetFileAttributesW.argtypes = [ctypes.c_wchar_p]
    _GetFileAttributesW.restype = ctypes.c_uint32
except Exception:  # 非 Windows 环境（跑单元测试时）
    _GetFileAttributesW = None


def get_file_attributes(path):
    """返回 Win32 文件属性位；失败返回 INVALID_FILE_ATTRIBUTES"""
    if _GetFileAttributesW is None:
        return INVALID_FILE_ATTRIBUTES
    try:
        return _GetFileAttributesW(path)
    except Exception:
        return INVALID_FILE_ATTRIBUTES


def is_reparse_point(path):
    """判断路径是否为重解析点（目录联接 junction / 符号链接 / 挂载点）

    Args:
        path: 待检测路径

    Returns:
        bool: 是重解析点返回 True
    """
    attr = get_file_attributes(path)
    if attr == INVALID_FILE_ATTRIBUTES:
        return False
    return bool(attr & FILE_ATTRIBUTE_REPARSE_POINT)


# ---------------------------------------------------------------------------
# 受保护路径
# ---------------------------------------------------------------------------

def _norm(path):
    """统一规范化：绝对路径 + 去掉尾部分隔符 + 小写（Windows 不区分大小写）"""
    if not path:
        return ""
    try:
        return os.path.normcase(os.path.normpath(os.path.abspath(path)))
    except Exception:
        return os.path.normcase(path)


def _system_blocked():
    """系统核心目录：永不删除，也不删除其下任何内容"""
    windir = os.environ.get("WINDIR", r"C:\Windows")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pd = os.environ.get("ProgramData", r"C:\ProgramData")
    return [
        os.path.join(windir, "System32"),
        os.path.join(windir, "SysWOW64"),
        os.path.join(windir, "WinSxS"),
        os.path.join(windir, "Fonts"),
        os.path.join(windir, "assembly"),
        os.path.join(windir, "Boot"),
        os.path.join(windir, "servicing"),
        os.path.join(windir, "System32", "config"),
        os.path.join(windir, "System32", "drivers"),
        pf,
        pf86,
        # ProgramData 整体不封锁（WER / Defender 缓存就在里面），只封真正的核心子目录
        os.path.join(pd, "Microsoft", "Crypto"),
        os.path.join(pd, "Microsoft", "Windows", "System32"),
        os.path.join(pd, "Microsoft", "Windows", "AppRepository"),
        r"C:\System Volume Information",
        r"C:\Recovery",
        r"C:\Boot",
    ]


def _personal_roots():
    """个人数据目录：永远不自动删除，避免把文档当缓存清掉"""
    up = os.environ.get("USERPROFILE", "")
    pub = os.environ.get("PUBLIC", r"C:\Users\Public")
    names = ["Desktop", "Documents", "Pictures", "Videos", "Music",
             "Downloads", "OneDrive", "Favorites", "Saved Games"]
    roots = []
    for base in (up, pub):
        if not base:
            continue
        for n in names:
            roots.append(os.path.join(base, n))
    return roots


# 进程内缓存，避免每次检查都重建列表
_blocked_cache = None
_personal_cache = None


def _blocked_norm():
    global _blocked_cache
    if _blocked_cache is None:
        _blocked_cache = [_norm(p) for p in _system_blocked()]
    return _blocked_cache


def _personal_norm():
    global _personal_cache
    if _personal_cache is None:
        _personal_cache = [_norm(p) for p in _personal_roots()]
    return _personal_cache


def check_target(path, allow_reparse=False):
    """删除前的目标校验

    Args:
        path: 准备删除的目录 / 文件
        allow_reparse: 是否允许目标本身是联接（默认不允许）

    Returns:
        tuple[bool, str]: (是否允许, 拒绝原因)
    """
    if not path or not str(path).strip():
        return False, "空路径"

    p = _norm(path)
    drive, tail = os.path.splitdrive(p)

    if not tail or tail.strip("\\/") == "":
        return False, "拒绝对驱动器根目录操作"

    parts = [x for x in tail.replace("/", "\\").split("\\") if x]
    if len(parts) < 2:
        return False, "拒绝操作盘符下的一级目录（如 C:\\Foo）"

    if not allow_reparse and is_reparse_point(path):
        return False, "目标是目录联接/符号链接，拒绝穿越"

    for blocked in _blocked_norm():
        if p == blocked or p.startswith(blocked + os.sep):
            return False, "位于系统保护目录内"

    for personal in _personal_norm():
        if p == personal or p.startswith(personal + os.sep):
            return False, "位于个人文档目录内（桌面/文档/图片/视频/音乐/下载）"

    profile = os.environ.get("USERPROFILE", "")
    if profile:
        prof = _norm(profile)
        if p == prof or prof.startswith(p + os.sep):
            return False, "目标是用户主目录或其祖先目录"

    users_root = r"C:\Users"
    if p == _norm(users_root) or p == _norm(r"C:\Windows"):
        return False, "目标是系统级容器目录"

    return True, ""


def describe_guard():
    """返回护栏摘要（用于自检 / --list-profiles 展示）"""
    return {
        "system_blocked": _system_blocked(),
        "personal_roots": _personal_roots(),
        "reparse_protection": _GetFileAttributesW is not None,
    }
