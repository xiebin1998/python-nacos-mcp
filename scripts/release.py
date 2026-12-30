"""版本递增、CHANGELOG 检查与一键发版工具（仅依赖标准库，支持 Python 3.10+）。"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import select
import shutil
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
INIT_FILE = ROOT / "src" / "phnix_nacos_mcp" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
PIP_TOKEN_FILE = ROOT / "pip_token"

VERSION_RE = re.compile(r"^\d{4}\.\d+\.\d+\.\d+$")
PLACEHOLDER = "在此填写"

KNOWN_GITHUB_IPS = [
    "140.82.114.3",
    "140.82.112.3",
    "140.82.116.4",
    "20.27.177.113",
    "20.205.243.166",
    "20.200.245.247",
    "57.155.223.240",
]


def run_cmd(cmd: list[str], env: dict | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    merged_env = dict(os.environ, PYTHONUTF8="1")
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=merged_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def read_pyproject_version() -> str:
    return read_pyproject_field("version")


def read_pyproject_field(field: str) -> str:
    text = PYPROJECT.read_text(encoding="utf-8")
    m = re.search(rf'^{re.escape(field)}\s*=\s*"([^"]+)"', text, flags=re.MULTILINE)
    if not m:
        raise SystemExit(f"未在 pyproject.toml 中找到 {field} 字段")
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
    print(f"下一步：打开 CHANGELOG.md 填写 [{new}] 的迭代内容，然后执行 python scripts/release.py publish")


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


def _python_for_build() -> str:
    candidates: list[str] = []
    for p in (sys.executable, shutil.which("python") or "", "D:/ITDevelopTools/python/python.exe"):
        if p and p not in candidates:
            candidates.append(p)
    for py in candidates:
        try:
            r = run_cmd([py, "-c", "import build, twine, setuptools"], timeout=30)
            if r.returncode == 0:
                return py
        except Exception:
            continue
    raise SystemExit("未找到含 build/twine/setuptools 的 Python，请执行: python -m pip install build twine setuptools")


def build_packages(py: str, version: str) -> list[Path]:
    for d in [ROOT / "dist", ROOT / "build", *ROOT.glob("src/*.egg-info")]:
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)

    r = run_cmd([py, "-m", "build", "--no-isolation"], timeout=300)
    if r.returncode != 0:
        print((r.stdout + "\n" + r.stderr)[-3000:], file=sys.stderr)
        raise SystemExit("构建失败")

    dist = ROOT / "dist"
    wheels = sorted(dist.glob(f"*-{version}-*.whl"))
    sdists = sorted(dist.glob(f"*-{version}.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise SystemExit(f"dist 产物数量异常: wheels={wheels}, sdists={sdists}")
    files = [wheels[0], sdists[0]]

    r2 = run_cmd([py, "-m", "twine", "check", *[str(f) for f in files]], timeout=120)
    if r2.returncode != 0:
        print(r2.stdout + "\n" + r2.stderr, file=sys.stderr)
        raise SystemExit("twine check 失败")
    for f in files:
        print(f"[OK] 构建完成: dist/{f.name}（twine check PASSED）")
    return files


def pypi_version_exists(pkg_name: str, version: str) -> bool:
    url = f"https://pypi.org/pypi/{pkg_name}/{version}/json"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("info", {}).get("version") == version
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        return False
    except Exception:
        return False


def upload_pypi(py: str, files: list[Path], pkg_name: str, version: str) -> None:
    if pypi_version_exists(pkg_name, version):
        print(f"[OK] PyPI 已存在 {pkg_name}=={version}，跳过重复上传")
        return

    token = os.environ.get("TWINE_PASSWORD", "").strip()
    if not token and PIP_TOKEN_FILE.exists():
        token = PIP_TOKEN_FILE.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if not token:
        raise SystemExit(f"未找到 PyPI 令牌：请把 pypi- 开头的令牌写入 {PIP_TOKEN_FILE} 或设置 TWINE_PASSWORD")

    r = run_cmd(
        [
            py, "-m", "twine", "upload", "--non-interactive", "--disable-progress-bar",
            *[str(f) for f in files],
        ],
        env={"TWINE_USERNAME": "__token__", "TWINE_PASSWORD": token},
        timeout=600,
    )
    out = (r.stdout + "\n" + r.stderr).replace(token, "***")
    if r.returncode != 0:
        print(out[-3000:], file=sys.stderr)
        raise SystemExit("PyPI 上传失败")

    for _ in range(10):
        if pypi_version_exists(pkg_name, version):
            print(f"[OK] PyPI 已发布并可查询: https://pypi.org/project/{pkg_name}/{version}/")
            return
        time.sleep(3)
    raise SystemExit("PyPI 上传后 30 秒内未查到版本，请稍后访问 PyPI 页面确认")


def verify_pypi() -> None:
    version = read_pyproject_version()
    pkg_name = read_pyproject_field("name")
    if not pypi_version_exists(pkg_name, version):
        print(f"[FAIL] PyPI 上未查到 {pkg_name}=={version}", file=sys.stderr)
        raise SystemExit(1)
    print(f"[OK] PyPI 上已可安装 {pkg_name}=={version}")


def _tls_ip_ok(ip: str) -> bool:
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((ip, 443), timeout=6) as raw:
            with ctx.wrap_socket(raw, server_hostname="github.com"):
                return True
    except Exception:
        return False


def _find_github_ips() -> list[str]:
    ips = list(KNOWN_GITHUB_IPS)
    try:
        for info in socket.getaddrinfo("github.com", 443):
            ip = info[4][0]
            if ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
        good = [ip for ip, ok in zip(ips, ex.map(_tls_ip_ok, ips)) if ok]
    if not good:
        raise SystemExit("未探测到可用的 github.com IP，请检查网络或开启本机代理后重试")
    return good


class _ConnectRelayHandler(socketserver.BaseRequestHandler):
    ips: list[str] = []

    def handle(self):
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = self.request.recv(4096)
            if not chunk:
                return
            data += chunk
        parts = data.split(b"\r\n", 1)[0].decode("latin1").split()
        if len(parts) < 2 or parts[0].upper() != "CONNECT":
            self.request.sendall(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
            return
        host, port = parts[1].rsplit(":", 1)
        targets = [host] if host != "github.com" else self.ips
        upstream = None
        for target in targets:
            try:
                upstream = socket.create_connection((target, int(port)), timeout=10)
                break
            except Exception:
                upstream = None
        if upstream is None:
            self.request.sendall(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            return
        try:
            self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            socks = [self.request, upstream]
            while True:
                r, _, _ = select.select(socks, [], [], 60)
                if not r:
                    break
                for s in r:
                    buf = s.recv(65536)
                    if not buf:
                        return
                    other = upstream if s is self.request else self.request
                    other.sendall(buf)
        except Exception:
            pass
        finally:
            try:
                upstream.close()
            except Exception:
                pass


class _RelayServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def git_push_with_fallback(ref_args: list[str]) -> None:
    def _do(extra: list[str]) -> subprocess.CompletedProcess:
        return run_cmd(["git", *extra, "push", "origin", *ref_args], timeout=180)

    try:
        r = _do([])
        if r.returncode == 0:
            lines = (r.stdout + "\n" + r.stderr).strip().splitlines()
            for line in lines[-4:]:
                print(line)
            return
        print("[INFO] 直连 git push 失败，自动启用临时本地转发重试（不改 git 配置与 hosts）...")
    except subprocess.TimeoutExpired:
        print("[INFO] 直连 git push 超时，自动启用临时本地转发重试...")

    ips = _find_github_ips()
    handler = type("Handler", (_ConnectRelayHandler,), {"ips": ips})
    srv = _RelayServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        r2 = _do(["-c", f"http.proxy=http://127.0.0.1:{port}"])
    finally:
        srv.shutdown()
        srv.server_close()

    if r2.returncode != 0:
        print((r2.stdout + "\n" + r2.stderr).strip(), file=sys.stderr)
        raise SystemExit("git push 失败")
    lines = (r2.stdout + "\n" + r2.stderr).strip().splitlines()
    for line in lines[-4:]:
        print(line)


def git_commit_and_push_master(version: str) -> None:
    r = run_cmd(["git", "add", "--", "pyproject.toml", "src/phnix_nacos_mcp/__init__.py", "CHANGELOG.md"])
    if r.returncode != 0:
        raise SystemExit(f"git add 失败: {r.stderr}")
    diff = run_cmd(["git", "diff", "--cached", "--quiet"])
    if diff.returncode != 0:
        c = run_cmd(["git", "commit", "-m", f"发布版本 v{version}"])
        if c.returncode != 0:
            raise SystemExit(f"git commit 失败: {c.stderr}")
        print(f"[OK] 已提交版本发布提交: 发布版本 v{version}")
    else:
        print("[OK] 版本文件无未提交改动，跳过 commit")

    git_push_with_fallback(["master"])
    print("[OK] master 已推送到 GitHub")


def ensure_tag_and_push(version: str) -> None:
    tag = f"v{version}"
    local = run_cmd(["git", "rev-parse", "-q", "--verify", f"refs/tags/{tag}"])
    if local.returncode != 0:
        t = run_cmd(["git", "tag", "-a", tag, "-m", tag])
        if t.returncode != 0:
            raise SystemExit(f"创建标签失败: {t.stderr}")
    git_push_with_fallback([tag])
    print(f"[OK] 附注标签已推送: {tag}")


def _github_token() -> str:
    for k in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(k, "").strip():
            return os.environ[k].strip()
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    r = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, timeout=30,
    )
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            if line.startswith("password="):
                return line[len("password="):].strip()
    raise SystemExit("未获取到 GitHub Token（请确认 git 已登录 GitHub 凭据，或设置 GITHUB_TOKEN 环境变量）")


def _repo_slug() -> str:
    r = run_cmd(["git", "config", "--get", "remote.origin.url"])
    url = r.stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    if not m:
        raise SystemExit(f"无法从 remote.origin.url 解析仓库: {url}")
    return m.group(1)


def _api(method: str, url: str, token: str, payload: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "phnix-nacos-mcp-release",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"message": raw[:500]}


def github_release(version: str) -> str:
    tag = f"v{version}"
    body = _extract_section(CHANGELOG.read_text(encoding="utf-8"), version)
    if not body:
        raise SystemExit(f"CHANGELOG.md 中未找到 [{version}] 正文")
    token = _github_token()
    repo = _repo_slug()
    base = f"https://api.github.com/repos/{repo}/releases"

    code, existing = _api("GET", f"{base}/tags/{tag}", token)
    if code == 200:
        code2, data = _api("PATCH", f"{base}/{existing['id']}", token, {
            "name": tag, "body": body, "draft": False, "prerelease": False,
        })
        if code2 != 200:
            raise SystemExit(f"更新 GitHub Release 失败 ({code2}): {data.get('message')}")
        print(f"[OK] GitHub Release 已更新: {data['html_url']}")
        return data["html_url"]

    code3, data = _api("POST", base, token, {
        "tag_name": tag, "target_commitish": "master", "name": tag,
        "body": body, "draft": False, "prerelease": False,
    })
    if code3 not in (200, 201):
        raise SystemExit(f"创建 GitHub Release 失败 ({code3}): {data.get('message')}")
    print(f"[OK] GitHub Release 已创建: {data['html_url']}")
    return data["html_url"]


def publish() -> None:
    check()
    version = read_pyproject_version()
    pkg_name = read_pyproject_field("name")

    git_commit_and_push_master(version)
    py = _python_for_build()
    files = build_packages(py, version)
    upload_pypi(py, files, pkg_name, version)
    ensure_tag_and_push(version)
    rel_url = github_release(version)

    print("")
    print(f"[DONE] {pkg_name} {version} 发版完成：")
    print(f"  PyPI:           https://pypi.org/project/{pkg_name}/{version}/")
    print(f"  GitHub Release: {rel_url}")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="phnix-nacos-mcp 版本与一键发版工具")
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
    sub.add_parser("current", help="输出当前 pyproject.toml 中的版本号")
    sub.add_parser("verify-pypi", help="检查 PyPI 上是否已能查到当前版本")
    sub.add_parser("publish", help="一键执行：检查→提交推送 master→构建→上传 PyPI→打标签推送→创建/更新 GitHub Release（可重复执行）")

    args = parser.parse_args()
    if args.cmd == "bump":
        bump(args.kind)
    elif args.cmd == "notes":
        notes(args.version, args.output)
    elif args.cmd == "check":
        check()
    elif args.cmd == "current":
        print(read_pyproject_version())
    elif args.cmd == "verify-pypi":
        verify_pypi()
    elif args.cmd == "publish":
        publish()


if __name__ == "__main__":
    main()
