# Phnix Nacos MCP

一个用于 Nacos MCP 服务器注册和管理的 Python 包装器库。

## 功能特性

- 支持将 MCP 服务器注册到 Nacos 服务发现平台
- 支持多种传输协议：stdio、SSE、StreamableHTTP
- 自动服务发现和注册
- 兼容 Nacos MCP 生态系统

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
- mcp >= 1.0.0
- nacos-mcp-wrapper-python >= 0.1.0
- jsonref >= 1.0.0

## 许可证

MIT License

## 贡献

欢迎提交 Issue 和 Pull Request！

## 更新日志

### 0.1.0 (2026-04-08)

- 初始版本
- 支持基本的 MCP 服务器注册功能
- 支持 stdio、SSE、StreamableHTTP 传输协议