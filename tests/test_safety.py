"""单元测试：安全护栏与清理档位

覆盖 v3.0 新增的三层保护：
  1. 目录联接 / 符号链接不穿越
  2. 系统目录与个人目录不可删
  3. 档位与模块清单一致（不能有模块既不在档位里、也没被显式排除）
"""
import os
import sys
import time
import shutil
import tempfile
import importlib.util
from unittest import mock

# 将被测试的包加入路径
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from cleaner.safety import check_target, is_reparse_point, describe_guard
from cleaner.utils import safe_rmtree
from cleaner import profiles

WINDIR = os.environ.get("WINDIR", r"C:\Windows")
USERPROFILE = os.environ.get("USERPROFILE", "")


# ---------------------------------------------------------------------------
# 护栏：拒绝
# ---------------------------------------------------------------------------

def test_reject_drive_root():
    ok, reason = check_target("C:\\")
    assert not ok, "驱动器根必须被拒绝"
    assert reason


def test_reject_top_level_dir():
    ok, _ = check_target("C:\\Temp")
    assert not ok, "盘符下一级目录必须被拒绝"


def test_reject_system32():
    ok, _ = check_target(os.path.join(WINDIR, "System32", "drivers"))
    assert not ok, "System32 必须被拒绝"


def test_reject_winsxs():
    ok, _ = check_target(os.path.join(WINDIR, "WinSxS", "Temp"))
    assert not ok, "WinSxS 必须被拒绝"


