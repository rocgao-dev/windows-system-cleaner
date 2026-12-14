"""软件缓存体检

**只读**。它只做三件事：找到路径、算出体积、给出建议 —— 一个文件都不动。

为什么要单独做一个体检，而不是直接给迁移功能：

C 盘上 ``AppData\\Local`` 里几十个目录，名字看不出哪个能搬。很多人凭目录名
猜，把 ``Doubao``（含聊天数据）、``Chrome\\User Data``（含书签密码）整个搬走，
结果账号丢了、聊天记录找不到。先把"哪儿大、能不能搬、怎么搬"摆出来看清楚，
再决定动不动手，这才是安全顺序。

尺寸统计有一处必须小心：**不能穿越目录联接**。如果某个目录已经是 C→D 的联接，
再递归统计就等于把 D 盘的数据算成 C 盘占用，结论会完全反过来。
"""

import os
import unicodedata

from .safety import is_reparse_point
from .utils import format_size
from . import soft_targets

# ---------------------------------------------------------------------------
# 表格对齐（与 report.py 同一套规则：中文按 2 列宽）
# ---------------------------------------------------------------------------

def _dw(text):
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in str(text))


def _pad(text, width, align="left"):
    text = str(text)
    gap = max(width - _dw(text), 0)
    return (" " * gap + text) if align == "right" else (text + " " * gap)


# ---------------------------------------------------------------------------
# 路径与体积
# ---------------------------------------------------------------------------

def system_drive():
    """系统盘符，形如 ``C:``"""
    return os.environ.get("SystemDrive", "C:")


def read_link_target(path):
    """读出联接/符号链接指向哪里

    Returns:
        str: 目标路径（已去掉 ``\\\\?\\`` 前缀）；读不出返回空字符串
    """
    try:
        raw = os.readlink(path)
    except (OSError, AttributeError, ValueError):
        return ""
    for prefix in ("\\\\?\\UNC\\", "\\\\?\\"):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
            break
    return raw


def dir_size_no_reparse(path):
    """统计目录体积，遇联接/符号链接整棵跳过

    这不是优化，是正确性问题：统计一个 C→D 的联接时若跟进目标，
    会把 D 盘的数据算进 C 盘，结论直接反了。

    Returns:
        tuple[int, int]: (字节数, 跳过的联接数)
    """
    if not path or not os.path.exists(path):
        return 0, 0

    if os.path.isfile(path):
        try:
            return os.path.getsize(path), 0
        except OSError:
            return 0, 0

    total = 0
    skipped = 0
    for root, dirs, files in os.walk(path, topdown=True):
        kept = []
        for name in dirs:
            full = os.path.join(root, name)
            if is_reparse_point(full):
                skipped += 1
                continue
            kept.append(name)
        dirs[:] = kept

        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total, skipped


def probe(target):
    """探测单个白名单条目

    Returns:
        dict: {'key','label','path','state','size','link_to','strategy','how',
               'note','note_target','skipped_reparse'}
        state: missing / migrated / on_other / on_c
    """
    path = soft_targets.resolve_paths(target)
    row = {
        "key": target["key"],
        "label": target["label"],
        "path": path,
        "state": "missing",
        "size": 0,
        "link_to": "",
        "strategy": target["strategy"],
        "how": target.get("how", ""),
        "note": target.get("note", ""),
        "note_target": "",
        "skipped_reparse": 0,
    }

    if not path:
        # 未安装时也告诉用户去哪儿看（Program Files 类目录可能没装）
        row["path"] = soft_targets.first_path(target)
        return row

    if is_reparse_point(path):
        row["state"] = "migrated"
        row["link_to"] = read_link_target(path)
        return row

    drive = os.path.splitdrive(os.path.abspath(path))[0].upper()
    row["state"] = "on_c" if drive == system_drive().upper() else "on_other"

    size, skipped = dir_size_no_reparse(path)
    row["size"] = size
    row["skipped_reparse"] = skipped
    return row


# ---------------------------------------------------------------------------
# 动态发现：白名单之外的"大户"
# ---------------------------------------------------------------------------

