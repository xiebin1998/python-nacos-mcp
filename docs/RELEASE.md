# 发版手册（照抄执行，不用背）

在 Git Bash 里按顺序执行下面 1～5 步即可。发版全程只有 **3 个核心动作**：递增版本号 → 填 CHANGELOG → 执行 `publish`。

也可以直接对 AI 说：「帮我发版，本次内容是：……」，它会按本手册跑完全部步骤。

## 正式步骤

### 1. 递增版本号

本次只留一行不注释执行（默认发「普通 Bug 修复」）：

```bash
python scripts/release.py bump fix
# python scripts/release.py bump hotfix
# python scripts/release.py bump new
```

期望输出（示例，版本号以你实际递增为准）：

```text
版本已更新: 2026.1.0.0 -> 2026.1.0.1（Git 标签将为 v2026.1.0.1）
下一步：打开 CHANGELOG.md 填写 [2026.1.0.1] 的迭代内容，然后执行 python scripts/release.py publish
```

### 2. 填写本次迭代内容

```bash
python -c "import os; os.startfile('CHANGELOG.md')"
```

期望结果：系统自动用默认编辑器打开 `CHANGELOG.md`，且文件最上面已经多出了新版本的段落骨架。

在文件最上面的新版本段落里，把 `在此填写本次迭代内容` 改成真实内容后按 `Ctrl+S` 保存（类似这样）：

```markdown
## [2026.1.0.1] - 2026-12-30

### Bug 修复

- 修复了授权回调偶发失败的问题
```

期望结果：保存后的文件中，新版本段落里不再出现 `在此填写` 四个字。

### 3. 发布前检查与单元测试

```bash
python scripts/release.py check
PYTHONPATH=src .venv/Scripts/python.exe -B -X utf8 -m unittest discover -s tests
```

期望输出：出现 `[OK] 版本号一致 (...)`，末尾出现 `OK`（例如 `Ran 17 tests ... OK`）。

### 4. 一键发版

```bash
python scripts/release.py publish
```

期望输出（示例）：最后出现 `[DONE]` 以及 PyPI 和 GitHub Release 两个链接。

```text
[OK] master 已推送到 GitHub
[OK] 构建完成: dist/phnix_nacos_mcp-2026.1.0.1-py3-none-any.whl（twine check PASSED）
[OK] 构建完成: dist/phnix_nacos_mcp-2026.1.0.1.tar.gz（twine check PASSED）
[OK] PyPI 已发布并可查询: https://pypi.org/project/phnix-nacos-mcp/2026.1.0.1/
[OK] 附注标签已推送: v2026.1.0.1
[OK] GitHub Release 已创建: https://github.com/xiebin1998/python-nacos-mcp/releases/tag/v2026.1.0.1

[DONE] phnix-nacos-mcp 2026.1.0.1 发版完成：
  PyPI:           https://pypi.org/project/phnix-nacos-mcp/2026.1.0.1/
  GitHub Release: https://github.com/xiebin1998/python-nacos-mcp/releases/tag/v2026.1.0.1
```

### 5. 复查 PyPI 已可安装

```bash
python scripts/release.py verify-pypi
```

期望输出：`[OK] PyPI 上已可安装 phnix-nacos-mcp==<第 1 步的新版本号>`。

---

## 附录 1：第 1 步 `new` / `hotfix` / `fix` 怎么选

四级版本号格式为 `年份.新功能.紧急修复.Bug修复`（`YYYY.F.H.B`），对应的 Git 标签自动为 `v` + 版本号（如 `v2026.1.0.1`）。

