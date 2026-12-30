# 版本管理与发版规范（维护者手册）

本文面向 SDK 维护者，规定 `phnix-nacos-mcp` 的版本号规则、Git/GitHub 标签规范、迭代记录（CHANGELOG）写法以及发布到 PyPI 的标准步骤。

## 1. 四级版本号规范

版本号采用四段纯数字：**`YYYY.F.H.B`**（即 `年份.新功能.紧急修复.Bug修复`），例如 `2026.1.0.0`。

- 符合 Python 打包标准 **PEP 440**（PyPI 合法版本号，数字逐段比较大小）。
- 自 `2026.1.0.0` 起生效，天然高于历史三段版本 `1.0.0`（`2026 > 1`），老用户执行 `pip install -U phnix-nacos-mcp` 可平滑升级。

| 级别 | 名称 | 含义 | 什么时候递增 | 递增示例 |
|---|---|---|---|---|
| 一级 `YYYY` | 年份 | 公历年份 | 跨年时切换到新年份，并从 `{新年}.1.0.0` 开始 | `2026.3.2.5` → `2027.1.0.0` |
| 二级 `F` | 新功能 | 新特性、新模块、较大功能迭代（含不兼容调整） | `bump new`：二级 `+1`，三级、四级归 `0` | `2026.1.0.0` → `2026.2.0.0` |
| 三级 `H` | 紧急修复 | 线上紧急问题修复（Hotfix，需尽快发版） | `bump hotfix`：三级 `+1`，四级归 `0` | `2026.2.0.0` → `2026.2.1.0` |
| 四级 `B` | Bug 修复 | 普通 Bug 修复、小优化、文档调整（不改功能契约） | `bump fix`：四级 `+1` | `2026.2.1.0` → `2026.2.1.1` |

注意：

1. 不要用 `2026.1.0` 这种三段写法，也不要在正式版本号里加 `-alpha`、`-rc` 等后缀（统一用四段正式数字版本）。
2. **PyPI 上已上传过的版本号永远不可复用、不可覆盖**（即使删掉重传也会被 PyPI 拒绝，只能撤回 yanked）。发错版本时，递增相应级别后重新发版。
3. **版本号单一配置处**：只需通过 `scripts/release.py bump ...` 修改版本号，它会同时更新 `pyproject.toml` 的 `version` 和 `src/phnix_nacos_mcp/__init__.py` 的 `__version__`，发布前用 `check` 自动核对两者一致。

## 2. Git 与 GitHub 标签（Tag）管理

- **标签命名**：`v` + 完整四级版本号，例如 `v2026.1.0.0`。
- **标签类型**：使用带注释的附注标签（annotated tag），不要用轻量标签（lightweight tag）：

  ```bash
  git tag -a v2026.1.0.0 -m "v2026.1.0.0"
  git push origin v2026.1.0.0
  ```

- **标签指向**：标签必须指向包含该版本号 `pyproject.toml` 与对应 `CHANGELOG.md` 内容的提交（即先发版提交、推 `master`，再打标签推送）。
- **已推送标签保护**：远端标签一旦推送并对外发版，**禁止删除或强推覆盖**（不要 `git tag -d` 后重打同名远端标签）。发现问题一律按递增规则发新版本。
- **GitHub Releases**：每个远端 `v*` 标签对应一个 GitHub Release：
  - Release 标题：`v2026.1.0.0`（与标签同名）。
  - Release 内容：取 `CHANGELOG.md` 中该版本段落的正文（脚本可直接导出）。
  - 是否勾选 Pre-release：按四段正式版本规则均为正式发布，不勾 Pre-release。
  - PyPI 包链接、GitHub 仓库 Releases 页 (`https://github.com/xiebin1998/python-nacos-mcp/releases`) 与 `CHANGELOG.md` 三者内容保持一致。

## 3. 迭代内容记录（CHANGELOG）

所有版本迭代统一记录在仓库根目录 `CHANGELOG.md`：

- 每个版本一个二级标题：`## [2026.1.0.0] - 2026-12-30`（版本号 + 发布日期，方括号格式供脚本识别）。
- 版本段落内部按以下三级标题分类组织，没有内容的分类直接删除该空小节：
  - `### 新功能`（新特性、新参数、新模型）
  - `### 紧急修复`（线上紧急 Hotfix）
  - `### Bug 修复`（普通缺陷修复）
  - `### 优化与文档`（重构、性能、文档与工程改进）
- 条目写法面向使用者：写清楚「新增/修复了什么、影响哪个功能、用户怎么用或要注意什么」，不要只写内部类名缩写。

## 4. 标准发版步骤

以下命令均在仓库根目录执行。本机使用全局 `python`（已安装 `build`、`twine`、`setuptools`）进行构建和上传。

