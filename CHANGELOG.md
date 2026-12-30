# 更新日志（CHANGELOG）

本文件记录 `phnix-nacos-mcp` 每个版本的迭代内容，并与 GitHub Releases 的发布说明保持同步。

## 版本号规则

自 `2026.1.0.0` 起采用四级版本号 **`年份.新功能.紧急修复.Bug修复`**（符合 PEP 440 版本规范）：

- **一级（年份）**：公历年份，如 `2026`。跨年发布新版本时自动进入新年度的起点（如 `2027.1.0.0`）。
- **二级（新功能）**：发布新功能或重要特性迭代时 `+1`，三级、四级归 `0`（如 `2026.1.0.0` → `2026.2.0.0`）。
- **三级（紧急修复）**：发布线上紧急修复（Hotfix）时 `+1`，四级归 `0`（如 `2026.2.0.0` → `2026.2.1.0`）。
- **四级（Bug 修复）**：日常 Bug 修复或小优化时 `+1`（如 `2026.2.1.0` → `2026.2.1.1`）。

对应的 Git 标签格式为 `v` + 版本号（例如 `v2026.1.0.0`）。详细发版流程见 [docs/RELEASE.md](docs/RELEASE.md)。

---

## [2026.1.0.0] - 2026-12-30

首个采用四级版本规范发布的版本（版本排序高于历史版本 `1.0.0`，已安装旧版的用户可直接通过 `pip install -U phnix-nacos-mcp` 升级）。

### 新功能

- **可插拔 OAuth 2.1 认证体系**：新增 `PhnixNacosMCP(..., auth_config=...)` 统一入口、`BaseAuthConfig` / `OAuthAuthConfig` / `TokenAuthConfig`，内置 `McpOAuthBroker` 对外提供标准 OAuth 2.1 授权码 + PKCE（S256）、动态客户端注册（DCR）、Token 刷新轮换与撤销，自动挂载 `/.well-known/` 发现端点。
- **内置钉钉登录 `DingTalkAuth`**：支持环境变量 `DINGTALK_CLIENT_ID` / `DINGTALK_CLIENT_SECRET`（兼容 `DINGTALK_APP_KEY` / `DINGTALK_APP_SECRET`）与自定义 `callback_url`，自动挂载回调路由并校验回调地址合法性。
- **自定义账号密码登录 `CustomPasswordAuth`**：传入一个异步校验函数即可接入自有账号体系，内置登录表单与错误重试提示。
- **纯 Token 校验 `TokenAuthConfig`**：支持直接通过 `TokenVerifier` 校验 Bearer Token，无需登录跳转。
- **多登录方式与自定义身份源扩展**：新增多态接口 `BaseAuthProvider`，支持接入任意第三方 OAuth 2.0 / SSO（含后续内部 OAuth2 平台）；多个身份源同时启用时自动展示登录方式选择页，支持 `?provider=` 指定身份源。
- **内置「Phnix MCP 授权成功」页面与统一错误页**：登录成功后展示登录人昵称，约 1.5 秒自动携带 `code`、`state` 跳回 MCP 客户端 `redirect_uri`，也支持点击按钮立即跳转。
- **工具内获取登录态**：新增 `get_current_user()`、`get_upstream_token()`、`get_current_access_token()`，方便在业务工具中读取当前登录人与上游凭证。
- **工具出参 `outputSchema` 全链路支持**：新增 `phnix_nacos_mcp.model` 扩展模型（`PhnixMcpTool`、`PhnixMcpToolSpecification`、`PhnixMcpServerDetailInfo` 等）与 `PhnixNacosAIService`，自动将工具返回类型生成的 `outputSchema` 发布到 Nacos，并在查询和订阅回调中完整保留。
- **强类型与类型检查支持**：随包附带 `py.typed`，兼容 Pyright `standard` 模式与 PyCharm 严格覆盖检查；修复了 `NacosSettings` 部分可选字段传 `None` 时的兼容问题。

### Bug 修复

- 修复 Nacos AI 服务初始化时产生孤儿 redo 定时任务、每 30 秒打印 `Grpc Connection is disconnect, skip current redo task` 警告的问题。
- 修复服务关闭（`shutdown()`）时 redo 后台监听任务未被取消导致的协程泄漏。
- 移除冗余的自定义缓存与订阅管理器（`mcp_server_info_cache.py`、`mcp_server_subscribe_manager.py`），统一复用上游订阅缓存机制，保证工具变更回调稳定触发。

### 优化与文档

- 重构 Nacos MCP 注册与生命周期管理：完善同名同版本兼容性检查、注册失败自动清理、`serviceRef` 完整性校验及空值保护。
- 按 SDK 使用者视角重写 `README.md`：增加完整目录，提供快速开始、工具与出参 Schema 规范、Nacos 控制台查看位置对照、四类鉴权接入示例、客户端连接配置及常见问题排查。
- 建立四级版本号规范、`CHANGELOG.md` 迭代记录与版本递增工具 `scripts/release.py`。
- 完善 `.gitignore` 与打包配置，清理仓库中的本地调试脚本与日志文件。

## [1.0.0] - 2026-04-09

### 新功能

- 支持将 MCP 服务按版本发布到 Nacos 注册中心（`NacosAIService` 发布与查询）。
- 支持工具入参 Schema 和出参解析，支持版本管理与 `serviceRef` 绑定。
- 支持 `stdio`、`sse`、`streamable-http` 三种传输协议。

## [0.1.0] - 2026-04-08

### 新功能

- 初始版本：支持基本的 MCP 服务器注册到 Nacos 功能。
- 支持 `stdio`、`sse`、`streamable-http` 传输协议。

> 注：该版本文件已在 PyPI 标记为 yanked（撤回），请使用更高版本。
