# Phnix Nacos MCP

一个用于 Nacos MCP 服务器注册和管理的 Python 包装器库。

## 功能特性

- 支持将 MCP 服务器注册到 Nacos 服务发现平台
- 支持多种传输协议：stdio、SSE、StreamableHTTP
- 自动服务发现和注册
- 兼容 Nacos MCP 生态系统
- 可装配认证授权：内置钉钉 OAuth 登录、账号密码登录与自定义身份源扩展，对 MCP 客户端统一暴露标准 OAuth 2.1

## 安装

```bash
pip install phnix-nacos-mcp
```

## 快速开始

### 基本使用

```python
import os
from phnix_nacos_mcp import NacosConfig, PhnixNacosMCP
from typing import Annotated
from pydantic import Field
from mcp.server.fastmcp.utilities.func_metadata import ArgModelBase

# 只配置 Nacos 连接信息；注册、订阅、注销和客户端关闭由 SDK 自动处理
nacos_config = NacosConfig(
    server_addr="localhost:8848",
    namespace="public",
    username=os.environ["NACOS_USERNAME"],
    password=os.environ["NACOS_PASSWORD"],
)

# 创建 MCP 服务器实例
mcp = PhnixNacosMCP(
    name="my-mcp-server",
    version="1.0.0",
    nacos_settings=nacos_config,
    instructions="这是一个示例 MCP 服务器"
)


# 添加工具
@mcp.tool(description="计算两个整数相加的结果")
def add(
        a: Annotated[int, Field(description="被加数")],
        b: Annotated[int, Field(description="加数")]
) -> int:
    return a + b


# ====================== 工具入参出参（必须继承 ArgModelBase）======================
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
        product=input.a * input.b
    )


# 运行服务器
if __name__ == "__main__":
    mcp.run()
```

### 使用 stdio 传输

```python
import asyncio
from phnix_nacos_mcp import PhnixNacosMCP

mcp = PhnixNacosMCP(name="my-server", version="1.0.0")

asyncio.run(mcp.run_stdio_async())
```

### 使用 SSE 传输

```python
import asyncio
from phnix_nacos_mcp import PhnixNacosMCP

mcp = PhnixNacosMCP(
    name="my-server",
    version="1.0.0",
    host="0.0.0.0",
    port=8000
)

asyncio.run(mcp.run_sse_async())
```

### 使用 StreamableHTTP 传输

```python
import asyncio
from phnix_nacos_mcp import PhnixNacosMCP

mcp = PhnixNacosMCP(
    name="my-server",
    version="1.0.0",
    host="0.0.0.0",
    port=8000
)

asyncio.run(mcp.run_streamable_http_async())
```

## MCP 工具开发规范

MCP 客户端和大模型看到的不是 Python 函数实现，而是工具的名称、描述、输入 JSON Schema 和输出 JSON Schema。截图中的“工具列表”“输入配置”“出参配置”就是由下面几部分生成的：

| MCP 页面内容 | Python 写法 | 建议 |
|---|---|---|
| 工具名称 | `@mcp.tool(name="...")` 或函数名 | 显式指定短名称，使用动词开头 |
| 工具描述 | `@mcp.tool(description="...")` 或函数 docstring | 优先写装饰器描述，说明用途、适用范围和关键限制 |
| 参数名称 | 函数参数名或 Pydantic 字段名 | 使用业务人员能理解的英文名，不要使用 `arg1`、`data`、`obj` |
| 参数类型 | Python 类型注解 | 必须写类型；枚举值使用 `Literal` 或 `Enum` |
| 参数描述 | `Annotated[T, Field(description="...")]` 或 `Field(description="...")` | 说明含义、单位、格式、边界和填写示例 |
| 必填/可选 | 是否有默认值、是否为 `T \| None` | 必填参数不要给默认值；可选参数给合理默认值 |
| 出参结构 | 返回值类型注解或 `ArgModelBase` 模型 | 业务结果建议使用结构化模型，不要返回无结构的大段字符串 |

