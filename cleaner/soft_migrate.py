"""白名单缓存迁移

按 ``soft_targets`` 白名单把缓存目录挪出 C 盘。两种手法：

**config —— 改环境变量**
软件本身就认某个环境变量（``PIP_CACHE_DIR`` / ``HF_HOME`` …），
写进用户环境变量即可。为什么安全：这是软件官方支持的位置，
不走任何系统 hack，想反悔取消变量、把目录搬回来就行。

**junction —— 目录联接**
软件把路径写死了、设置里也不给改，只能用联接：
真实数据放 D 盘，C 盘原位置留一个"传送门"，应用读 ``C:\\...\\xwechat``
时由文件系统转发到 ``D:\\AppData\\...``，应用完全无感知。

顺序必须严格：**复制 → 校验 → 原名改走 → 建联接 → 删旧目录**。
绝不能"先删再搬"——搬到一半失败就没退路了。

三道前置检查（任一不过就不动手）：
1. 相关进程没在跑（跑着的时候文件被锁，复制出来的是不完整快照）
2. 目标盘空间够（至少 1.05 倍 + 1GB 缓冲）
3. 源目录本身不是联接（已经是联接的就别重复套娃）
"""

import os
import shutil
import subprocess
import winreg

from .safety import is_reparse_point
from .utils import logger, format_size, get_disk_free
from .soft_scan import dir_size_no_reparse, read_link_target
from . import soft_targets

WM_SETTINGCHANGE = 0x001A
HWND_BROADCAST = 0xFFFF
SMTO_ABORTIFHUNG = 0x0002


# ---------------------------------------------------------------------------
# 环境变量
# ---------------------------------------------------------------------------

def _broadcast_env_change():
    """广播环境变量变更，让新启动的程序（含资源管理器派生）读到新值"""
    try:
        import ctypes
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment",
            SMTO_ABORTIFHUNG, 1000, ctypes.byref(result),
        )
        return True
    except Exception:
        return False


def set_user_env(name, value):
    """写入用户级环境变量（HKCU\\Environment），并广播

    Args:
        name: 变量名
        value: 变量值

    Returns:
        tuple[bool, str]: (是否成功, 说明)
    """
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment",
                            0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    except OSError as e:
        return False, f"写入注册表失败: {e}"

    # 当前进程也生效，避免同一次调用里后续判断读到旧值
    os.environ[name] = value
    _broadcast_env_change()
    return True, "已写入用户环境变量"


def get_user_env(name):
    """读用户级环境变量（只看注册表，不看进程内）"""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            val, _ = winreg.QueryValueEx(key, name)
            return val
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# 进程检查
# ---------------------------------------------------------------------------

def running_processes(names):
    """检查给定进程名里哪些正在运行

    Args:
        names: 进程名列表（不区分大小写，可带可不带 .exe）

    Returns:
        list[str]: 正在运行的进程名
    """
    if not names:
        return []
    try:
        out = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=20,
        )
        text = out.stdout.decode("mbcs", errors="ignore")
    except (OSError, subprocess.SubprocessError):
        return []

    live = set()
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith('"'):
            continue
        parts = line.split('","')
        if not parts:
            continue
        pname = parts[0].strip('"').lower()
        live.add(pname)

    hits = []
    for n in names:
        n = n.lower()
        target = n if n.endswith(".exe") else n + ".exe"
        if target in live:
            hits.append(target)
    return hits


# ---------------------------------------------------------------------------
# 文件操作
# ---------------------------------------------------------------------------

def count_files(path):
    """统计文件数（不穿越联接）"""
    n = 0
    for root, dirs, files in os.walk(path, topdown=True):
        dirs[:] = [d for d in dirs if not is_reparse_point(os.path.join(root, d))]
        n += len(files)
    return n


