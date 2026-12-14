# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

Windows system junk cleaner — a Python CLI tool that safely removes temp files, browser caches, system logs, and other junk from Windows 10/11. No third-party dependencies; uses only the Python standard library + Windows built-in tools (DISM, ipconfig, Shell API / kernel32 via ctypes).

**v3.0** reworked safety: three-layer guard (junction traversal protection, protected paths, target validation) and three cleaning profiles.

**v3.1** added soft-cache scan + whitelist migration (`soft_targets.py` / `soft_scan.py` / `soft_migrate.py`). Cleaning frees space by deleting; migration frees it by moving. They are separate paths and deliberately not merged into profiles — migration **moves files**, which is a different risk class.

## Common commands

```bash
# One-click safe clean (default profile = safe)
python cleaner.py --profile safe --no-confirm

# Standard / deep profiles
python cleaner.py --profile standard
python cleaner.py --profile deep          # asks for DEEP confirmation

# Dry-run preview — ALWAYS run this first after touching a cleaning module
python cleaner.py --dry-run --profile safe

# Keep the recycle bin
python cleaner.py --profile safe --keep-recycle

# Run only specific modules (may bypass profile whitelist)
python cleaner.py --only temp_win,temp_user

# Skip specific modules
python cleaner.py --skip recycle,dism

# Inspect
python cleaner.py --list-profiles         # three profiles + guard status
python cleaner.py --list-modules          # all registered modules
python cleaner.py --list-soft             # soft-cache whitelist (21 entries)

# Soft-cache scan / migration (READ the whitelist before touching these)
python cleaner.py --soft-scan             # read-only, full (walks AppData, 1-3 min)
python cleaner.py --soft-scan --fast      # read-only, whitelist only
python cleaner.py --migrate               # plan only, no action
python cleaner.py --migrate doubao --dry-run   # preview one
python cleaner.py --migrate pip,npm       # config class (sets user env vars)
python cleaner.py --migrate doubao,wechat # junction class (asks for MOVE)

# Save report
python cleaner.py --report report.txt

# One-click launcher (auto-elevates, menu driven)
run.bat
run.bat auto        # silent safe-profile clean, no output, no prompts
run.bat preview     # silent dry-run

# Scheduled task (right-click → run as administrator)
update_task.bat

# Tests
python tests/test_utils.py
python tests/test_safety.py
python -m pytest tests/ -q
```

## Architecture

```
cleaner.py              # CLI entry — arg parsing, profile expansion, module dispatch, report
cleaner/
├── __init__.py          # Package init, version 3.1.0
├── safety.py            # ★ Guard: is_reparse_point (kernel32), protected paths, check_target
├── profiles.py          # ★ SAFE / STANDARD / DEEP module sets + PROFILES metadata
├── soft_targets.py      # ★ Soft-cache whitelist — 21 entries × 4 strategies
├── soft_scan.py         # ★ Read-only audit: size without crossing junctions, shows link targets
├── soft_migrate.py      # ★ Whitelist migration: env vars / junctions, with rollback
├── utils.py             # Shared utils + Colors + clean_module decorator + log rotation
├── report.py            # CleanupReport + display-width-aware table + top-N ranking
├── temp_files.py        # clean_windows_temp, clean_user_temp, clean_prefetch
├── windows_update.py    # DISM with progress bar, software distribution, Windows.old, restore points
├── internet_cache.py    # IE/Edge/Chrome/QQ browser cache, DNS flush
├── browser_caches.py    # Firefox/Brave/Opera/Sogou/360 browser cache
├── delivery_opt.py      # Delivery Optimization cleanup
├── recycle_bin.py       # SHEmptyRecycleBinW — C: only unless --recycle-all
├── system_temp.py       # CBS logs, crash dumps, thumbnails, font cache, Defender
├── wps_cleaner.py       # WPS Office (7 modules)
├── dev_caches.py        # pip/npm/yarn/HuggingFace/Ollama/NuGet
├── app_caches.py        # Bilibili/BaiduNetdisk (cache only)
└── download_migrate.py  # Downloads folder → D:
tests/
├── test_utils.py        # 13 unit tests for utils.py
├── test_safety.py       # 24 unit tests for guard + profiles
└── test_soft.py         # 26 unit tests for scan + migration boundaries
```

## Module pattern

Every cleaning module follows a uniform contract:

1. **Function signature**: `clean_xxx(days_old=1, dry_run=False)` or a subset. `run_module()` in `cleaner.py` uses `inspect.signature` to pass only accepted params.
2. **Return type**: `dict` with `{"deleted_count", "deleted_size", "skipped_count", "dirs_removed"}`; `safe_rmtree` additionally returns `{"skipped_reparse", "blocked", "block_reason"}`.
3. **Atomicity**: modules are independent; one failure never stops the rest.
4. **Logging**: use `from .utils import logger`, never `print`. `logger.info` for module-level, `logger.debug` per file.
5. **Dry-run**: must be respected throughout — log intent, delete nothing.
6. **Decorator shortcut**: `@clean_module(label, days_old=N)` for modules that just return a list of paths.

## Adding a new cleaning module

