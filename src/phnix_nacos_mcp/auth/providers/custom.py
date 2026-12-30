import logging
from collections.abc import Awaitable, Callable
from urllib.parse import quote

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import Response

from phnix_nacos_mcp.auth.broker import McpOAuthBroker
from phnix_nacos_mcp.auth.models import AuthUser, LoginContext
from phnix_nacos_mcp.auth.pages import render_password_form_page
from phnix_nacos_mcp.auth.provider import BaseAuthProvider

logger = logging.getLogger(__name__)


class CustomPasswordAuth(BaseAuthProvider):
    """Password-form provider driven by a user-supplied async verify function."""

    def __init__(
        self,
        authenticate: Callable[[str, str], Awaitable[AuthUser | None]],
        *,
        name: str = "custom",
        title: str = "账号密码登录",
    ):
        self.authenticate = authenticate
        self.name = name
        self.title = title
        self.display_name = title

    async def start_login(self, ctx: LoginContext) -> Response:
        action_url = f"/oauth/custom/{self.name}/submit?txn={quote(ctx.txn_id, safe='')}"
        return render_password_form_page(action_url, title=self.title)

    def register_routes(self, mcp: FastMCP, broker: McpOAuthBroker) -> None:
        mcp.custom_route(
            f"/oauth/custom/{self.name}/submit",
            methods=["POST"],
            name=f"phnix_oauth_{self.name}_submit",
        )(self._make_submit_handler(broker))

    def _make_submit_handler(self, broker: McpOAuthBroker):
        async def submit(request: Request) -> Response:
            txn_id = request.query_params.get("txn", "")
            if not txn_id or not await broker.has_login_txn(txn_id):
                return broker.login_error_response("登录会话已过期或不存在，请返回客户端重新发起登录")

            action_url = f"/oauth/custom/{self.name}/submit?txn={quote(txn_id, safe='')}"
            form = await request.form()
            username = str(form.get("username") or "")
            password = str(form.get("password") or "")

            try:
                user = await self.authenticate(username, password)
            except Exception:
                logger.exception("Custom password authenticate raised an error")
                return render_password_form_page(
                    action_url,
                    title=self.title,
                    error="登录服务暂时异常，请稍后重试",
                    status_code=500,
                )

            if user is None:
                return render_password_form_page(
                    action_url,
                    title=self.title,
                    error="用户名或密码错误",
                    status_code=401,
                )

            if not user.provider:
                user = user.model_copy(update={"provider": self.name})
            return await broker.complete_login(txn_id, user)

        return submit