def robocopy_copy(src, dst):
    """用 robocopy 复制目录（保留时间戳与 ACL 之外的全部属性）

    robocopy 比 shutil.copytree 快一个数量级，且断点可重入。

    Returns:
        tuple[bool, str]: (是否成功, 说明)
    """
    os.makedirs(dst, exist_ok=True)
    cmd = [
        "robocopy", src, dst,
        "/E",          # 含空目录
        "/R:1", "/W:1",  # 失败重试 1 次、等 1 秒（别卡死）
        "/NFL", "/NDL", "/NJH", "/NJS", "/NP",
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=3600)
    except subprocess.SubprocessError as e:
        return False, f"robocopy 调用失败: {e}"

    # robocopy 退出码：0 无变化 / 1 成功复制 / 2 有额外项 / 3 = 1+2
    # 8 以上才是真失败
    code = out.returncode
    if code is None or code >= 8:
        detail = out.stdout.decode("mbcs", errors="ignore")[-300:]
        return False, f"robocopy 返回 {code}：{detail.strip()}"
    return True, f"已复制（robocopy={code}）"


def create_junction(link_path, target_path):
    """创建目录联接

    Returns:
        tuple[bool, str]
    """
    try:
        out = subprocess.run(
            ["cmd", "/c", "mklink", "/J", link_path, target_path],
            capture_output=True, timeout=60,
        )
        if out.returncode == 0:
            return True, "已建立目录联接"
        detail = out.stdout.decode("mbcs", errors="ignore").strip()
        detail += out.stderr.decode("mbcs", errors="ignore").strip()
        return False, f"mklink 失败：{detail}"
    except subprocess.SubprocessError as e:
        return False, f"mklink 调用失败: {e}"


def _safe_remove_tree(path):
    """删除目录树，返回无法删除的文件数

    不用 shutil.rmtree(ignore_errors=True) 一把过，因为要给用户"还剩几个删不掉"。
    """
    failed = 0
    for root, dirs, files in os.walk(path, topdown=False):
        for name in files:
            try:
                os.remove(os.path.join(root, name))
            except OSError:
                failed += 1
        for name in dirs:
            full = os.path.join(root, name)
            try:
                if is_reparse_point(full):
                    os.rmdir(full)   # 联接本身用 rmdir 摘掉，不跟进
                else:
                    os.rmdir(full)
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass
    return failed


# ---------------------------------------------------------------------------
# 计划
# ---------------------------------------------------------------------------

def make_plan(keys=None, root=None):
    """生成迁移计划（含所有前置检查结论）

    Args:
        keys: 要迁移的 key 列表；None 表示全部可迁移项
        root: 目标根目录；None 用 soft_targets.default_root()

    Returns:
        list[dict]: 每项 {key,label,strategy,source,target,size,ok,blockers,warnings}
    """
    all_targets = soft_targets.migratable()
    if keys:
        wanted = [k.strip() for k in keys if k.strip()]
        picked = []
        for k in wanted:
            t = soft_targets.get(k)
            if t is None:
                picked.append({"key": k, "label": k, "error": "白名单里没有这个名字"})
            else:
                picked.append(t)
        targets = [t for t in picked if "error" not in t]
        errors = [t for t in picked if "error" in t]
    else:
        targets = all_targets
        errors = []

    root = os.path.normpath(root) if root else soft_targets.default_root()

    plan = []
    for t in targets:
        item = {
            "key": t["key"],
            "label": t["label"],
            "strategy": t["strategy"],
            "source": soft_targets.resolve_paths(t),
            "target": "",
            "size": 0,
            "ok": True,
            "blockers": [],
            "warnings": [],
        }

        if not root:
            item["blockers"].append("找不到可用目标盘（需要 D/E/F 中有一个余量 ≥10GB）")
            item["ok"] = False
            plan.append(item)
            continue

        item["target"] = os.path.join(root, t.get("target_rel", t["key"]))

        # 源不存在 → 跳过（未安装或缓存还没生成）
        if not item["source"]:
            item["blockers"].append("源目录不存在（未安装 / 缓存还没生成）")
            item["ok"] = False
            plan.append(item)
            continue

        # 已经是联接 → 已经迁过了
        if is_reparse_point(item["source"]):
            item["blockers"].append(f"源目录已是联接，指向 {read_link_target(item['source']) or '未知'}")
            item["ok"] = False
            plan.append(item)
            continue

        size, _ = dir_size_no_reparse(item["source"])
        item["size"] = size

        # 前置 1：进程
        hits = running_processes(t.get("procs", []))
        if hits:
            item["blockers"].append("请先退出：" + "、".join(hits))
            item["ok"] = False

        # 前置 2：目标盘空间
        drive = os.path.splitdrive(item["target"])[0] + "\\"
        free = get_disk_free(drive)
        need = int(size * 1.05) + 1024 ** 3
        if free < need:
            item["blockers"].append(
                f"目标盘余量不足：需 {format_size(need)}，现有 {format_size(free)}"
            )
            item["ok"] = False

        # 前置 3：目标位置已存在且非空（junction 类不允许覆盖）
        if t["strategy"] == "junction" and os.path.exists(item["target"]):
            try:
                non_empty = bool(os.listdir(item["target"]))
            except OSError:
                non_empty = True
            if non_empty:
                item["blockers"].append(f"目标目录已存在且非空：{item['target']}")
                item["ok"] = False

        # 提醒项
        if t["strategy"] == "config":
            cur = get_user_env(t["env_var"])
            if cur and os.path.normcase(cur) != os.path.normcase(item["target"]):
                item["warnings"].append(f"{t['env_var']} 当前已指向 {cur}，本次会覆盖")
        if item["source"].lower().startswith(r"c:\program files"):
            item["warnings"].append("位于 Program Files，需要管理员权限")
        if size == 0:
            item["warnings"].append("目录是空的，搬了也没收益")

        plan.append(item)

    return plan, errors