### 1. 推荐的简单工具写法

适合参数少、返回值是单个基础类型的工具：

```python
from typing import Annotated
from pydantic import Field

@mcp.tool(
    name="add_numbers",
    description="计算两个整数的和。仅用于加法，不处理小数或字符串。",
)
def add_numbers(
    a: Annotated[int, Field(description="第一个整数，例如 2")],
    b: Annotated[int, Field(description="第二个整数，例如 3")],
) -> int:
    """返回 a 与 b 的和。"""
    return a + b
```

这里的关键点是：

- `name` 是模型调用时使用的工具名，建议稳定、简短、唯一，例如 `add_numbers`。
- `description` 解释“什么时候调用”和“不能做什么”，不要只写“计算工具”。如果不传 `description`，SDK 会回退到函数 docstring；为了让协议描述稳定，建议显式传入 `description`。
- `Annotated + Field(description=...)` 会生成参数描述，截图中的“第一个数字”和“第二个数字”就来自这里。
- `int` 会生成 `integer` 类型；如果漏写类型，SDK 会按不明确的类型处理，模型更容易传错参数。

### 2. 复杂入参和结构化出参

当工具有多个相关字段，或者返回值包含多个业务字段时，使用 `ArgModelBase`：

```python
from mcp.server.fastmcp.utilities.func_metadata import ArgModelBase
from pydantic import Field


class CalculateInput(ArgModelBase):
    a: int = Field(description="第一个整数，例如 2")
    b: int = Field(description="第二个整数，例如 3")


class CalculateOutput(ArgModelBase):
    sum: int = Field(description="两个整数的和")
    product: int = Field(description="两个整数的积")


@mcp.tool(
    name="calculate_numbers",
    description="计算两个整数的和与积，并返回两个结果。",
)
def calculate_numbers(input: CalculateInput) -> CalculateOutput:
    return CalculateOutput(
        sum=input.a + input.b,
        product=input.a * input.b,
    )
```

这种写法会生成清晰的嵌套 Schema。截图中 `calculate` 的 `input` 对象以及下面的 `a`、`b` 字段，就是这种结构化入参的展示效果；`sum` 和 `product` 则来自结构化返回模型。

### 3. 让模型只能选择合法值

不要只在描述中写“只能填 A、B、C”，应同时用类型约束表达：

```python
from typing import Annotated, Literal
from pydantic import Field


@mcp.tool(description="查询指定环境中的服务状态。")
def query_service_status(
    environment: Annotated[
        Literal["dev", "test", "prod"],
        Field(description="运行环境，只能是 dev、test 或 prod"),
    ],
    service_name: Annotated[str, Field(description="服务名称，例如 order-service")],
) -> str:
    return f"{environment}/{service_name}: healthy"
```

`Literal` 会生成枚举约束，既帮助模型选择参数，也让服务端校验非法值。

### 4. 读操作、写操作和危险操作要标注

MCP 工具注解是给客户端的行为提示，不是权限控制。涉及真实写入、删除或外部副作用时，仍必须在业务代码中做鉴权和校验。

```python
from typing import Annotated
from mcp.types import ToolAnnotations
from pydantic import Field


@mcp.tool(
    name="get_order",
    description="读取订单详情，不修改订单数据。",
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
def get_order(
    order_id: Annotated[str, Field(description="订单编号，例如 ORD-20260401-001")],
) -> dict[str, str]:
    return {"order_id": order_id, "status": "ready"}
```

标注建议：

- 查询、读取、计算：`readOnlyHint=True`。
- 创建、更新、发送：`readOnlyHint=False`；如果重复调用不会产生额外影响，再设置 `idempotentHint=True`。
- 删除、取消、覆盖：`destructiveHint=True`。
- 会访问不受服务控制的外部系统或开放数据：`openWorldHint=True`。

