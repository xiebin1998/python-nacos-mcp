from dataclasses import dataclass
from typing import Any

from mcp.server.auth.provider import AccessToken, AuthorizationCode, AuthorizationParams, RefreshToken
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import BaseModel, Field


class AuthUser(BaseModel):
    user_id: str
    username: str
    display_name: str | None = None
    provider: str = ""
    extra: dict[str, Any] = Field(default_factory=dict)


@dataclass(frozen=True)
class LoginContext:
    txn_id: str
    callback_url: str


class McpAuthorizationCode(AuthorizationCode):
    session_id: str


class McpRefreshToken(RefreshToken):
    session_id: str


class McpAccessToken(AccessToken):
    session_id: str
    user: AuthUser | None = None
    upstream_token: str | None = None


class AuthTransaction(BaseModel):
    client: OAuthClientInformationFull
    params: AuthorizationParams
    scopes: list[str]
    expires_at: float


class AuthSession(BaseModel):
    session_id: str
    client_id: str
    scopes: list[str]
    user: AuthUser
    resource: str | None = None
    upstream_token: str | None = None
    upstream_refresh_token: str | None = None
    upstream_expires_at: float | None = None
    access_token: str = ""
    refresh_token: str = ""
    access_expires_at: float = 0
    refresh_expires_at: float = 0