def print_plan(plan, errors=None, root=None):
    """打印迁移计划"""
    print()
    print("=" * 78)
    print("  缓存迁移计划")
    print("=" * 78)
    print(f"  目标根目录: {root or '(未找到可用目标盘)'}")
    print()

    if errors:
        for e in errors:
            print(f"  [跳过] {e['key']} —— {e['error']}")
        print()

    if not plan:
        print("  没有可处理的条目。")
        print()
        return

    print(f"  {'项目':<24} {'体积':>10}  {'策略':<10} 状态")
    print("  " + "-" * 74)
    for item in plan:
        size_str = format_size(item["size"]) if item["size"] else "-"
        strat = soft_targets.STRATEGY_LABELS.get(item["strategy"], item["strategy"])
        state = "就绪" if item["ok"] else "受阻"
        print(f"  {item['label']:<24} {size_str:>10}  {strat:<10} {state}")

    blocked = [i for i in plan if not i["ok"]]
    ready = [i for i in plan if i["ok"]]

    if blocked:
        print()
        print("  受阻原因：")
        for item in blocked:
            for b in item["blockers"]:
                print(f"    · {item['label']}: {b}")

    if ready:
        print()
        print("  提醒：")
        for item in ready:
            for w in item["warnings"]:
                print(f"    · {item['label']}: {w}")

    total = sum(i["size"] for i in ready)
    print()
    print(f"  就绪 {len(ready)} 项，合计可腾出 {format_size(total)}")
    print("=" * 78)
    print()


# ---------------------------------------------------------------------------
# 执行
# ---------------------------------------------------------------------------

def _migrate_config(item, target_meta, dry_run):
    """config 类：先设环境变量，成功了再搬文件"""
    env_var = target_meta["env_var"]
    src, dst = item["source"], item["target"]

    if dry_run:
        return {
            "ok": True,
            "message": f"[预览] 将设置 {env_var}={dst}，并把 {format_size(item['size'])} 搬到新位置",
        }

    ok, msg = set_user_env(env_var, dst)
    if not ok:
        return {"ok": False, "message": f"{env_var} 设置失败，未搬文件：{msg}"}

    # 环境变量已生效，接下来把旧缓存也搬过去，不然旧位置还占着空间
    if item["size"] > 0:
        copied, cmsg = robocopy_copy(src, dst)
        if not copied:
            return {
                "ok": False,
                "message": f"{env_var} 已设置，但旧缓存复制失败（旧文件仍在原处，删掉即可）：{cmsg}",
            }
        # 复制成功才清理旧目录，清不干净不影响功能（新位置已经能用）
        failed = _safe_remove_tree(src)
        tail = f"，{failed} 个文件被占用未删除" if failed else ""
        return {"ok": True, "message": f"{env_var}={dst}；旧缓存已迁移{tail}"}

    return {"ok": True, "message": f"{env_var}={dst}（无需搬文件）"}


