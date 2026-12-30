"""版本号递增、CHANGELOG 提取与发布前检查工具（仅依赖 Python 标准库，支持 Python 3.10+）。"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
INIT_FILE = ROOT / "src" / "phnix_nacos_mcp" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"

VERSION_RE = re.compile(r"^\d{4}\.\d+\.\d+\.\d+$")
PLACEHOLDER = "在此填写"


def read_pyproject_version() -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    if not m:
        raise SystemExit("未在 pyproject.toml 中找到 version 字段")
    return m.group(1)


def read_init_version() -> str:
    text = INIT_FILE.read_text(encoding="utf-8")
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    if not m:
        raise SystemExit("未在 __init__.py 中找到 __version__ 字段")
    return m.group(1)


def calc_next_version(current: str, kind: str, today: date | None = None) -> str:
    """四级版本号：年份.新功能.紧急修复.Bug修复；跨年发版自动进入新年度的 .1.0.0。"""
    today = today or date.today()
    nums = [int(x) for x in current.lstrip("v").split(".") if x.isdigit()]
    if not nums or len(nums) != len(current.lstrip("v").split(".")) or len(nums) > 4:
        raise SystemExit(f"当前版本号格式无法解析: {current!r}，请先手动改为四级版本号")
    year, feat, hotfix, bug = (nums + [0] * 4)[:4]

    if today.year > year:
        return f"{today.year}.1.0.0"
    year = max(year, today.year)
    if kind == "new":
        feat, hotfix, bug = feat + 1, 0, 0
    elif kind == "hotfix":
        hotfix, bug = hotfix + 1, 0
    elif kind == "fix":
        bug = bug + 1
    else:
        raise SystemExit(f"未知递增类型: {kind}")
    return f"{year}.{feat}.{hotfix}.{bug}"


def _replace_once(text: str, pattern: str, label: str, version: str) -> str:
    new_text, count = re.subn(
        pattern,
        lambda m: f"{m.group(1)}{version}{m.group(2)}",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise SystemExit(f"替换版本号失败: {label}")
    return new_text


def write_versions(version: str) -> None:
    py_text = PYPROJECT.read_text(encoding="utf-8")
    PYPROJECT.write_text(
        _replace_once(py_text, r'^(version\s*=\s*")[^"]*(")', "pyproject.toml", version),
        encoding="utf-8",
        newline="\n",
    )
    init_text = INIT_FILE.read_text(encoding="utf-8")
    INIT_FILE.write_text(
        _replace_once(init_text, r'^(__version__\s*=\s*")[^"]*(")', "__init__.py", version),
        encoding="utf-8",
        newline="\n",
    )


def _extract_section(changelog_text: str, version: str) -> str | None:
    found = False
    body: list[str] = []
    for line in changelog_text.splitlines():
        if line.startswith("## "):
            m = re.match(r"^##\s+\[?v?([0-9]+(?:\.[0-9]+){0,3})\]?(?:\s+-.*)?$", line)
            if found:
                break
            if m and m.group(1) == version:
                found = True
                continue
        elif line.startswith("##") and not line.startswith("###"):
            if found:
                break
        if found:
            body.append(line)
    if not found:
        return None
    while body and (not body[-1].strip() or body[-1].strip() == "---"):
        body.pop()
    while body and not body[0].strip():
        body.pop(0)
    return "\n".join(body)


def has_version_header(changelog_text: str, version: str) -> bool:
    return _extract_section(changelog_text, version) is not None


def bump(kind: str) -> None:
    old = read_pyproject_version()
    new = calc_next_version(old, kind)
    write_versions(new)

    text = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.exists() else "# 更新日志\n\n"
    if not has_version_header(text, new):
        section = {"new": "新功能", "hotfix": "紧急修复", "fix": "Bug 修复"}[kind]
        block = (
            f"## [{new}] - {date.today().isoformat()}\n\n"
            f"### {section}\n\n"
            f"- {PLACEHOLDER}本次迭代内容\n\n"
        )
        m = re.search(r"^##\s+\[", text, flags=re.MULTILINE)
        if m:
            text = text[: m.start()] + block + text[m.start():]
        else:
            text = text.rstrip() + "\n\n" + block
        CHANGELOG.write_text(text, encoding="utf-8", newline="\n")

    print(f"版本已更新: {old} -> {new}（Git 标签将为 v{new}）")
    print(f"下一步：编辑 CHANGELOG.md 填写 [{new}] 的迭代内容，然后执行 python scripts/release.py check")


def notes(version: str | None, output: str | None) -> None:
    version = version or read_pyproject_version()
    if not CHANGELOG.exists():
        raise SystemExit("CHANGELOG.md 不存在")
    body = _extract_section(CHANGELOG.read_text(encoding="utf-8"), version)
    if body is None:
        raise SystemExit(f"CHANGELOG.md 中未找到版本 [{version}] 的段落")
    if output:
        Path(output).write_text(body + "\n", encoding="utf-8", newline="\n")
        print(f"已写入发布说明: {output}")
    else:
        print(body)


def check() -> None:
    errors: list[str] = []
    py_v = read_pyproject_version()
    init_v = read_init_version()
    if py_v != init_v:
        errors.append(f"版本号不一致: pyproject.toml={py_v}, __init__.py={init_v}")
    if not VERSION_RE.match(py_v):
        errors.append(f"版本号 {py_v!r} 不符合四级规范 YYYY.F.H.B（如 2026.1.0.0）")

    if not CHANGELOG.exists():
        errors.append("缺少 CHANGELOG.md")
    else:
        body = _extract_section(CHANGELOG.read_text(encoding="utf-8"), py_v)
        if body is None:
            errors.append(f"CHANGELOG.md 缺少 [{py_v}] 版本段落")
        elif not body.strip() or PLACEHOLDER in body:
            errors.append(f"CHANGELOG.md 中 [{py_v}] 的内容为空或仍包含占位文字，请先填写本次迭代内容")

    if errors:
        for e in errors:
            print(f"[FAIL] {e}", file=sys.stderr)
        raise SystemExit(1)
    print(f"[OK] 版本号一致 ({py_v})，CHANGELOG 内容已就绪，Git 标签应为 v{py_v}")


def main() -> None:
    parser = argparse.ArgumentParser(description="phnix-nacos-mcp 版本与发版辅助工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bump = sub.add_parser("bump", help="递增版本号并更新 pyproject.toml、__init__.py 和 CHANGELOG 骨架")
    p_bump.add_argument(
        "kind",
        choices=["new", "hotfix", "fix"],
        help="new=新功能(二级+1)，hotfix=紧急修复(三级+1)，fix=Bug修复(四级+1)",
    )

    p_notes = sub.add_parser("notes", help="提取指定版本在 CHANGELOG 中的更新说明正文")
    p_notes.add_argument("version", nargs="?", default=None, help="版本号，默认取 pyproject.toml 当前版本")
    p_notes.add_argument("-o", "--output", default=None, help="输出到指定文件（UTF-8），默认打印到控制台")

    sub.add_parser("check", help="发布前检查版本号一致性、格式及 CHANGELOG 完整性")

    args = parser.parse_args()
    if args.cmd == "bump":
        bump(args.kind)
    elif args.cmd == "notes":
        notes(args.version, args.output)
    elif args.cmd == "check":
        check()


if __name__ == "__main__":
    main()
