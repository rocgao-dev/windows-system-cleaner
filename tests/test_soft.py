"""单元测试：软件缓存体检与白名单迁移

重点不在"功能能跑"，而在**边界不越界**：
  1. 白名单只含人工确认过的路径，never / official 永远进不了自动迁移
  2. 体检是只读的，dry-run 一个字节都不写
  3. 迁移的前置检查（进程 / 空间 / 已联接 / 目标非空）真的能拦住
  4. 体积统计不穿越目录联接（算错就会把 D 盘数据算成 C 盘占用）
"""
import os
import sys
import tempfile
import shutil
from unittest import mock

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from cleaner import soft_targets, soft_scan, soft_migrate

VALID_STRATEGIES = {"config", "junction", "official", "never"}


# ---------------------------------------------------------------------------
# 白名单本身
# ---------------------------------------------------------------------------

def test_keys_unique():
    keys = soft_targets.all_keys()
    dup = {k for k in keys if keys.count(k) > 1}
    assert not dup, f"白名单 key 重复: {dup}"


def test_strategy_valid():
    for t in soft_targets.TARGETS:
        assert t["strategy"] in VALID_STRATEGIES, f"{t['key']} 策略非法: {t['strategy']}"


def test_config_has_env_var():
    for t in soft_targets.TARGETS:
        if t["strategy"] == "config":
            assert t.get("env_var"), f"{t['key']} 是 config 策略但没写 env_var"


def test_migratable_has_target_rel():
    for t in soft_targets.migratable():
        assert t.get("target_rel"), f"{t['key']} 可迁移但没写 target_rel"


def test_never_never_migratable():
    """never 类（书签密码、程序本体）绝不能被列入自动迁移"""
    migrate_keys = {t["key"] for t in soft_targets.migratable()}
    for t in soft_targets.TARGETS:
        if t["strategy"] == "never":
            assert t["key"] not in migrate_keys, f"{t['key']} 是 never 却进了迁移白名单"


def test_official_never_migratable():
    """official 类只能走软件自己的设置，工具不代劳"""
    migrate_keys = {t["key"] for t in soft_targets.migratable()}
    for t in soft_targets.TARGETS:
        if t["strategy"] == "official":
            assert t["key"] not in migrate_keys, f"{t['key']} 是 official 却进了迁移白名单"


def test_sensitive_items_are_never():
    """几个典型的高风险目录必须在 never 里"""
    for key in ("chrome_userdata", "edge_userdata", "windowsapps"):
        t = soft_targets.get(key)
        assert t is not None, f"{key} 不在白名单"
        assert t["strategy"] == "never", f"{key} 应为 never，实际 {t['strategy']}"


def test_wechat_files_is_official():
    """聊天记录只能用户在微信里改，工具不许自动搬"""
    t = soft_targets.get("wechat_files")
    assert t["strategy"] == "official"


# ---------------------------------------------------------------------------
# 路径与体积
# ---------------------------------------------------------------------------

def test_resolve_paths_never_raises():
    for t in soft_targets.TARGETS:
        p = soft_targets.resolve_paths(t)
        assert isinstance(p, str), f"{t['key']} 返回了非字符串"


def test_resolve_missing_returns_empty():
    fake = {"paths": [("LOCALAPPDATA", r"__not_exist_dir__\xyz")]}
    assert soft_targets.resolve_paths(fake) == ""


def test_dir_size_missing_is_zero():
    size, skipped = soft_scan.dir_size_no_reparse(r"Z:\__nope__")
    assert size == 0 and skipped == 0


def test_dir_size_counts_real_files():
    tmp = tempfile.mkdtemp()
    try:
        with open(os.path.join(tmp, "a.bin"), "wb") as f:
            f.write(b"x" * 1024)
        os.makedirs(os.path.join(tmp, "sub"))
        with open(os.path.join(tmp, "sub", "b.bin"), "wb") as f:
            f.write(b"y" * 2048)
        size, _ = soft_scan.dir_size_no_reparse(tmp)
        assert size == 3072, f"应为 3072 字节，实际 {size}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_dir_size_skips_reparse():
    """统计时遇联接必须跳过，否则会把目标盘数据算成本盘占用"""
    tmp = tempfile.mkdtemp()
    try:
        with open(os.path.join(tmp, "real.bin"), "wb") as f:
            f.write(b"x" * 100)

        from cleaner.utils import get_size
        with mock.patch("cleaner.soft_scan.is_reparse_point") as fake:
            # 让所有子目录都被判定为联接
            fake.side_effect = lambda p: os.path.basename(p) == "sub"
            os.makedirs(os.path.join(tmp, "sub"))
            with open(os.path.join(tmp, "sub", "big.bin"), "wb") as f:
                f.write(b"y" * 9999)
            size, skipped = soft_scan.dir_size_no_reparse(tmp)
        assert skipped == 1, f"应跳过 1 个联接，实际 {skipped}"
        assert size == 100, f"只该统计 100 字节，实际 {size}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------------------