def _migrate_junction(item, target_meta, dry_run):
    """junction 类：复制 → 校验 → 改名 → 联接 → 删旧"""
    src, dst = item["source"], item["target"]
    backup = src.rstrip("\\") + "_old"

    if dry_run:
        return {
            "ok": True,
            "message": f"[预览] 将复制 {format_size(item['size'])} 到 {dst}，"
                       f"原路径改建目录联接",
        }

    # 1) 复制
    copied, cmsg = robocopy_copy(src, dst)
    if not copied:
        return {"ok": False, "message": f"复制失败，未做任何改动：{cmsg}"}

    # 2) 校验文件数
    src_count = count_files(src)
    dst_count = count_files(dst)
    if dst_count < src_count:
        return {
            "ok": False,
            "message": f"校验不通过（源 {src_count} 个文件，目标 {dst_count} 个），"
                       f"已放弃，原目录未动。请检查 {dst} 后重试或删除该目录",
        }

    # 3) 原目录改名（不是删除，留退路）
    if os.path.exists(backup):
        return {"ok": False, "message": f"备份名已被占用：{backup}，请先处理"}
    try:
        os.rename(src, backup)
    except OSError as e:
        return {"ok": False, "message": f"原目录改名失败（可能有进程在用）：{e}"}

    # 4) 建联接
    ok, msg = create_junction(src, dst)
    if not ok:
        # 回滚：把名字改回来，恢复到动手前的状态
        try:
            os.rename(backup, src)
            rollback = "已回滚到原状"
        except OSError as e:
            rollback = f"回滚失败（{e}），数据安全但原目录名为 {backup}"
        return {"ok": False, "message": f"{msg}；{rollback}"}

    # 5) 删旧目录
    failed = _safe_remove_tree(backup)
    tail = f"，{failed} 个文件被占用残留于 {backup}" if failed else ""
    return {"ok": True, "message": f"已迁移到 {dst}，原路径已建联接{tail}"}


def migrate(keys=None, root=None, dry_run=True, confirm_junction=False):
    """执行迁移

    Args:
        keys: 要迁移的 key 列表；None 表示只做计划不执行
        root: 目标根目录
        dry_run: 预览
        confirm_junction: 是否已获得 junction 类的确认

    Returns:
        dict: {'done': [(label, result)], 'skipped': [(label, reason)]}
    """
    plan, errors = make_plan(keys, root)
    root = root or soft_targets.default_root()

    done = []
    skipped = []

    for item in plan:
        if not item["ok"]:
            skipped.append((item["label"], "；".join(item["blockers"])))
            continue

        meta = soft_targets.get(item["key"])
        logger.info(f"[迁移] {item['label']} —— {soft_targets.STRATEGY_LABELS[item['strategy']]}")

        if item["strategy"] == "junction" and not confirm_junction and not dry_run:
            skipped.append((item["label"], "目录联接需要二次确认，本次跳过"))
            continue

        try:
            if item["strategy"] == "config":
                res = _migrate_config(item, meta, dry_run)
            else:
                res = _migrate_junction(item, meta, dry_run)
        except Exception as e:      # 单个失败不影响其它项
            res = {"ok": False, "message": f"异常：{e}"}

        done.append((item["label"], res))

    return {"done": done, "skipped": skipped, "plan": plan, "errors": errors}


def print_result(result):
    """打印迁移结果"""
    print()
    print("=" * 78)
    print("  迁移结果")
    print("=" * 78)

    if result["done"]:
        for label, res in result["done"]:
            mark = "[OK]  " if res["ok"] else "[FAIL]"
            print(f"  {mark} {label}")
            print(f"         {res['message']}")
    else:
        print("  没有执行任何迁移。")

    if result["skipped"]:
        print()
        print("  已跳过：")
        for label, reason in result["skipped"]:
            print(f"    · {label}：{reason}")

    print()
    print(f"  C 盘现有可用空间: {format_size(get_disk_free('C:'))}")
    print("=" * 78)
    print()