1. Implement under `cleaner/` following the pattern above.
2. Register in `cleaner.py`'s `MODULES` as `(name, label, function, kwargs)`.
3. **Add the name to `cleaner/profiles.py`** — either to `SAFE_MODULES`, `STANDARD_EXTRA`, `DEEP_EXTRA`, or to `EXCLUDED_ALWAYS`. `tests/test_safety.py::test_every_module_is_covered_or_excluded` fails if you forget.
4. Update the README feature table.

Profile membership rule: put it in `SAFE_MODULES` only if deleting it **cannot change any system state** (pure regenerable cache). Anything that loses logs, backups, or rollback ability goes to `STANDARD_EXTRA` / `DEEP_EXTRA`.

## Key design decisions

- **Guard before delete (v3.0)**: `safe_rmtree` calls `check_target()` first and returns `blocked=True` instead of deleting when the target is a drive root, a top-level dir under a drive, inside System32/SysWOW64/WinSxS/Fonts/Program Files, inside the user's Desktop/Documents/Pictures/Videos/Music/Downloads, or is the user profile itself.
- **Never cross junctions (v3.0)**: `os.walk` is run `topdown=True` and prunes any dir where `is_reparse_point()` is true. This matters because a junction like `C:\...\Tencent\xwechat → D:\Tencent\xwechat` looks like a normal directory — recursing into it would delete real data on D:. Detection uses `GetFileAttributesW & FILE_ATTRIBUTE_REPARSE_POINT`, not `os.path.islink` (whose junction behaviour varies by Python version).
- **Profile-first dispatch (v3.0)**: CLI expands `--profile` to a module whitelist; anything not whitelisted is skipped. `--only` bypasses the whitelist by design; `--skip` always wins.
- **Recycle bin scope (v3.0)**: `SHEmptyRecycleBinW` is called with `pszRootPath = "C:\\"` so only C: is emptied. `--recycle-all` passes `None` and empties every drive. Rationale: emptying other drives silently destroys recoverable user files.
- **Age check by default**: `safe_rmtree` skips files modified within `days_old` (CLI default 1; Prefetch/CBS/crash dumps override to 7).
- **Locked file tolerance**: `is_file_locked()` via `O_EXCL` open; locked files are skipped silently.
- **Read-only handling**: `safe_delete` calls `os.chmod(path, stat.S_IWRITE)` before `os.remove`.
- **Admin detection**: `is_admin()` via `ctypes.windll.shell32.IsUserAnAdmin`. Non-admin runs warn but continue.
- **Dual logging + rotation (v3.0)**: console INFO+ (adjustable), `cleaner.log` DEBUG+ for audit; the log rotates at 5MB to `.1`/`.2`. Path is absolute (project root), not CWD-relative.
- **DISM progress**: `_run_dism_with_progress()` parses stdout for a live `[==== xx% ====]` bar.
- **Color output**: `Colors` class auto-enables Windows 10+ ANSI via `SetConsoleMode`.
- **run.bat encoding**: saved as **GBK (936)** with `chcp 936`, because cmd.exe parses batch files with the console code page — a UTF-8 .bat renders Chinese menu text as 锟斤拷 mojibake.

### Soft-cache migration (v3.1)

- **Whitelist, never discovery**, for *writes*: `soft_targets.TARGETS` is the only source of paths the tool may move. `soft_scan.discover_unknown()` may *report* big dirs outside the whitelist but can never act on them. Rationale: `AppData\Local\Doubao` holds both program modules and chat data; `Chrome\User Data` holds bookmarks and passwords. Guessing from directory names gets it wrong.
- **Four strategies**: `config` (tool writes a user env var), `junction` (tool builds a directory junction, needs `MOVE` confirmation), `official` (guidance only — Steam / Docker / Adobe / WeChat chat files), `never` (bookmark stores, program bodies, WindowsApps — never migratable). `test_soft.py` asserts `never`/`official` never appear in `migratable()`.
- **Size counting must not cross junctions** (`soft_scan.dir_size_no_reparse`): a C→D junction counted by following it would report D:'s data as C: usage and invert the whole conclusion.
- **Migration order is copy → verify count → rename source → create junction → delete old**: never delete-first. Any step failing triggers a rollback to the pre-run state; the original dir is renamed (`*_old`), not deleted, until the junction is proven created.
- **Three pre-checks** before any move: related process not running (locked files produce incomplete snapshots), target drive has ≥1.05× + 1GB free, source is not already a junction.
- **Env var broadcast**: `set_user_env` writes `HKCU\Environment` then broadcasts `WM_SETTINGCHANGE`; only newly started processes pick it up.
- **No "move installed program" feature, ever**: an installed app is five coupled things (program dir, `Uninstall` key, service `ImagePath`, COM `InprocServer32`, shortcuts/tasks). Moving only the directory breaks the other four. The only reliable path is uninstall + reinstall to the target drive — a human decision, not automation.

## Scheduled task

`update_task.bat` registers a Task Scheduler job named `SystemCleaner`:
- Runs daily, as `SYSTEM`, highest privileges
- Executes `cleaner.py --profile standard --quiet --no-confirm`
- Output redirected to `cleaner_report.log`
- Deliberately **standard, not deep** — restore points and Windows.old are judgement calls for a human
- To migrate paths: edit the `PROJECT` / `PYTHON` variables at the top, then re-run