### 5. 工具描述怎么写最好

推荐使用“动作 + 对象 + 范围/限制 + 结果”的句式：

```text
查询指定设备在时间范围内的运行状态，最多返回 100 条记录；时间使用 ISO 8601 格式。
```

避免以下写法：

```text
查询工具
处理数据
获取信息
```

每个工具至少要说清楚：

1. 它解决什么问题；
2. 什么情况下应该调用；
3. 参数有什么格式或边界；
4. 会不会修改数据、发送消息或产生费用；
5. 返回结果包含什么。

### 6. 同步和异步工具

工具内部有网络、数据库、文件或其他 I/O 操作时使用 `async def`，不要在异步工具中阻塞事件循环：

```python
@mcp.tool(description="根据关键词查询商品列表。")
async def search_products(
    keyword: Annotated[str, Field(description="商品关键词，不能为空")],
) -> list[dict[str, str]]:
    return await product_service.search(keyword)
```

### 7. 开发检查清单

新增工具后逐项检查：

- 工具名是否短、稳定、唯一，并且能表达动作；
- 工具描述是否说明适用场景和限制；
- 所有参数是否都有准确类型；
- 所有参数是否都有业务含义描述；
- 金额、温度、时间、数量等单位是否写清楚；
- 枚举值是否用 `Literal` 或 `Enum` 约束；
- 可选参数是否有合理默认值；
- 返回值是否有明确的结构和字段描述；
- 写入、删除和外部调用是否标注了工具提示，并在代码中做真实鉴权；
- 是否在 MCP Inspector 或实际客户端中检查了 `tools/list` 展示结果。

## 认证授权（可装配）

通过 `PhnixNacosMCP(..., auth_config=...)` 传入认证配置即可开启鉴权。支持两种模式：

| 配置类 | 适用场景 | 对客户端的认证方式 |
|---|---|---|
| `OAuthAuthConfig` | 需要用户登录授权（钉钉、账号密码、自定义身份源） | 标准 OAuth 2.1 授权码 + PKCE（S256） |
| `TokenAuthConfig` | 已有 Token 体系，只想做接口级校验 | 纯 Bearer Token 校验（无登录跳转） |

### 工作原理

外层和内层分开，因此 OAuth 2.1 客户端与 OAuth 2.0 身份源可以同时兼容：

- **外层（MCP 客户端 ↔ 本 MCP 服务）**：统一走 OAuth 2.1 授权码 + PKCE（S256），自动提供 `/.well-known/oauth-authorization-server`、`/.well-known/oauth-protected-resource`、`/authorize`、`/token`、`/register`（动态客户端注册 DCR）、`/revoke` 端点，支持刷新 Token 轮换和撤销。
- **内层（本服务 ↔ 身份源）**：由多态接口 `BaseAuthProvider` 适配。钉钉走它自己的 OAuth 2.0 授权码流程，账号密码走登录表单，各走各的协议，由内置的 `McpOAuthBroker` 翻译成外层的 OAuth 2.1 授权码。

```
MCP Client (Claude / Inspector / 自研 Agent)
    │  OAuth 2.1 + PKCE（Bearer Token）
    ▼
PhnixNacosMCP（McpOAuthBroker 统一签发/校验 Token）
    │
    ├─ DingTalkAuth       → 钉钉 OAuth 2.0（扫码/免登授权）
    ├─ CustomPasswordAuth → 业务账号密码登录表单
    └─ 自定义 Provider    → 继承 BaseAuthProvider 自行接入任意身份源
```

> 认证只在 HTTP 传输（`streamable-http` / `sse`）下生效，`stdio` 传输不经过 HTTP 鉴权。

### 钉钉登录（内置）

