import threading
import time
from typing import Protocol

from mcp.shared.auth import OAuthClientInformationFull

from phnix_nacos_mcp.auth.models import AuthSession, AuthTransaction, McpAuthorizationCode


class TokenStore(Protocol):
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None: ...

    async def save_client(self, client: OAuthClientInformationFull) -> None: ...

    async def get_txn(self, txn_id: str) -> AuthTransaction | None: ...

    async def save_txn(self, txn_id: str, txn: AuthTransaction) -> None: ...

    async def pop_txn(self, txn_id: str) -> AuthTransaction | None: ...

    async def save_code(self, code: str, auth_code: McpAuthorizationCode) -> None: ...

    async def pop_code(self, code: str) -> McpAuthorizationCode | None: ...

    async def save_session(self, session: AuthSession) -> None: ...

    async def get_session(self, session_id: str) -> AuthSession | None: ...

    async def get_session_by_access_token(self, token: str) -> AuthSession | None: ...

    async def get_session_by_refresh_token(self, token: str) -> AuthSession | None: ...

    async def delete_session(self, session_id: str) -> None: ...


class InMemoryTokenStore:
    """Default single-process TokenStore with TTL expiry."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._clients: dict[str, OAuthClientInformationFull] = {}
        self._txns: dict[str, AuthTransaction] = {}
        self._codes: dict[str, McpAuthorizationCode] = {}
        self._sessions: dict[str, AuthSession] = {}
        self._access_index: dict[str, str] = {}
        self._refresh_index: dict[str, str] = {}

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self._lock:
            return self._clients.get(client_id)

    async def save_client(self, client: OAuthClientInformationFull) -> None:
        if not client.client_id:
            raise ValueError("client.client_id is required")
        with self._lock:
            self._clients[client.client_id] = client

    async def get_txn(self, txn_id: str) -> AuthTransaction | None:
        with self._lock:
            txn = self._txns.get(txn_id)
            if txn is None:
                return None
            if txn.expires_at < time.time():
                self._txns.pop(txn_id, None)
                return None
            return txn

    async def save_txn(self, txn_id: str, txn: AuthTransaction) -> None:
        with self._lock:
            self._txns[txn_id] = txn

    async def pop_txn(self, txn_id: str) -> AuthTransaction | None:
        with self._lock:
            txn = self._txns.pop(txn_id, None)
            if txn is None or txn.expires_at < time.time():
                return None
            return txn

    async def save_code(self, code: str, auth_code: McpAuthorizationCode) -> None:
        with self._lock:
            self._codes[code] = auth_code

    async def pop_code(self, code: str) -> McpAuthorizationCode | None:
        with self._lock:
            auth_code = self._codes.pop(code, None)
            if auth_code is None or auth_code.expires_at < time.time():
                return None
            return auth_code

    async def save_session(self, session: AuthSession) -> None:
        snapshot = session.model_copy(deep=True)
        with self._lock:
            old = self._sessions.get(session.session_id)
            if old is not None:
                if old.access_token:
                    self._access_index.pop(old.access_token, None)
                if old.refresh_token:
                    self._refresh_index.pop(old.refresh_token, None)
            self._sessions[session.session_id] = snapshot
            if snapshot.access_token:
                self._access_index[snapshot.access_token] = session.session_id
            if snapshot.refresh_token:
                self._refresh_index[snapshot.refresh_token] = session.session_id

    async def get_session(self, session_id: str) -> AuthSession | None:
        with self._lock:
            session = self._sessions.get(session_id)
            return session.model_copy(deep=True) if session is not None else None

    async def get_session_by_access_token(self, token: str) -> AuthSession | None:
        with self._lock:
            session_id = self._access_index.get(token)
            session = self._sessions.get(session_id) if session_id else None
            return session.model_copy(deep=True) if session is not None else None

    async def get_session_by_refresh_token(self, token: str) -> AuthSession | None:
        with self._lock:
            session_id = self._refresh_index.get(token)
            session = self._sessions.get(session_id) if session_id else None
            return session.model_copy(deep=True) if session is not None else None

    async def delete_session(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
            if session is not None:
                self._access_index.pop(session.access_token, None)
                self._refresh_index.pop(session.refresh_token, None)
