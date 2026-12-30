from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken

from phnix_nacos_mcp.auth.models import AuthUser


def get_current_access_token() -> AccessToken:
    token = get_access_token()
    if token is None:
        raise RuntimeError("当前请求未携带有效的 Bearer Token")
    return token


def get_current_user() -> AuthUser:
    token = get_current_access_token()
    user = getattr(token, "user", None)
    if not isinstance(user, AuthUser):
        raise RuntimeError("当前 Token 不包含登录用户信息（非 OAuth 登录流程签发）")
    return user


def get_upstream_token() -> str | None:
    token = get_current_access_token()
    return getattr(token, "upstream_token", None)
