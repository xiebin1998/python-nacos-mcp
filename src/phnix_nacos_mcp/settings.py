from dataclasses import dataclass, field
from typing import Any

from nacos_mcp_wrapper.server.nacos_settings import NacosSettings
from v2.nacos.common.auth import CredentialsProvider


@dataclass(frozen=True)
class NacosConfig:
    server_addr: str = "127.0.0.1:8848"
    namespace: str = "public"
    username: str | None = None
    password: str | None = None
    access_key: str | None = None
    secret_key: str | None = None
    service_ip: str | None = None
    service_port: int | None = None
    service_group: str = "DEFAULT_GROUP"
    service_name: str | None = None
    service_ephemeral: bool = True
    service_metadata: dict[str, str] = field(default_factory=dict)
    app_conn_labels: dict[str, Any] = field(default_factory=dict)
    credential_provider: CredentialsProvider | None = None

    def to_nacos_settings(self) -> NacosSettings:
        return NacosSettings(
            SERVER_ADDR=self.server_addr,
            NAMESPACE=self.namespace,
            USERNAME=self.username,
            PASSWORD=self.password,
            ACCESS_KEY=self.access_key,
            SECRET_KEY=self.secret_key,
            SERVICE_IP=self.service_ip,
            SERVICE_PORT=self.service_port,
            SERVICE_GROUP=self.service_group,
            SERVICE_NAME=self.service_name,
            SERVICE_EPHEMERAL=self.service_ephemeral,
            SERVICE_META_DATA=self.service_metadata,
            APP_CONN_LABELS=self.app_conn_labels,
            CREDENTIAL_PROVIDER=self.credential_provider,
        )