| 本次改了什么 | 第 1 步执行的命令 | 版本号怎么变（以 `2026.1.0.0` 为例） |
|---|---|---|
| 加了新功能、新接口、新模型 | `python scripts/release.py bump new` | 第二位 +1，后两位归 0 → `2026.2.0.0` |
| 线上紧急问题修复（Hotfix） | `python scripts/release.py bump hotfix` | 第三位 +1，第四位归 0 → `2026.1.1.0` |
| 普通 Bug 修复、小优化 | `python scripts/release.py bump fix` | 第四位 +1 → `2026.1.0.1` |
| 跨年了第一次发版 | 上面任意一种 | 自动变成 `{今年}.1.0.0` → `2027.1.0.0` |

注意：PyPI 上发过的版本号永远不能重发或覆盖；发错了就递增版本号重新走流程，不要复用旧版本号。

## 附录 2：`publish` 一条命令替你做了什么

1. 先跑 `check`：版本号不一致或 CHANGELOG 没填好会直接停下，不会上传坏包。
2. 只提交 `pyproject.toml`、`src/phnix_nacos_mcp/__init__.py`、`CHANGELOG.md` 三个文件（提交信息 `发布版本 vX.Y.Z.W`）并推送 `master`，不会把你其他未提交的代码带进仓库。
3. 自动挑选装有 `build`、`twine` 的 Python（本机全局 Python），清空 `dist/`、`build/` 重新构建并跑 `twine check`。
4. 从根目录 `pip_token`（或环境变量 `TWINE_PASSWORD`）读取令牌上传到 PyPI，全程不打印令牌；上传后轮询 PyPI 接口确认能查到。
5. 打附注标签 `vX.Y.Z.W` 并推送到 GitHub。
6. 用本机 git 已保存的 GitHub 登录凭据调 GitHub API 创建 Release（标题 `vX.Y.Z.W`，正文取 CHANGELOG 该版本段落），不需要安装 `gh` 命令行。

## 附录 3：出错了照这里处理

- **报 `包含占位文字` / `版本号不一致` / `缺少 [...] 版本段落`**
  回到第 2 步打开 `CHANGELOG.md` 改好并保存，然后从第 3 步重新执行。

- **报 `未找到 PyPI 令牌` 或 PyPI `403 Invalid API Token`**
  把新的 `pypi-...` 令牌单独一行写入仓库根目录的 `pip_token` 文件并保存，然后重新执行：
  ```bash
  python scripts/release.py publish
  ```

- **第 4 步跑到一半失败、超时、或手动按了 Ctrl+C**
  直接再执行一次同一条命令即可（脚本支持断点重跑，不会重复报错）：
  ```bash
  python scripts/release.py publish
  ```
  已推过的 `master` 会提示最新、已传上 PyPI 的版本会自动跳过上传、已存在的标签直接推送同步、已存在的 Release 会自动用 CHANGELOG 最新正文更新。

- **`git push` 报 `Failed to connect to github.com port 443`（GitHub 超时）**
  `publish` 内置了自动重试：直连失败时会自动探测可用的 GitHub IP，起一个仅本机临时使用的转发端口重推（不改你的 git 配置、不改 hosts，TLS 证书仍正常校验）。看到 `[INFO] 直连 git push 失败，自动启用临时本地转发重试...` 属于正常自动恢复，等它跑完即可；若连备用 IP 也不通，先开启你的代理软件，再重跑一次 `python scripts/release.py publish`。

- **只改了 CHANGELOG 文案，想同步刷新 GitHub Release（不重发包）**
  ```bash
  PYTHONUTF8=1 python -c "import sys;sys.path.insert(0,'scripts');import release;release.check();release.github_release(release.read_pyproject_version())"
  ```
  期望输出：`[OK] GitHub Release 已更新: https://github.com/.../releases/tag/v...`。

## 附录 4：常用单条小命令

```bash
python scripts/release.py current      # 只查看当前版本号
python scripts/release.py check        # 只检查版本号和 CHANGELOG，不发布
python scripts/release.py notes        # 打印当前版本在 CHANGELOG 里的正文
python scripts/release.py notes 2026.1.0.0 -o release-notes.md   # 导出指定版本正文到文件
```