def _scan_children(base, min_size, limit, progress=None):
    """列出某目录下超过体积阈值的一级子目录"""
    found = []
    if not base or not os.path.isdir(base):
        return found
    try:
        entries = list(os.scandir(base))
    except OSError:
        return found

    for e in entries:
        if not e.is_dir(follow_symlinks=False):
            continue
        if is_reparse_point(e.path):
            found.append({
                "name": e.name,
                "path": e.path,
                "size": 0,
                "is_link": True,
            })
            continue
        if progress:
            progress(e.name)
        size, _ = dir_size_no_reparse(e.path)
        if size >= min_size:
            found.append({"name": e.name, "path": e.path, "size": size, "is_link": False})

    found.sort(key=lambda x: x["size"], reverse=True)
    return found[:limit]


def discover_unknown(min_size=200 * 1024 ** 2, limit=10, progress=None):
    """找出白名单没覆盖的大目录（只报告，不参与迁移）

    Args:
        min_size: 体积门槛（默认 200MB）
        limit: 每个根目录最多返回几条
        progress: 回调，参数为正在统计的目录名

    Returns:
        list[dict]: [{'name','path','size','is_link'}]
    """
    known = {}
    for t in soft_targets.TARGETS:
        p = soft_targets.resolve_paths(t)
        if p:
            known[os.path.normcase(os.path.abspath(p))] = p

    results = []
    for env in ("LOCALAPPDATA", "APPDATA"):
        base = os.environ.get(env, "")
        rows = _scan_children(base, min_size, limit * 2, progress=progress)
        for r in rows:
            norm = os.path.normcase(os.path.abspath(r["path"]))
            # 白名单目录本身或其子目录，说明已覆盖
            if any(norm == k or norm.startswith(k + os.sep) for k in known):
                continue
            # 白名单目录在这个候选目录下面 → 部分覆盖（比如 JianyingPro 里
            # 只有 User Data 在白名单，Apps 不在），要标出来，否则用户会误以为
            # 整个目录都能搬
            r["covered"] = [
                os.path.basename(known[k]) for k in known if k.startswith(norm + os.sep)
            ]
            results.append(r)

    results.sort(key=lambda x: x["size"], reverse=True)
    return results[:limit]


# ---------------------------------------------------------------------------
# 输出
# ---------------------------------------------------------------------------

def _state_text(row):
    if row["state"] == "missing":
        return "未安装"
    if row["state"] == "migrated":
        return "已迁移"
    if row["state"] == "on_other":
        return "在其他盘"
    return "在 C 盘"


def _advice(row):
    """给出这一条该怎么做（一句话）"""
    s = row["strategy"]
    if row["state"] == "missing":
        return "—"
    if row["state"] == "migrated":
        return "无需处理"
    if s == "never":
        return "别动"
    if s == "official":
        return "只能走软件设置"
    if row["state"] == "on_other":
        return "本来就在别的盘"
    if s == "config":
        return "可迁（改环境变量）"
    return "可迁（目录联接）"