def test_reject_program_files():
    ok, _ = check_target(os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Foo", "cache"))
    assert not ok, "Program Files 必须被拒绝"


def test_reject_desktop():
    if not USERPROFILE:
        return
    ok, _ = check_target(os.path.join(USERPROFILE, "Desktop", "something"))
    assert not ok, "桌面必须被拒绝"


def test_reject_documents():
    if not USERPROFILE:
        return
    ok, _ = check_target(os.path.join(USERPROFILE, "Documents", "report.docx"))
    assert not ok, "文档目录必须被拒绝"


def test_reject_user_profile_itself():
    if not USERPROFILE:
        return
    ok, _ = check_target(USERPROFILE)
    assert not ok, "用户主目录本身必须被拒绝"


def test_reject_empty():
    ok, _ = check_target("")
    assert not ok


# ---------------------------------------------------------------------------
# 护栏：放行
# ---------------------------------------------------------------------------

def test_accept_windows_temp():
    ok, reason = check_target(os.path.join(WINDIR, "Temp"))
    assert ok, f"Windows\\Temp 应放行，实际被拒: {reason}"


def test_accept_windows_logs():
    ok, reason = check_target(os.path.join(WINDIR, "Logs", "CBS"))
    assert ok, f"Windows\\Logs 应放行，实际被拒: {reason}"


def test_accept_appdata_cache():
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return
    ok, reason = check_target(os.path.join(local, "uv", "cache"))
    assert ok, f"AppData 缓存应放行，实际被拒: {reason}"


def test_accept_programdata_wer():
    """WER 在 ProgramData 下，不能被整体误封"""
    pd = os.environ.get("PROGRAMDATA", r"C:\ProgramData")
    ok, reason = check_target(os.path.join(pd, "Microsoft", "Windows", "WER"))
    assert ok, f"ProgramData\\...\\WER 应放行，实际被拒: {reason}"


# ---------------------------------------------------------------------------
# 联接检测
# ---------------------------------------------------------------------------

def test_is_reparse_point_false_for_normal_dir():
    tmp = tempfile.mkdtemp()
    try:
        assert is_reparse_point(tmp) is False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_is_reparse_point_false_for_missing():
    assert is_reparse_point("Z:\\definitely\\not\\here") is False


def test_safe_rmtree_does_not_cross_junction():
    """核心回归测试：联接目录里的文件绝不能被删

    用 mock 模拟 is_reparse_point 命中，避免测试依赖创建 junction 的权限。
    """
    tmp = tempfile.mkdtemp()
    try:
        sub = os.path.join(tmp, "linked")
        os.makedirs(sub)
        victim = os.path.join(sub, "should_survive.txt")
        with open(victim, "w") as f:
            f.write("x" * 100)
        old = time.time() - 30 * 86400
        os.utime(victim, (old, old))

        real_is_reparse = "cleaner.utils.is_reparse_point"
        with mock.patch(real_is_reparse, side_effect=lambda p: os.path.normcase(p) == os.path.normcase(sub)):
            result = safe_rmtree(tmp, days_old=1)

        assert result["skipped_reparse"] >= 1, "应统计到跳过的联接目录"
        assert os.path.exists(victim), "联接目录内的文件必须保留"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# 护栏拦截整棵树
# ---------------------------------------------------------------------------

def test_safe_rmtree_blocked_by_guard():
    """目标位于受保护路径时，整棵树都不动"""
    tmp = tempfile.mkdtemp()
    try:
        victim = os.path.join(tmp, "data.txt")
        with open(victim, "w") as f:
            f.write("x" * 50)

        with mock.patch("cleaner.utils.check_target", return_value=(False, "测试拦截")):
            result = safe_rmtree(tmp, days_old=0)

        assert result["blocked"] is True
        assert result["block_reason"] == "测试拦截"
        assert result["deleted_count"] == 0
        assert os.path.exists(victim), "被拦截时不得删除任何文件"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_guard_can_be_disabled_for_internal_calls():
    """respect_guard=False 时跳过目标校验（内部工具用）"""
    tmp = tempfile.mkdtemp()
    try:
        with open(os.path.join(tmp, "a.txt"), "w") as f:
            f.write("x" * 10)
        result = safe_rmtree(tmp, days_old=0, respect_guard=False)
        assert result["blocked"] is False
        assert result["deleted_count"] == 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# 档位一致性
# ---------------------------------------------------------------------------

def _load_entry_modules():
    """加载 cleaner.py 的 MODULES（入口脚本与包同名，只能按路径加载）"""
    spec = importlib.util.spec_from_file_location(
        "cleaner_entry", os.path.join(ROOT, "cleaner.py")
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return [m[0] for m in mod.MODULES]


def test_profiles_reference_real_modules():
    known = set(_load_entry_modules())
    for key, prof in profiles.PROFILES.items():
        for name in prof["modules"]:
            assert name in known, f"档位 {key} 引用了不存在的模块: {name}"


def test_every_module_is_covered_or_excluded():
    """每个模块要么属于某档，要么在排除名单里，不能出现幽灵模块"""
    known = set(_load_entry_modules())
    covered = set()
    for prof in profiles.PROFILES.values():
        covered.update(prof["modules"])
    excluded = set(profiles.EXCLUDED_ALWAYS)

    ghost = known - covered - excluded
    assert not ghost, f"以下模块既不在任何档位、也没被显式排除: {sorted(ghost)}"

    overlap = covered & excluded
    assert not overlap, f"以下模块既在档位又被排除: {sorted(overlap)}"


def test_profile_membership_is_monotonic():
    """安全档 ⊆ 标准档 ⊆ 深度档"""
    safe = set(profiles.expand("safe"))
    standard = set(profiles.expand("standard"))
    deep = set(profiles.expand("deep"))
    assert safe < standard < deep


def test_deep_is_only_one_requiring_confirmation():
    assert profiles.PROFILES["deep"]["confirm_word"]
    assert not profiles.PROFILES["safe"]["confirm_word"]
    assert not profiles.PROFILES["standard"]["confirm_word"]


def test_profile_of_maps_back():
    for key in ("safe", "standard", "deep"):
        for name in profiles.PROFILES[key]["modules"]:
            # 同一模块在高档位里，反查应给出最高档位标记
            assert profiles.profile_of(name) in ("safe", "standard", "deep")


def test_describe_guard_reports_counts():
    info = describe_guard()
    assert info["reparse_protection"] is True, "Windows 上联接检测应可用"
    assert len(info["system_blocked"]) >= 10
    assert len(info["personal_roots"]) >= 10


# ---------------------------------------------------------------------------
# 手工运行入口
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    passed = failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
            passed += 1
        except Exception as e:
            print(f"  FAIL  {t.__name__}: {e}")
            failed += 1
    print(f"\n  总计 {passed + failed} | 通过 {passed} | 失败 {failed}")