# 迁移计划的前置检查
# ---------------------------------------------------------------------------

def _fake_target(key="fake", strategy="junction", procs=None):
    return {
        "key": key,
        "label": "假目标",
        "paths": [("LOCALAPPDATA", r"__fake__")],
        "strategy": strategy,
        "target_rel": "Fake",
        "procs": procs or [],
        "env_var": "FAKE_DIR",
        "how": "",
        "note": "",
    }


def test_plan_unknown_key_reports_error():
    _, errors = soft_migrate.make_plan(["no_such_key"], root="D:\\AppData")
    assert errors and errors[0]["key"] == "no_such_key"


def test_plan_missing_source_blocked():
    with mock.patch("cleaner.soft_migrate.soft_targets.migratable",
                    return_value=[_fake_target()]), \
         mock.patch("cleaner.soft_migrate.soft_targets.resolve_paths", return_value=""):
        plan, _ = soft_migrate.make_plan(None, root="D:\\AppData")
    assert plan and not plan[0]["ok"]
    assert any("不存在" in b for b in plan[0]["blockers"])


def test_plan_already_linked_blocked():
    tmp = tempfile.mkdtemp()
    try:
        with mock.patch("cleaner.soft_migrate.soft_targets.migratable",
                        return_value=[_fake_target()]), \
             mock.patch("cleaner.soft_migrate.soft_targets.resolve_paths", return_value=tmp), \
             mock.patch("cleaner.soft_migrate.is_reparse_point", return_value=True), \
             mock.patch("cleaner.soft_migrate.read_link_target", return_value=r"D:\x"):
            plan, _ = soft_migrate.make_plan(None, root="D:\\AppData")
        assert not plan[0]["ok"]
        assert any("联接" in b for b in plan[0]["blockers"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_plan_insufficient_space_blocked():
    tmp = tempfile.mkdtemp()
    try:
        with open(os.path.join(tmp, "f.bin"), "wb") as f:
            f.write(b"x" * 4096)
        with mock.patch("cleaner.soft_migrate.soft_targets.migratable",
                        return_value=[_fake_target()]), \
             mock.patch("cleaner.soft_migrate.soft_targets.resolve_paths", return_value=tmp), \
             mock.patch("cleaner.soft_migrate.is_reparse_point", return_value=False), \
             mock.patch("cleaner.soft_migrate.get_disk_free", return_value=1024):
            plan, _ = soft_migrate.make_plan(None, root="D:\\AppData")
        assert not plan[0]["ok"]
        assert any("余量不足" in b for b in plan[0]["blockers"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_plan_running_process_blocked():
    tmp = tempfile.mkdtemp()
    try:
        with mock.patch("cleaner.soft_migrate.soft_targets.migratable",
                        return_value=[_fake_target(procs=["weixin.exe"])]), \
             mock.patch("cleaner.soft_migrate.soft_targets.resolve_paths", return_value=tmp), \
             mock.patch("cleaner.soft_migrate.is_reparse_point", return_value=False), \
             mock.patch("cleaner.soft_migrate.get_disk_free", return_value=100 * 1024 ** 3), \
             mock.patch("cleaner.soft_migrate.running_processes",
                        return_value=["weixin.exe"]):
            plan, _ = soft_migrate.make_plan(None, root="D:\\AppData")
        assert not plan[0]["ok"]
        assert any("请先退出" in b for b in plan[0]["blockers"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_plan_target_non_empty_blocked():
    src = tempfile.mkdtemp()
    dst_root = tempfile.mkdtemp()
    try:
        with open(os.path.join(src, "f.bin"), "wb") as f:
            f.write(b"x" * 512)
        # 目标已存在且非空
        os.makedirs(os.path.join(dst_root, "Fake"))
        with open(os.path.join(dst_root, "Fake", "leftover.bin"), "wb") as f:
            f.write(b"z")

        with mock.patch("cleaner.soft_migrate.soft_targets.migratable",
                        return_value=[_fake_target()]), \
             mock.patch("cleaner.soft_migrate.soft_targets.resolve_paths", return_value=src), \
             mock.patch("cleaner.soft_migrate.is_reparse_point", return_value=False), \
             mock.patch("cleaner.soft_migrate.get_disk_free", return_value=100 * 1024 ** 3):
            plan, _ = soft_migrate.make_plan(None, root=dst_root)
        assert not plan[0]["ok"]
        assert any("已存在且非空" in b for b in plan[0]["blockers"])
    finally:
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree(dst_root, ignore_errors=True)


# ---------------------------------------------------------------------------
# 执行安全
# ---------------------------------------------------------------------------

def _item(src, dst, size=100, strategy="junction"):
    return {
        "key": "fake", "label": "假目标", "strategy": strategy,
        "source": src, "target": dst, "size": size,
        "ok": True, "blockers": [], "warnings": [],
    }


def test_dry_run_writes_nothing():
    """预览模式必须一个字节都不写"""
    src = tempfile.mkdtemp()
    dst_root = tempfile.mkdtemp()
    try:
        with open(os.path.join(src, "keep.bin"), "wb") as f:
            f.write(b"x" * 128)
        dst = os.path.join(dst_root, "Fake")

        res = soft_migrate._migrate_junction(_item(src, dst), {"key": "fake"}, dry_run=True)
        assert res["ok"], res["message"]
        assert not os.path.exists(dst), "dry-run 不应创建目标目录"
        assert os.path.exists(os.path.join(src, "keep.bin")), "dry-run 不应动源文件"
    finally:
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree(dst_root, ignore_errors=True)


def test_dry_run_config_does_not_touch_registry():
    src = tempfile.mkdtemp()
    try:
        with mock.patch("cleaner.soft_migrate.set_user_env") as fake_set:
            res = soft_migrate._migrate_config(
                _item(src, r"D:\AppData\Fake", strategy="config"),
                {"key": "fake", "env_var": "FAKE_DIR"},
                dry_run=True,
            )
        assert res["ok"]
        fake_set.assert_not_called()
    finally:
        shutil.rmtree(src, ignore_errors=True)


def test_junction_requires_confirmation():
    """没确认时，junction 类必须在 migrate 层被跳过"""
    src = tempfile.mkdtemp()
    dst_root = tempfile.mkdtemp()
    try:
        with open(os.path.join(src, "f.bin"), "wb") as f:
            f.write(b"x" * 256)
        with mock.patch("cleaner.soft_migrate.soft_targets.migratable",
                        return_value=[_fake_target()]), \
             mock.patch("cleaner.soft_migrate.soft_targets.resolve_paths", return_value=src), \
             mock.patch("cleaner.soft_migrate.is_reparse_point", return_value=False), \
             mock.patch("cleaner.soft_migrate.get_disk_free", return_value=100 * 1024 ** 3), \
             mock.patch("cleaner.soft_migrate.running_processes", return_value=[]):
            result = soft_migrate.migrate(None, root=dst_root, dry_run=False,
                                          confirm_junction=False)
        assert not result["done"], "未确认时不应执行任何迁移"
        assert result["skipped"], "应记录被跳过的原因"
        assert not os.path.exists(os.path.join(dst_root, "Fake"))
    finally:
        shutil.rmtree(src, ignore_errors=True)
        shutil.rmtree(dst_root, ignore_errors=True)


def test_count_files():
    tmp = tempfile.mkdtemp()
    try:
        for i in range(3):
            with open(os.path.join(tmp, f"f{i}.bin"), "wb") as f:
                f.write(b"x")
        assert soft_migrate.count_files(tmp) == 3
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_running_processes_empty_list():
    assert soft_migrate.running_processes([]) == []


def test_get_user_env_missing_returns_empty():
    assert soft_migrate.get_user_env("__NO_SUCH_ENV_VAR_12345__") == ""


def test_clear_reading_runs():
    """体检主流程必须能跑通且不抛异常（deep=False 跳过慢扫描）"""
    rows, unknown = soft_scan.run_scan(deep=False)
    assert rows, "体检应至少返回白名单条目"
    assert unknown == []
    for r in rows:
        assert r["state"] in ("missing", "migrated", "on_c", "on_other")


if __name__ == "__main__":
    passed = failed = 0
    for name, fn in sorted(globals().items()):
        if not name.startswith("test_") or not callable(fn):
            continue
        try:
            fn()
            print(f"  PASS  {name}")
            passed += 1
        except Exception as e:
            print(f"  FAIL  {name}: {e}")
            failed += 1
    print(f"\n{passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)