def print_report(rows, unknown=None, quiet=False):
    """打印体检结果

    Args:
        rows: probe() 结果列表
        unknown: discover_unknown() 结果（可为 None）
    """
    from .utils import Colors

    print()
    print("=" * 78)
    print("  软件缓存与数据目录体检（只读，不修改任何文件）")
    print("=" * 78)
    print()

    header = (f"  {_pad('项目', 24)} {_pad('占用', 10, 'right')}  "
              f"{_pad('现状', 10)} {_pad('建议', 18)}")
    print(header)
    print("  " + "-" * 74)

    on_c_total = 0
    migrated_total = 0
    migratable_total = 0

    for row in rows:
        size_str = format_size(row["size"]) if row["size"] > 0 else "-"
        print(f"  {_pad(row['label'], 24)} {_pad(size_str, 10, 'right')}  "
              f"{_pad(_state_text(row), 10)} {_pad(_advice(row), 18)}")

        if row["state"] == "on_c":
            on_c_total += row["size"]
            if row["strategy"] in ("config", "junction"):
                migratable_total += row["size"]
        elif row["state"] == "migrated":
            migrated_total += row["size"]

    print("  " + "-" * 74)
    moved_count = len([r for r in rows if r["state"] == "migrated"])
    other_count = len([r for r in rows if r["state"] == "on_other"])
    print(f"  在 C 盘合计: {format_size(on_c_total)}    "
          f"其中可迁: {format_size(migratable_total)}    "
          f"已迁走: {moved_count} 项    本就在别的盘: {other_count} 项")
    print()

    # 已迁移的，把目标位置标出来
    moved = [r for r in rows if r["state"] == "migrated" and r["link_to"]]
    if moved:
        print("  已建立联接的位置：")
        for r in moved:
            print(f"    {r['label']:<22} {r['path']}")
            print(f"    {'':<22} -> {r['link_to']}")
        print()

    # 未安装 / 需特殊处理的
    special = [r for r in rows if r["state"] in ("missing",) and r["path"]]
    if special and not quiet:
        print("  未在本机找到（路径供参考）：")
        for r in special:
            print(f"    {r['label']:<22} {r['path']}")
        print()

    if unknown:
        print("  " + "-" * 74)
        print("  白名单之外的大目录（只报告，工具不会动）：")
        print()
        print(f"    {_pad('目录', 30)} {_pad('占用', 10, 'right')}  说明")
        print("    " + "-" * 70)
        for u in unknown:
            size_str = "已是联接" if u["is_link"] else format_size(u["size"])
            if u["is_link"]:
                hint = "已是联接，说明已迁走"
            elif u.get("covered"):
                hint = "其中 " + "、".join(u["covered"]) + " 已在白名单（其余不在）"
            else:
                hint = "不在白名单，判断后再说"
            print(f"    {_pad(u['name'], 30)} {_pad(size_str, 10, 'right')}  {hint}")
        print()

    # 收尾提示
    print("=" * 78)
    print("  说明：")
    print("    · 改环境变量：软件下次启动才认新位置，已运行的进程不受影响")
    print("    · 目录联接：应用看到的位置不变，实际读写落在目标盘")
    print("    · 走软件设置：工具不代劳，请在对应软件的设置里操作")
    print("    · 「别动」的项：含书签密码或程序本体，整体搬迁会丢数据")
    print()
    print("  要迁移可执行：  python cleaner.py --migrate pip,npm,wechat")
    print("  只看不搬：      python cleaner.py --migrate pip --dry-run")
    print("=" * 78)
    print()


def run_scan(deep=True, min_size=200 * 1024 ** 2, limit=10):
    """执行完整体检

    Args:
        deep: 是否做动态发现（扫 AppData 下的大目录，较慢）
        min_size: 动态发现的体积门槛
        limit: 动态发现条数上限

    Returns:
        tuple[list, list]: (白名单探测结果, 白名单外的大目录)
    """
    rows = []
    print("  正在统计白名单目录体积，请稍候…")
    for t in soft_targets.TARGETS:
        if t["strategy"] == "official" and not t.get("paths"):
            # Adobe 暂存盘这类没有固定路径的，直接跳过统计
            rows.append({
                "key": t["key"], "label": t["label"], "path": "",
                "state": "missing", "size": 0, "link_to": "",
                "strategy": t["strategy"], "how": t.get("how", ""),
                "note": t.get("note", ""), "note_target": "", "skipped_reparse": 0,
            })
            continue
        row = probe(t)
        rows.append(row)
        if row["state"] == "on_c" and row["size"] > 0:
            print(f"    {row['label']}: {format_size(row['size'])}")
    print()

    unknown = []
    if deep:
        print("  正在扫描 AppData 下白名单之外的大目录（约需 1-2 分钟）…")
        unknown = discover_unknown(
            min_size=min_size,
            limit=limit,
            progress=lambda name: None,
        )
        print(f"    发现 {len(unknown)} 个超过 {format_size(min_size)} 的目录")
        print()

    return rows, unknown
