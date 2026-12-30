# Phnix Nacos MCP

基于 **FastMCP + Nacos** 的 MCP 服务端 SDK。你只需要像写普通 FastMCP 一样写工具函数，SDK 会帮你自动完成 **Nacos MCP 服务发布、服务实例注册、工具变更同步**，并且开箱支持 **钉钉登录、账号密码登录、自定义身份源和 Token 鉴权**。

- PyPI 包名：`phnix-nacos-mcp`
- 代码中导入名：`phnix_nacos_mcp`
- 要求：Python `>= 3.10`，Nacos `3.x`（需支持 MCP / AI 服务管理功能）

## 目录

- [1. 项目介绍](#1-项目介绍)
  - [1.1 这个 SDK 能帮你做什么](#11-这个-sdk-能帮你做什么)
  - [1.2 使用流程总览](#12-使用流程总览)
- [2. 开发手册](#2-开发手册)
  - [2.1 安装 SDK](#21-安装-sdk)
  - [2.2 快速开始：跑通第一个服务](#22-快速开始跑通第一个服务)
  - [2.3 编写工具与出参 Schema](#23-编写工具与出参-schema)
  - [2.4 配置 Nacos 与查看注册结果](#24-配置-nacos-与查看注册结果)
  - [2.5 选择传输协议](#25-选择传输协议)
  - [2.6 开启登录与接口鉴权](#26-开启登录与接口鉴权)
  - [2.7 在工具里获取当前登录用户](#27-在工具里获取当前登录用户)
  - [2.8 客户端怎么连接你的服务](#28-客户端怎么连接你的服务)
  - [2.9 生产部署注意事项](#29-生产部署注意事项)
- [3. 常见问题排查](#3-常见问题排查)
- [4. 许可证与反馈](#4-许可证与反馈)

---

## 1. 项目介绍

### 1.1 这个 SDK 能帮你做什么

如果你用原生 FastMCP 写了一个服务，想放到公司的 Nacos 里统一管理、并且加上登录权限，自己来做通常要写很多重复代码，还容易踩坑。用 `phnix-nacos-mcp`，你只需传一个配置对象：

| 你想要的能力 | SDK 帮你做了什么 |
|---|---|
| 服务注册到 Nacos | 启动时自动把 MCP 服务信息、工具列表（含入参 `inputSchema`、出参 `outputSchema`）、版本发布到 Nacos；HTTP 模式下同时注册服务实例（Naming），供网关或其他服务发现 |
| Nacos 上改工具描述立刻生效 | 在 Nacos 控制台修改工具描述、参数说明，或者停用/启用某个工具，运行中的服务会自动同步，不用重启 |
| 出参结构也能在 Nacos 看到 | 只要返回值写了 Python 类型注解，出参结构就会一起上报到 Nacos 的「出参配置」，查询时也不会丢 |
| 退出自动清理 | 服务停止时自动从 Nacos 注销实例、取消订阅、断开连接 |
| 钉钉 / 账号密码登录 | 不用自己写 OAuth 接口。填上钉钉应用的 Key/Secret，客户端连接时会自动弹出浏览器授权登录 |
| 对接公司 SSO / 其他登录 | 实现一个很简单的接口类就能插进来，支持多个登录方式同时开启，用户登录时自己选 |
| 已有 Token 鉴权 | 传一个 Token 校验函数即可，客户端带 `Authorization: Bearer xxx` 调用 |

### 1.2 使用流程总览

```
1. pip 安装 SDK
      ↓
2. 写工具函数（@mcp.tool），配置 Nacos 地址
      ↓
3. （可选）选择一种登录方式，传 auth_config
      ↓
4. mcp.run(transport="streamable-http") 启动服务
      ↓
5. Nacos 控制台出现 MCP 服务和实例；客户端连接 URL 即可调用工具
```

关于认证你只需要记住一个原则：**MCP 客户端那边永远是标准的 OAuth 2.1 或 Bearer Token**。不管内部用的是钉钉扫码还是账号密码，客户端连接方式都一样；上游身份源的密钥和用户 Token 只留在你的服务端，不会发给客户端。

---

## 2. 开发手册

### 2.1 安装 SDK

从 PyPI 安装：

```bash
pip install phnix-nacos-mcp
```

如果直接从 GitHub 仓库安装（适合还没发到 PyPI 或需要最新代码时）：

```bash
pip install git+https://github.com/xiebin1998/python-nacos-mcp.git
```

如果你本地已经有这份源码目录，也可以直接在虚拟环境里执行可编辑安装：

```bash
# 在 python-nacos-mcp 仓库根目录执行
pip install -e .
```

### 2.2 快速开始：跑通第一个服务

先确保本地（或测试环境）有一个可以访问的 Nacos 3.x。把下面内容保存为 `server.py` 运行：

```python
import os
from typing import Annotated

from mcp.server.fastmcp.utilities.func_metadata import ArgModelBase
from pydantic import Field

from phnix_nacos_mcp import NacosConfig, PhnixNacosMCP

# 1. 填写 Nacos 连接信息
nacos_config = NacosConfig(
    server_addr="127.0.0.1:8848",   # Nacos 地址
    namespace="public",             # 命名空间 ID（不是名称），比如 "public" 或 "dev"
    username=os.getenv("NACOS_USERNAME", "nacos"),
    password=os.getenv("NACOS_PASSWORD", "nacos"),
    service_group="mcp-endpoints",  # 实例分组（不填默认 DEFAULT_GROUP）
)

# 2. 创建服务
mcp = PhnixNacosMCP(
    name="compute-mcp",             # MCP 服务名称
    version="1.0.0",                # 服务版本
    nacos_settings=nacos_config,    # 传入 NacosConfig
    instructions="演示计算服务",
    host="0.0.0.0",
    port=18001,                     # HTTP 监听端口
)


# 3. 写工具
@mcp.tool(description="计算两个整数相加的结果")
def add(
    a: Annotated[int, Field(description="被加数")],
    b: Annotated[int, Field(description="加数")],
) -> int:
    return a + b


# 结构化入参/出参模型：继承 ArgModelBase 即可
class MyToolInput(ArgModelBase):
    a: int = Field(description="第一个数字")
    b: int = Field(description="第二个数字")


class MyToolOutput(ArgModelBase):
    sum: int = Field(description="两个数字的和")
    product: int = Field(description="两个数字的积")


@mcp.tool(description="输入两个数字，返回和与积")
def calculate(input: MyToolInput) -> MyToolOutput:
    return MyToolOutput(
        sum=input.a + input.b,
        product=input.a * input.b,
    )


# 4. 启动
if __name__ == "__main__":
    mcp.run(transport="streamable-http")
```

运行后打开 Nacos 控制台，确认这两个地方（详细说明见 [2.4 配置 Nacos 与查看注册结果](#24-配置-nacos-与查看注册结果)）：

- **MCP 管理 / AI 服务管理**：切到 `public` 命名空间，能看到 `compute-mcp`（版本 `1.0.0`），点进去能看到 `add`、`calculate` 的入参和出参结构。
- **服务管理 → 服务列表**：切到 `public` 命名空间、分组选 `mcp-endpoints`，能看到实例 `compute-mcp::1.0.0`。
- 客户端连接地址：`http://localhost:18001/mcp`。

### 2.3 编写工具与出参 Schema

工具写法完全沿用 FastMCP，客户端和大模型能看到的是工具名、描述、入参 Schema 和出参 Schema。

| 展示在 Nacos / 客户端里的内容 | 你怎么写 |
|---|---|
| 工具名称 | `@mcp.tool(name="add")` 或直接用函数名 |
| 工具描述 | `@mcp.tool(description="...")`（推荐显式写清楚用途和限制） |
| 参数类型、描述、是否必填 | `Annotated[类型, Field(description="...")]`；不给默认值就是必填 |
| 固定可选值（枚举） | `Literal["dev", "prod"]` 或 `Enum` |
| 入参结构 `inputSchema` | 直接列函数参数，或用 `ArgModelBase` 定义一个入参模型 |
| 出参结构 `outputSchema` | 写函数返回值类型注解（如 `-> int`、`-> MyOutput`） |

**示例：枚举约束 + 行为提示**

```python
from typing import Annotated, Literal
from mcp.types import ToolAnnotations
from pydantic import Field


@mcp.tool(
    description="查询指定环境下某个服务的运行状态，只读不修改数据。",
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False),
)
def get_status(
    env: Annotated[Literal["dev", "test", "prod"], Field(description="环境名称")],
    service_name: Annotated[str, Field(description="服务名，例如 order-service")],
) -> dict[str, str]:
    return {"env": env, "service": service_name, "status": "healthy"}
```

**写工具的几个实用建议**：

- 描述写「**做什么 + 什么时候用 + 限制条件**」，不要只写「查询」「处理」这类空泛词。例如：`查询指定设备近 24 小时状态，最多返回 100 条`。
- 涉及数据库、网络请求的耗时工具用 `async def` 定义。
- **改工具后怎么发布**：
  - 只是在 Nacos 控制台改描述、改参数说明、开关某个工具 → 运行中的服务会自动热更新，**不用改代码也不用重启**。
  - 增删工具、改参数类型/名称、改返回字段 → 把 `PhnixNacosMCP(version="1.0.1")` 的版本号往上加一版再启动。同名同版本不允许改入参结构，否则启动会被拒绝（详见 [2.4 配置 Nacos 与查看注册结果](#24-配置-nacos-与查看注册结果)）。

### 2.4 配置 Nacos 与查看注册结果

#### 2.4.1 NacosConfig 配置项

`NacosConfig` 在 `phnix_nacos_mcp` 中导入，传给了 `PhnixNacosMCP(nacos_settings=...)`。所有配置项如下（带默认值的都可以不写）：

| 参数 | 默认值 | 说明 |
|---|---|---|
| `server_addr` | `"127.0.0.1:8848"` | Nacos 地址（`IP:端口` 或 `域名:端口`） |
| `namespace` | `"public"` | 命名空间 **ID**（注意不是控制台上显示的中文名；自定义命名空间要去控制台复制那串 ID） |
| `username` | `None` | Nacos 登录用户名（Nacos 没开鉴权可不填） |
| `password` | `None` | Nacos 登录密码 |
| `access_key` / `secret_key` | `None` | 阿里云 MSE / RAM 的 AccessKey 和 SecretKey（使用阿里云 Nacos 时填） |
| `service_ip` | 自动获取 | 注册到 Nacos 的实例 IP。**跨机器或 Docker 部署建议显式指定为真实 IP** |
| `service_port` | 使用 `mcp` 的 `port` | 注册到 Nacos 的实例端口（比如外层 Nginx 转发，可单独指定对外端口） |
| `service_group` | `"DEFAULT_GROUP"` | 服务实例所在的分组 |
| `service_name` | `"{name}::{version}"` | 实例在 Nacos 服务列表里的名字，默认是 `服务名::版本号` |
| `service_ephemeral` | `True` | 是否临时实例。默认 `True`（进程下线自动摘除，推荐保持默认） |
| `service_metadata` | `{}` | 附加到实例上的自定义元数据字典，如 `{"zone": "gz1"}` |

> 如果你习惯用 `nacos_mcp_wrapper` 的 `NacosSettings`，`nacos_settings` 参数也直接支持。它还支持以 `NACOS_MCP_SERVER_` 为前缀的环境变量自动注入（例如 `NACOS_MCP_SERVER_SERVER_ADDR`、`NACOS_MCP_SERVER_NAMESPACE`、`NACOS_MCP_SERVER_USERNAME`、`NACOS_MCP_SERVER_PASSWORD`）。

#### 2.4.2 启动时 Nacos 里发生了什么

- **第一次用这个 `name + version` 启动**：SDK 会在 Nacos 里新建 MCP 定义并写入全部工具，然后注册一个实例并订阅变更。
- **Nacos 已经有这个 `name + version`**：SDK 不会覆盖创建，而是先核对「协议类型、工具名称列表、`inputSchema`、分组和服务引用」是否一致：
  - **一致**：直接用你本地的服务挂上这个版本，并应用 Nacos 上的描述配置。
  - **不一致**：启动直接报错退出并提示 `MCP server is not compatible`（防止把线上正在用的工具协议改坏）。这时**把 `version` 改大一号**（例如 `1.0.0` → `1.0.1`）重新启动即可。

#### 2.4.3 控制台去哪里看服务

很多“注册了但控制台找不到”的情况，都是看错了命名空间或分组。对照下表检查：

| 想确认的内容 | 在 Nacos 哪里看 | 要注意的选择项 |
|---|---|---|
| MCP 元数据、工具列表、入参出参 | MCP 管理（或 AI 服务管理） | 左上角命名空间必须切到 `namespace` 对应的那个（比如代码写了 `dev`，就别停在默认的 `public`） |
| 后端实例 IP、端口、健康状态 | 服务管理 → 服务列表 | ① 命名空间同上；② 分组选 `service_group`（例如 `mcp-endpoints`，默认 `DEFAULT_GROUP`）；③ 搜服务名 `compute-mcp::1.0.0`（默认带 `::版本号` 后缀） |

> 网络小提醒：Nacos 3.x SDK 通信除了 `8848`（HTTP）还会用 **`9848`**（gRPC，即主端口 + 1000）。如果是远程服务器或 Docker 部署，记得确认 9848 端口能连通。

### 2.5 选择传输协议

通过 `mcp.run(transport=...)` 指定，支持三种：

| 传输方式 | 参数值 | 适用场景 | 客户端连接地址 | Nacos 表现 |
|---|---|---|---|---|
| Streamable HTTP（推荐） | `"streamable-http"` | 远程部署、给 Web/Agent 平台调用、需要 OAuth 登录 | `http://<host>:<port>/mcp`（默认路径） | 发布 MCP 元数据 + 注册实例 |
| SSE | `"sse"` | 需要兼容老版只支持 SSE 的客户端 | `http://<host>:<port>/sse`（默认路径） | 发布 MCP 元数据 + 注册实例 |
| Stdio | `"stdio"` | 本地子进程方式运行（由客户端拉起的本地工具） | 无 URL，客户端通过命令行拉起 | 只发布 MCP 元数据，不注册实例 |

- 想改默认路径：在 `PhnixNacosMCP(..., streamable_http_path="/mcp", sse_path="/sse")` 里改，改了路径后客户端 URL 和 `resource_server_url` 要一起跟着改。
- **不用 `mcp.run()` 的同步方式**：如果你外层已经有 `asyncio` 事件循环，可以直接 `await mcp.run_streamable_http_async()`（或 `run_sse_async()` / `run_stdio_async()`）。这些 `run_*_async` 方法在退出时会自动帮你执行注销清理。
- **关闭服务清理**：一般正常按 `Ctrl+C` 就会自动注销。如果你是自己托管生命周期，关闭前调用 `await mcp.shutdown()` 即可。
- `stdio` 小提醒：`stdio` 发布到 Nacos 的记录不带实例引用，**不要用同一个 `name + version` 反复以 `stdio` 启动**，每次本地改代码调 `stdio` 时顺手把 `version` 改一下（如 `0.0.1`、`0.0.2`）就不会冲突。

### 2.6 开启登录与接口鉴权

想让客户端连你的服务前先登录或验证 Token，给 `PhnixNacosMCP` 传一个 `auth_config` 参数就行。

下面 4 种方式按需任选一种（`auth_config` 不能和 FastMCP 原生的 `auth`、`auth_server_provider`、`token_verifier` 同时传，会报参数冲突）。

> 鉴权只对 HTTP 方式（`streamable-http`、`sse`）生效；`stdio` 不经过网络 HTTP，不启用 HTTP 鉴权。

#### 方式一：钉钉扫码 / 授权登录（`OAuthAuthConfig` + `DingTalkAuth`）

**第 1 步：准备钉钉应用**

在[钉钉开发者后台](https://open.dingtalk.com/)用企业内部应用（没有就新建一个）：

1. 拿到 **Client ID（AppKey）** 和 **Client Secret（AppSecret）**。
2. 在「权限管理」开通 **`Contact.User.Read`**（获取用户个人信息）权限。
3. 在「应用开发 → 登录与分享 → 回调域名/回调地址」（部分版本叫「开发配置 → 安全设置 → 重定向 URL」）添加回调地址：
   - 默认格式：`{issuer_url}/oauth/callback/dingtalk`。
   - 例如下面代码 `issuer_url="http://localhost:18001"`，白名单就填 `http://localhost:18001/oauth/callback/dingtalk`。
   - 如果这个输入框提示**只能填域名不能带路径**，就填 `http://localhost:18001`。
   - 已经有线上地址的话，用英文逗号 `,` 分隔追加，别覆盖原来的。

**第 2 步：把密钥写进环境变量（推荐建 `.env` 文件）**

在启动脚本同目录建一个 `.env` 文件（不要提交到 Git）：

```dotenv
DINGTALK_CLIENT_ID=ding你的ClientID
DINGTALK_CLIENT_SECRET=你的ClientSecret
# 如果回调地址不是默认的，可以手动指定（可选）：
# DINGTALK_CALLBACK_URL=http://localhost:18001/oauth/callback/dingtalk
```

**第 3 步：代码里挂上 `auth_config`**

```python
from dotenv import load_dotenv
from phnix_nacos_mcp import NacosConfig, PhnixNacosMCP
from phnix_nacos_mcp.auth import DingTalkAuth, OAuthAuthConfig

load_dotenv()  # 自动把 .env 里的 DINGTALK_* 读进环境变量

mcp = PhnixNacosMCP(
    name="compute-mcp",
    version="1.0.0",
    nacos_settings=NacosConfig(server_addr="127.0.0.1:8848", namespace="dev"),
    host="0.0.0.0",
    port=18001,
    auth_config=OAuthAuthConfig(
        providers=[DingTalkAuth()],                    # 不配参数就自动读上面的环境变量
        issuer_url="http://localhost:18001",           # 用户浏览器能访问到的你这个服务的根地址
        resource_server_url="http://localhost:18001/mcp",  # 客户端最终要连的 MCP 完整地址
    ),
)


@mcp.tool(description="加法")
def add(a: int, b: int) -> int:
    return a + b


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
```

**效果**：客户端（如 Qoder、MCP Inspector）连接 `http://localhost:18001/mcp` 时，会自动打开浏览器跳到钉钉授权页 → 用户授权后进入内置的「**Phnix MCP 授权成功**」页面（显示用户昵称，约 1.5 秒自动跳回客户端完成连接，也可点按钮立即跳转）。Token 的签发、刷新、过期校验全部由 SDK 自动处理。

**常用自定义项**：

- **想换回调路径**：`DingTalkAuth(callback_url="https://你的域名/custom/cb")`。传了之后本地监听路由会自动跟着变成 `/custom/cb`（钉钉后台白名单也要同步改成这个新地址，且不能带 `?` 后面的参数）。
- **密钥不想放环境变量**：也可以直接写 `DingTalkAuth(client_id="dingxxx", client_secret="xxx")`（同样支持环境变量 `DINGTALK_APP_KEY` / `DINGTALK_APP_SECRET`）。
- **不想自动注册客户端（关掉 DCR）**：设置 `OAuthAuthConfig(..., dcr_enabled=False)`。默认 `dcr_enabled=True` 客户端可以自动注册，接入最省事。

#### 方式二：自定义账号密码登录（`CustomPasswordAuth`）

如果你的用户体系在业务后台（比如内部管理系统账号），只需要写一个异步函数：账号密码对就返回 `AuthUser`，不对就返回 `None`。

```python
import httpx
from phnix_nacos_mcp.auth import AuthUser, CustomPasswordAuth, OAuthAuthConfig


async def check_password(username: str, password: str) -> AuthUser | None:
    # 换成你自己的用户校验逻辑：查数据库、调业务后台登录接口都可以
    async with httpx.AsyncClient(timeout=5) as client:
        resp = await client.post(
            "https://your-admin.example.com/api/login",
            json={"username": username, "password": password},
        )
    if resp.status_code != 200:
        return None
    info = resp.json()
    return AuthUser(
        user_id=str(info["id"]),
        username=username,
        display_name=info.get("nickname"),
        extra={"role": info.get("role")},  # 想带什么业务字段都可以放 extra
    )


auth_config = OAuthAuthConfig(
    providers=[CustomPasswordAuth(check_password, title="内部账号登录")],
    issuer_url="http://localhost:18001",
    resource_server_url="http://localhost:18001/mcp",
)
```

`CustomPasswordAuth` 参数：

- 第一个位置参数 `authenticate`：上面的异步校验函数。
- `title="账号密码登录"`（可选）：登录网页上显示的标题。
- `name="custom"`（可选）：身份源标识；同时开多个密码登录时才需要改不同的 `name`。

登录时用户看到的是内置的账号密码表单；密码错误会提示重试，不会把内部报错堆栈暴露给页面。

#### 方式三：同时开启多种登录方式

把多个 Provider 放进 `providers` 列表即可（每个 Provider 的 `name` 不能重复）：

```python
auth_config = OAuthAuthConfig(
    providers=[
        DingTalkAuth(),  # name 默认是 "dingtalk"
        CustomPasswordAuth(check_password, name="local", title="账号密码登录"),
    ],
    issuer_url="http://localhost:18001",
    resource_server_url="http://localhost:18001/mcp",
)
```

效果：只有一个 Provider 时直接进它的登录页；配置了多个 Provider 时，浏览器会先弹出一个「选择登录方式」的页面让用户自己点选。

#### 方式四：客户端已经有 Token，只校验 Token（`TokenAuthConfig`）

不需要登录页面，客户端直接带请求头调用时使用：

```python
from mcp.server.auth.provider import AccessToken, TokenVerifier
from phnix_nacos_mcp import NacosConfig, PhnixNacosMCP
from phnix_nacos_mcp.auth import TokenAuthConfig


class MyTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        # 在这里校验 token（查 Redis / 验签 JWT / 调认证中心），通过就返回 AccessToken，不通过返回 None
        if token != "my-test-token":
            return None
        return AccessToken(
            token=token,
            client_id="caller-app",
            scopes=["mcp:tools"],
        )


mcp = PhnixNacosMCP(
    name="compute-mcp",
    version="1.0.0",
    nacos_settings=NacosConfig(),
    port=18001,
    auth_config=TokenAuthConfig(
        token_verifier=MyTokenVerifier(),
        resource_server_url="http://localhost:18001/mcp",
        required_scopes=["mcp:tools"],  # 可选：要求 token 必须包含的权限范围
    ),
)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")
```

> 注意：这种方式没有用户登录过程，所以在工具里**不要调 `get_current_user()`**（会报 `RuntimeError`）；如果需要用户信息，可以在你的 `verify_token` 里解析后自己通过其他方式获取。

#### 扩展：接入公司自有的 OAuth 2.0 / SSO（`BaseAuthProvider`）

如果后续公司有自己的 OAuth 2.0 授权平台，或者别的第三方平台，只要继承 `BaseAuthProvider` 写两个小方法：

1. `start_login(self, ctx)`：跳转到对方授权页（带上 `ctx.callback_url` 和 `ctx.txn_id`）。
2. `register_routes(self, mcp, broker)`：注册回调路由，拿到用户身份后调 `await broker.complete_login(...)` 收尾，后面的发授权码、跳回客户端页面都由框架接手。

模板如下（替换 URL 和解析用户信息的逻辑即可直接用）：

```python
from urllib.parse import urlencode, urlparse

import httpx
from starlette.requests import Request
from starlette.responses import RedirectResponse

from phnix_nacos_mcp.auth import AuthUser, BaseAuthProvider


class CompanyOAuth(BaseAuthProvider):
    name = "company"                  # 唯一英文名（字母、数字、_、-）
    display_name = "公司统一登录"       # 选择页面上显示的名字

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret

    async def start_login(self, ctx):
        # ctx.txn_id 当 state 传给上游，回调会原样带回来
        params = urlencode({
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": ctx.callback_url,
            "state": ctx.txn_id,
        })
        return RedirectResponse(f"https://sso.example.com/oauth/authorize?{params}")

    def register_routes(self, mcp, broker):
        async def callback(request: Request):
            code = request.query_params.get("code", "")
            state = request.query_params.get("state", "")
            if not code or not await broker.has_login_txn(state):
                return broker.login_error_response("登录已过期，请重新发起")

            # 1. code 换上游 token；2. 查用户信息
            async with httpx.AsyncClient(timeout=10) as client:
                token_res = await client.post("https://sso.example.com/oauth/token", data={
                    "grant_type": "authorization_code",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "code": code,
                    "redirect_uri": broker.callback_url(self.name),
                })
            if token_res.status_code != 200:
                return broker.login_error_response("上游 Token 兑换失败")

            upstream_token = token_res.json()["access_token"]
            # 假设从上游拿到了用户 id 和昵称，组装成 AuthUser：
            user = AuthUser(user_id="123", username="zhangsan", display_name="张三")

            # 收尾：框架自动生成授权码并展示「Phnix MCP 授权成功」页跳回客户端
            return await broker.complete_login(state, user, upstream_token=upstream_token)

        path = urlparse(broker.callback_url(self.name)).path
        mcp.custom_route(path, methods=["GET"])(callback)
```

默认回调地址是 `{issuer_url}/oauth/callback/company`。如果第三方要求特殊回调路径，在类里加 `callback_url = "https://你的域名/my/cb"` 或实例化后赋值 `self.callback_url` 即可，上面的路由挂载代码会自动用同一个地址。

### 2.7 在工具里获取当前登录用户

开启了 `OAuthAuthConfig`（方式一、二、三或自定义身份源）后，可以在任意工具函数里直接调用以下函数（从 `phnix_nacos_mcp.auth` 导入）：

| 函数 | 返回内容 | 说明 |
|---|---|---|
| `get_current_user()` | `AuthUser` | 当前登录的人。字段有：`user_id`（钉钉下是 unionId）、`username`、`display_name`（昵称）、`provider`（哪个身份源登录的，如 `"dingtalk"`）、`extra`（自定义扩展字段） |
| `get_upstream_token()` | `str \| None` | 上游身份源给的 Token（钉钉模式下是钉钉的 `userAccessToken`），可以用它在服务端调钉钉接口；账号密码模式下为 `None` |
| `get_current_access_token()` | `AccessToken` | 本次请求携带的、由本服务签发的 Token 对象（含 `client_id`、`scopes`） |

示例——区分当前是谁在用，并调用钉钉接口：

```python
from phnix_nacos_mcp.auth import get_current_user, get_upstream_token


@mcp.tool(description="获取当前登录人的信息")
def whoami() -> dict:
    user = get_current_user()
    return {
        "name": user.display_name,
        "provider": user.provider,
        "is_dingtalk": user.provider == "dingtalk",
    }
```

未登录或 Token 失效时客户端根本进不来工具函数；如果是 `TokenAuthConfig` 模式下调用 `get_current_user()`，会因为 Token 里没有用户对象而抛出 `RuntimeError`。

### 2.8 客户端怎么连接你的服务

服务端启动后，把下面的地址发给调用方即可（默认端口和路径以你的 `port`、`streamable_http_path` 为准）。

**1）没开鉴权（或 stdio）**

客户端 MCP 配置直接填 URL：

```json
{
  "mcpServers": {
    "compute-mcp": {
      "type": "streamable-http",
      "url": "http://localhost:18001/mcp"
    }
  }
}
```

**2）开了 `TokenAuthConfig`（Bearer Token）**

```json
{
  "mcpServers": {
    "compute-mcp": {
      "type": "streamable-http",
      "url": "http://localhost:18001/mcp",
      "headers": {
        "Authorization": "Bearer my-test-token"
      }
    }
  }
}
```

**3）开了 `OAuthAuthConfig`（钉钉 / 账号密码 / SSO）**

在支持 MCP OAuth 的客户端（如 Qoder、新版 MCP Inspector）里**只填 URL 即可**（不要手动填 Token）：

```json
{
  "mcpServers": {
    "compute-mcp": {
      "type": "streamable-http",
      "url": "http://localhost:18001/mcp"
    }
  }
}
```

首次连接时客户端会弹出授权提示，确认后打开浏览器完成钉钉/账号登录，看到「Phnix MCP 授权成功」页面后自动跳回客户端，之后就能正常看到并调用工具了。

### 2.9 生产部署注意事项

本地调通后，放到测试/正式环境前建议检查以下几点：

1. **对外地址必须用 HTTPS（非本机 IP/域名）**：
   - `issuer_url` 和 `resource_server_url` 必须是**外部用户/客户端真正能访问到的地址**，前面挂了 Nginx / 网关的话就填 Nginx 对外的 `https://mcp.example.com` 和 `https://mcp.example.com/mcp`，不要填容器内部的 `http://0.0.0.0:18001`。
   - 安全限制：只要不是 `localhost` / `127.0.0.1` / `::1`，SDK 强制要求 `issuer_url` 和钉钉 `callback_url` 使用 `https://`，否则启动直接报错。
2. **实例 IP 别注册成虚拟网卡地址**：
   - 不填 `service_ip` 时，SDK 会自动取机器上第一个非回环网卡 IP。如果服务器/电脑装了 Docker、VMware、WSL，很可能取到 `172.x` 或 `192.168.x` 的内部虚拟网卡 IP，别的机器根本连不上。
   - 建议生产环境显式写上 `NacosConfig(service_ip="服务器真实内网IP", service_port=对外端口)`。
3. **限制动态注册的回调域名（推荐）**：
   - 默认 `dcr_enabled=True` 允许客户端自动注册。生产环境建议限制客户端回调地址前缀，避免被伪造客户端劫持授权码：

     ```python
     OAuthAuthConfig(
         providers=[DingTalkAuth()],
         issuer_url="https://mcp.example.com",
         resource_server_url="https://mcp.example.com/mcp",
         allowed_redirect_uri_prefixes=["http://localhost", "http://127.0.0.1"],  # 按你客户端实际的回调地址前缀改
     )
     ```

4. **多副本部署注意 Token 存储**：
   - 默认情况下，签发的 Token 存在**单个进程内存**里：服务重启后所有人要重新登录；如果部署了多个实例（负载均衡），请求打到不同实例会互相不认 Token。
   - 多副本方案：要么在负载均衡/Nginx 上开启「会话保持（ sticky session ）」，要么在 `OAuthAuthConfig(store=你的存储对象)` 中传入共享存储（如 Redis）实现。自定义存储需实现 `phnix_nacos_mcp.auth.TokenStore` 中定义的异步方法（客户端、登录事务、授权码、会话的增删查），可参考包内默认实现 `InMemoryTokenStore`。
5. **常用 Token 有效期与权限参数**（都在 `OAuthAuthConfig` 上配置）：

   | 参数 | 默认值 | 说明 |
   |---|---|---|
   | `access_token_ttl` | `3600`（1 小时） | 签发给客户端的 Access Token 有效期（秒） |
   | `refresh_token_ttl` | `2592000`（30 天） | Refresh Token 有效期（秒），过期后客户端需重新登录 |
   | `scopes` | `["mcp:tools"]` | 服务支持的权限范围 |
   | `required_scopes` | `None` | 强制要求 Token 必须包含的权限范围，比如设成 `["mcp:tools"]` |

6. **密钥不要写死在代码里**：钉钉 Secret、Nacos 密码统一走环境变量或 `.env`（`.env` 已在 `.gitignore` 中忽略）。

---

## 3. 常见问题排查

下面按你实际看到的报错现象查找：

**1. 启动日志显示注册成功，但 Nacos 里找不到服务**
- 看左上角**命名空间**：代码写的 `namespace="dev"`，控制台默认在 `public`，切到 `dev` 再看。注意 `namespace` 填的是命名空间 **ID**（自定义命名空间默认是一串 UUID，除非你自己改成了 `dev` 这样的 ID）。
- 看**分组**：代码默认分组是 `DEFAULT_GROUP`，如果你在 `NacosConfig` 里写了 `service_group="mcp-endpoints"`，就要在「服务列表」的分组筛选里选 `mcp-endpoints`。
- 看**服务名**：默认实例名带版本号后缀（如 `compute-mcp::1.0.0`），不要只搜 `compute-mcp`。
- 如果你运行的是 `stdio` 模式，本来就不会注册实例，只在「MCP 管理」里有元数据。

**2. 报错 `MCP server is not compatible`**
Nacos 上已经存在同 `name + version` 的服务，但这次启动的协议、工具列表、`inputSchema` 或分组跟之前发布的不一致。
- 解决：改 `PhnixNacosMCP(version="新版本号")`，例如 `1.0.0` 改成 `1.0.1`。不要覆盖线上正在用的旧版本定义。

**3. 报错 `MCP server serviceRef is incomplete`**
远端已经有这个名字和版本的记录，但记录里缺少实例引用（比如之前用 `stdio` 发布过同一个 `name + version`）。
- 解决：换一个 `version` 启动。

**4. 报错 `Request Nacos server version is too low, not support mcp registry feature.`**
你连接的 Nacos 服务端版本太老，不支持 MCP 注册功能。请升级到支持 MCP / AI 管理的 Nacos 3.x。

**5. 注册上去了，但别人通过 Nacos 发现实例后连不上（IP 不通或超时）**
- 在 Nacos「服务列表」点进实例详情看 IP：是不是 `192.168.x.x` / `172.x.x.x` 这类虚拟网卡 IP？用 `NacosConfig(service_ip="真实IP")` 指定。
- 端口 `service_port` 对不对？对方机器到该 IP:Port 的防火墙是否放行？
- 客户端自己也连不上 Nacos、报 gRPC 错误：检查 **9848** 端口是否通（不只是 8848）。

**6. 钉钉登录报错「回调地址不合法」/「redirect_uri 错误」**
- 钉钉后台填的白名单，和代码实际用的回调地址必须**一模一样**（协议 `http`/`https`、端口、域名、`/oauth/callback/dingtalk` 路径都不能差）。
- 如果你代码里 `issuer_url` 写的是 `http://localhost:18001`，白名单里填 `127.0.0.1` 或没带端口都不行。
- 改过自定义 `callback_url` 或 `DINGTALK_CALLBACK_URL` 后，记得钉钉后台白名单也要一起改。
- 改完钉钉后台后，回到客户端重新点一次连接（不要刷新之前报错的浏览器页面）。

**7. 钉钉提示「兑换 Token 失败」或「获取用户信息失败」**
- `.env` 里的 `DINGTALK_CLIENT_ID` 和 `DINGTALK_CLIENT_SECRET` 是不是配成了同一个应用？有没有多空格？
- 应用有没有开通 `Contact.User.Read` 权限？
- 服务器能不能访问外网 `api.dingtalk.com`（有没有配了代理导致连不上）？

**8. 启动报 `Issuer URL must be HTTPS` 或 `callback_url 非 localhost 地址必须使用 HTTPS`**
非 `localhost` 地址不允许用 HTTP。本机测试请统一用 `localhost` 而不是局域网 IP；线上测试/生产请配 HTTPS 证书和域名。

**9. 浏览器直接访问 `http://localhost:18001/mcp` 返回 `401 Unauthorized`**
这是正常的！说明鉴权已生效。浏览器直接打开 URL 不会带 Token，请用支持 OAuth 的 MCP 客户端（如 Qoder、MCP Inspector）连接。想确认鉴权服务本身活着，可以用浏览器打开 `http://localhost:18001/.well-known/oauth-authorization-server`，能看到一段 JSON 配置就是正常的。

**10. 改了 `auth_config` 参数后启动报 `ValueError: auth_config 不能与 auth...`**
`PhnixNacosMCP` 里传了 `auth_config` 就不要再传 `auth`、`auth_server_provider`、`token_verifier` 这三个参数，保留一种即可。

---

## 4. 许可证与反馈

- 许可证：MIT License
- 各版本迭代内容：[CHANGELOG.md](https://github.com/xiebin1998/python-nacos-mcp/blob/master/CHANGELOG.md)
- 代码仓库与问题反馈：<https://github.com/xiebin1998/python-nacos-mcp>