1. 在[钉钉开发者后台](https://open.dingtalk.com/)创建**企业内部应用**，开通 `Contact.User.Read`（获取用户个人信息）权限，拿到 **AppKey** 和 **AppSecret**。
2. 在钉钉开放平台的应用详情页「**应用开发 → 登录与分享（或「钉钉登录与分享」）→ 回调域名/回调地址**」中添加回调地址（部分版本控制台入口在「开发配置 → 安全设置 → 重定向URL」，以报错提示或页面实际字段为准）。默认地址为：

   ```text
   {issuer_url}/oauth/callback/dingtalk
   ```

   例如本地调试填 `http://localhost:8000/oauth/callback/dingtalk`（`localhost` 可用 HTTP，正式环境非 localhost 地址强制要求 HTTPS）。若该输入框提示只能填域名，则填 `http://localhost:8000`；支持多个值时保留原有线上地址，用英文逗号 `,` 分隔追加。必须与代码实际使用的回调地址一致。

   **默认内置「Phnix MCP 授权成功」网页**：登录成功后会先展示内置的 Phnix MCP 授权成功页（显示登录人昵称），并在约 1.5 秒后自动跳回 MCP 客户端（如 Qoder）自己的回调地址完成连接（也可点击页面按钮立即跳转），失败则显示内置错误页。如需自定义回调 URL，有两种配置方式，优先级为 **构造参数 `callback_url` > 环境变量 `DINGTALK_CALLBACK_URL` > 默认地址**：

   - 构造参数：`DingTalkAuth(callback_url="https://mcp.example.com/auth/dingtalk/cb")`
   - 环境变量（`.env` 文件中加一行即可）：
     ```bash
     DINGTALK_CALLBACK_URL=http://localhost:8000/oauth/callback/dingtalk
     ```

   自定义回调地址会原样传给钉钉，同时本地也会自动在 URL 的路径部分（如 `/auth/dingtalk/cb`）挂载回调路由，保持监听路由与对外回调地址一致。注意自定义回调地址不能包含 query 或 fragment 参数，且改了地址后要同步修改钉钉后台白名单。

3. 设置环境变量并启动服务（`mcp.run()` 默认传输方式按你的部署选择，HTTP 鉴权需使用 `streamable-http` 或 `sse`）：

   ```bash
   export DINGTALK_CLIENT_ID=dingxxxxxxxx
   export DINGTALK_CLIENT_SECRET=xxxxxxxxxxxxxxxx
   # 可选：自定义回调地址（不配则用默认 {issuer_url}/oauth/callback/dingtalk）
   # export DINGTALK_CALLBACK_URL=http://localhost:8000/oauth/callback/dingtalk
   ```

   ```python
   import os
   from dotenv import load_dotenv
   from phnix_nacos_mcp import NacosConfig, PhnixNacosMCP
   from phnix_nacos_mcp.auth import OAuthAuthConfig, DingTalkAuth, get_current_user, get_upstream_token

   load_dotenv()  # 读取本地 .env（DINGTALK_CLIENT_ID / DINGTALK_CLIENT_SECRET / DINGTALK_CALLBACK_URL）

   mcp = PhnixNacosMCP(
       name="my-mcp-server",
       version="1.0.0",
       nacos_settings=NacosConfig(
           server_addr="localhost:8848",
           username=os.environ["NACOS_USERNAME"],
           password=os.environ["NACOS_PASSWORD"],
       ),
       host="0.0.0.0",
       port=8000,
       auth_config=OAuthAuthConfig(
           providers=[DingTalkAuth()],  # 也可传 callback_url="http://localhost:8000/custom/cb" 自定义回调
           issuer_url="http://localhost:8000",
           resource_server_url="http://localhost:8000/mcp",
       ),
   )


   @mcp.tool(description="查询当前登录用户的钉钉身份")
   def whoami() -> dict:
       user = get_current_user()
       # user.user_id 为钉钉 unionId；user.display_name 为昵称
       return {
           "user_id": user.user_id,
           "display_name": user.display_name,
           "provider": user.provider,
       }


   @mcp.tool(description="调用钉钉接口示例（读取上游凭证）")
   def call_dingtalk_api() -> dict:
       upstream_token = get_upstream_token()  # 服务端保存的钉钉 userAccessToken，不会返回给 MCP 客户端
       # 用 upstream_token 调钉钉业务接口即可；注意检查 token 是否过期
       return {"has_dingtalk_token": bool(upstream_token)}


   if __name__ == "__main__":
       mcp.run(transport="streamable-http")
   ```

4. 用支持 OAuth 的客户端（如 MCP Inspector 或 `mcp` 官方客户端）连接 `http://localhost:8000/mcp`，客户端会自动完成元数据发现、动态注册、跳转钉钉授权、换取 Token 并携带 Token 调用工具。

### 在工具里获取当前用户

| 函数 | 返回值 | 说明 |
|---|---|---|
| `get_current_user()` | `AuthUser` | 当前登录用户：`user_id`、`username`、`display_name`、`provider`、`extra` |
| `get_upstream_token()` | `str \| None` | 上游身份源签发的 Token（如钉钉 `userAccessToken`），仅保存在服务端 |
| `get_current_access_token()` | `AccessToken` | 本服务签发给客户端的 Token 对象（含 `client_id`、`scopes` 等） |

`TokenAuthConfig` 模式下 Token 对象没有 `AuthUser` 信息，调用 `get_current_user()` 会抛出 `RuntimeError`。

### 自定义授权登录

**方式一：账号密码登录（`CustomPasswordAuth`）**

只需要传一个异步校验函数，返回 `AuthUser` 表示通过、返回 `None` 表示账号或密码错误（页面会提示并允许重试）：

```python
import httpx
from phnix_nacos_mcp.auth import OAuthAuthConfig, CustomPasswordAuth, AuthUser


async def verify_crm_account(username: str, password: str) -> AuthUser | None:
    async with httpx.AsyncClient(timeout=5.0) as client:
        resp = await client.post("https://crm.example.com/api/login", json={"username": username, "password": password})
        if resp.status_code != 200:
            return None
        data = resp.json()
        return AuthUser(
            user_id=str(data["userId"]),
            username=username,
            display_name=data.get("realName"),
            extra={"role": data.get("role", "")},
        )


auth_config = OAuthAuthConfig(
    providers=[CustomPasswordAuth(verify_crm_account, title="CRM 账号登录")],
    issuer_url="https://mcp.example.com",
    resource_server_url="https://mcp.example.com/mcp",
)
```

**方式二：继承 `BaseAuthProvider` 接入任意第三方 OAuth / SSO**

实现两个方法即可被 Broker 装配：`start_login` 返回响应（302 跳转第三方授权页，或返回 HTML 页面），`register_routes` 里注册自己的回调路由并在验证身份后调用 `await broker.complete_login(...)` 收口（自动签发 MCP 授权码并返回内置「Phnix MCP 授权成功」网页，页面自动跳回客户端完成连接）。例如未来芬尼云 OAuth 2.0 上线后，也按这个接口扩展：

```python
from urllib.parse import urlparse

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from phnix_nacos_mcp.auth import BaseAuthProvider, LoginContext, AuthUser
from phnix_nacos_mcp.auth.broker import McpOAuthBroker


class MyCompanySSO(BaseAuthProvider):
    name = "company-sso"          # 字母、数字、下划线、短横线；同一服务内不可重复
    display_name = "公司统一认证"   # 多种登录方式同时启用时展示在选择页

    def __init__(self, client_id: str, client_secret: str):
        self.client_id = client_id
        self.client_secret = client_secret

    async def start_login(self, ctx: LoginContext) -> Response:
        # ctx.txn_id 作为上游 state，回调时原样带回，用于防 CSRF 与一次性消费
        url = f"https://sso.example.com/oauth2/authorize?client_id={self.client_id}&response_type=code&redirect_uri={ctx.callback_url}&state={ctx.txn_id}"
        return RedirectResponse(url, status_code=302)

    def register_routes(self, mcp, broker: McpOAuthBroker) -> None:
        async def callback(request: Request) -> Response:
            code = request.query_params.get("code", "")
            txn_id = request.query_params.get("state", "")
            if not code or not await broker.has_login_txn(txn_id):
                return broker.login_error_response("登录参数无效或会话已过期")
            # 1. 用 code 向上游换 token（POST client_id/client_secret/code）
            # 2. 拉取上游用户信息
            # 3. 成功后交给 broker 完成 MCP 侧授权码签发（txn_id 会被一次性消费）
            return await broker.complete_login(
                txn_id,
                AuthUser(user_id="upstream-user-id", username="zhangsan", display_name="张三"),
                upstream_token="upstream-access-token",
            )

        callback_path = urlparse(broker.callback_url(self.name)).path
        mcp.custom_route(callback_path, methods=["GET"])(callback)
```

`broker.callback_url(provider_name)` 是回调地址的唯一计算入口：若 Provider 设置了 `self.callback_url` 则直接返回它，否则拼出默认地址 `{issuer_url}/oauth/callback/{provider.name}`。把 `start_login` 里的 `ctx.callback_url` 传给第三方授权页、并在 `register_routes` 里按 `urlparse(broker.callback_url(self.name)).path` 挂载路由，自定义回调地址时监听路由与回调 URL 会自动保持一致。

### 同时启用多个登录方式

把多个 Provider 放进 `providers` 列表即可，用户在 `/oauth/login` 页面选择登录方式，也可以用 `?provider=dingtalk` 直达指定身份源：

```python
auth_config = OAuthAuthConfig(
    providers=[
        DingTalkAuth(),                                  # name="dingtalk"
        CustomPasswordAuth(verify_crm_account, name="crm", title="CRM 登录"),
    ],
    issuer_url="https://mcp.example.com",
    resource_server_url="https://mcp.example.com/mcp",
)
```

### 纯 Token 校验模式（兼容已有 Token 体系）

不需要登录跳转、客户端已经持有 Token 时，传入实现了 `TokenVerifier` 的校验器（校验逻辑比如查 Redis、调统一认证接口）：

```python
from mcp.server.auth.provider import AccessToken, TokenVerifier
from phnix_nacos_mcp.auth import TokenAuthConfig


class MyTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        # 校验 token，合法返回 AccessToken（可填 client_id、scopes），非法返回 None
        ...

auth_config = TokenAuthConfig(
    token_verifier=MyTokenVerifier(),
    resource_server_url="https://mcp.example.com/mcp",
    required_scopes=["mcp:tools"],
)
```

`auth_config` 不能与 `PhnixNacosMCP` 原生的 `auth`、`auth_server_provider`、`token_verifier` 参数同时传入，混用会抛出 `ValueError`。

### OAuthAuthConfig 常用参数与生产注意事项

| 参数 | 默认值 | 说明 |
|---|---|---|
| `providers` | 必填 | `BaseAuthProvider` 列表，至少一个，`name` 不可重复 |
| `issuer_url` | 必填 | 本服务的对外访问根地址（如 `https://mcp.example.com`）；非 localhost 必须 HTTPS |
| `resource_server_url` | `issuer_url` | 受保护的 MCP 资源地址，通常是 `{issuer_url}/mcp`，需与客户端实际请求的 URL 匹配 |
| `scopes` | `["mcp:tools"]` | 支持的 scope 列表 |
| `required_scopes` | `None` | 访问 MCP 端点强制要求的 scope |
| `store` | `InMemoryTokenStore()` | 客户端、授权事务、会话与 Token 存储实现 |
| `access_token_ttl` / `refresh_token_ttl` | `3600` / `30 天` | MCP Token 有效期（秒），刷新时旧 Token 立即失效 |
| `dcr_enabled` | `True` | 是否开放 `/register` 动态客户端注册 |
| `allowed_redirect_uri_prefixes` | `None` | 限制客户端注册时的 `redirect_uri` 前缀白名单（建议生产配置） |
| `static_clients` | `None` | 预注册的 `OAuthClientInformationFull` 列表（关闭 DCR 时使用） |

生产环境注意：

1. **HTTPS 与回调一致性**：非 `localhost`/`127.0.0.1` 的 `issuer_url` 与自定义 `callback_url` 必须是 HTTPS（否则启动时报错）；钉钉后台登记的回调地址必须和实际生效的回调地址（默认 `{issuer_url}/oauth/callback/dingtalk`，或自定义的 `callback_url` / `DINGTALK_CALLBACK_URL`）完全一致。
2. **默认内存存储仅限单进程**：默认 `InMemoryTokenStore` 保存在当前进程内存中，服务重启后所有已签发的 Token 失效；多副本部署时请求必须落在同一实例（会话保持），或实现 `TokenStore` 接口（异步方法，见 `phnix_nacos_mcp.auth.store`）用 Redis 等共享存储。
3. **密钥管理**：钉钉 `client_secret`、Nacos 密码等通过环境变量传入，不要硬编码进代码或提交到仓库。
4. **安全边界**：MCP 客户端只拿到本服务签发的不透明 Token；钉钉 `userAccessToken` 和 `client_secret` 只留在服务端内存，不会下发给客户端。授权码一次性使用、强制 PKCE S256、登录事务（`state`）一次性消费防重放。

## 配置说明

### NacosConfig 配置项

| 配置项 | 说明 | 默认值 |
|---|---|---|
| server_addr | Nacos 服务器地址 | `127.0.0.1:8848` |
| namespace | 命名空间 ID | `public` |
| username / password | Nacos 用户名和密码 | 无 |
| access_key / secret_key | RAM 访问密钥 | 无 |
| service_ip | 对外注册 IP | 自动获取 |
| service_port | 对外注册端口 | 使用 MCP `port` |
| service_group | 服务分组 | `DEFAULT_GROUP` |
| service_name | 服务名 | `{name}::{version}` |
| service_ephemeral | 是否临时实例 | `True` |
| service_metadata | 实例元数据 | `{}` |

SDK 自动完成 MCP 定义发布、运行实例注册、变更订阅、实例注销和客户端关闭。一般情况下不需要设置服务注册开关，也不需要手动调用 Nacos API。

## 依赖项

- Python >= 3.10
- mcp >= 1.25.0, < 2.0.0
- nacos-mcp-wrapper-python >= 1.1.0
- nacos-sdk-python >= 3.0.2
- jsonref >= 1.0.0
- httpx >= 0.27.0
- python-dotenv >= 1.0.0

## 打包发布（维护者）

1. 确认 `pyproject.toml` 的 `version` 与 `src/phnix_nacos_mcp/__init__.py` 的 `__version__` 一致，且 PyPI 上尚未存在该版本。
2. 清空旧的构建产物后重新打包，避免 `dist/` 里残留旧版本文件被一起上传：

   ```bash
   rm -rf dist build src/*.egg-info
   pip install build twine
   python -m build
   ```

3. 检查 `dist/` 下只生成本次版本的 `.whl` 和 `.tar.gz` 后上传：

   ```bash
   twine upload dist/*
   ```

   上传令牌使用环境变量 `TWINE_PASSWORD`（或本地 `.pypirc`），不要把 `pip_token` 等令牌文件提交到仓库。

## 许可证

MIT License

## 贡献

欢迎提交 Issue 和 Pull Request！

## 更新日志

### 0.1.0 (2026-04-08)

- 初始版本
- 支持基本的 MCP 服务器注册功能
- 支持 stdio、SSE、StreamableHTTP 传输协议