### 第 1 步：递增版本号并填写 CHANGELOG

按本次改动性质三选一：

```bash
# 新功能版本：二级 +1（例如 2026.1.0.0 -> 2026.2.0.0）
python scripts/release.py bump new

# 紧急修复版本：三级 +1（例如 2026.2.0.0 -> 2026.2.1.0）
python scripts/release.py bump hotfix

# 普通 Bug 修复版本：四级 +1（例如 2026.2.1.0 -> 2026.2.1.1）
python scripts/release.py bump fix
```

执行后打开 `CHANGELOG.md`，把新版本段落中的占位提示替换为真实的迭代条目。

### 第 2 步：发布前检查与测试

```bash
# 检查版本号一致性、四级格式及 CHANGELOG 已填写（无占位文字）
python scripts/release.py check

# 运行单元测试（使用项目 .venv，并通过 PYTHONPATH=src 确保加载本地最新源码而非旧安装包）
PYTHONPATH=src .venv/Scripts/python.exe -B -X utf8 -m unittest discover -s tests
```

### 第 3 步：提交并发版前代码到 master

将下面的版本号替换为实际版本号后执行：

```bash
git add pyproject.toml src/phnix_nacos_mcp/__init__.py CHANGELOG.md docs/RELEASE.md README.md
git commit -m "发布版本 v2026.2.0.0"
git push origin master
```

### 第 4 步：清理旧产物并构建分发包

全局 Python 已具备 `setuptools>=77.0` 和 `build`，加 `--no-isolation` 可避免联网重复下载构建依赖（跨平台 Windows Git Bash 命令）：

```bash
rm -rf dist build src/*.egg-info
python -m build --no-isolation
python -m twine check dist/*
```

构建完成后 `dist/` 下应只有当前版本的 `.whl` 和 `.tar.gz` 两个文件。

### 第 5 步：上传 PyPI

从本地 `pip_token` 文件（第一行为 `pypi-...` 令牌）或环境变量 `TWINE_PASSWORD` 读取凭证上传（不要把令牌打印出来）：

```bash
# Windows Git Bash：TWINE_USERNAME 固定为 __token__
export TWINE_USERNAME=__token__
export TWINE_PASSWORD="$(head -n 1 pip_token | tr -d '\r\n')"
python -m twine upload --non-interactive dist/phnix_nacos_mcp-*.whl dist/phnix_nacos_mcp-*.tar.gz
```

上传成功后到 <https://pypi.org/project/phnix-nacos-mcp/#history> 确认新版本已出现，并可另建临时虚拟环境执行 `pip install phnix-nacos-mcp==<新版本号>` 做安装冒烟测试。

### 第 6 步：打 Git 标签、推送并创建 GitHub Release

```bash
# 以实际版本号替换 v2026.1.0.0
VERSION=2026.1.0.0

git tag -a "v${VERSION}" -m "v${VERSION}"
git push origin "v${VERSION}"

# 导出该版本的 GitHub Release 正文
python scripts/release.py notes "${VERSION}" -o "release-notes-${VERSION}.md"
```

创建 GitHub Release 有两种方式（任选其一）：

- **网页方式（无需额外工具）**：打开 GitHub 仓库 → **Releases → Draft a new release** → 选择刚推送的 `v2026.1.0.0` 标签 → 标题填 `v2026.1.0.0` → 把导出的 `release-notes-2026.1.0.0.md` 内容粘贴到描述框 → 点击 **Publish release**。完成后删除本地临时导出的 `release-notes-*.md`。
- **命令行方式（已安装并登录 `gh` CLI 时）**：

  ```bash
  python scripts/release.py notes "${VERSION}" -o "release-notes.md"
  gh release create "v${VERSION}" --title "v${VERSION}" --notes-file release-notes.md --latest
  rm -f release-notes.md
  ```

## 5. 常见发版问题处理

- **PyPI 报 `400 File already exists` 或版本号冲突**：说明该版本已上传过。执行 `bump fix`（或对应级别）递增版本号、补充 CHANGELOG 后重新走流程。
- **PyPI 报 `403 Invalid API Token` 或权限不足**：检查 `pip_token` 里的令牌是否过期，或令牌作用范围是否只授权了 `phnix-nacos-mcp` 项目。
- **构建时下载 `setuptools` 超时**：使用 `python -m build --no-isolation`，并确保当前 `python` 的 `setuptools` 版本 `>=77.0`（`python -c "import setuptools; print(setuptools.__version__)"` 查看）。
- **忘记写 CHANGELOG 就执行检查**：`python scripts/release.py check` 会报错提示存在占位文字，填写后再重新 `check`。
