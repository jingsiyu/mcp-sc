"""环境强隔离配置加载。

SCM_ENV 为必填且无默认值，缺失时拒绝启动以防多环境串库。
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALL_DOMAINS: tuple[str, ...] = (
    "master_data",
    "procurement",
    "delivery_check",
    "inventory",
    "settlement_stats",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../shared/.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    scm_env: Literal["dev", "stage", "prod"] = Field(
        ..., description="目标运行环境（dev|stage|prod），必填且无默认值。"
    )
    scm_base_url: str = Field(
        ..., description="供应链后端网关基址（如 https://zhtctest.ectas.com.cn/prod-api）。"
    )
    scm_auth_mode: Literal["passthrough", "static_token"] = Field(
        default="passthrough",
        description="鉴权模式：passthrough（透传请求头 Bearer Token）| static_token（仅限联调/只读巡检）。",
    )
    scm_static_token: str | None = Field(
        default=None,
        description="static_token 模式下使用的只读测试 Token。",
    )
    scm_enabled_domains: str = Field(
        default=",".join(ALL_DOMAINS),
        description="启用的业务域列表（逗号分隔）。",
    )

    scm_mask_price: bool = Field(default=True, description="是否脱敏价格/成本/毛利字段。")
    scm_mask_phone: bool = Field(default=True, description="是否脱敏手机号/联系方式字段。")

    scm_default_page_size: int = Field(default=10, ge=1, le=50)
    scm_max_page_size: int = Field(default=50, ge=1, le=100)
    scm_max_response_bytes: int = Field(default=65536, ge=1024, le=1024 * 1024)

    scm_timeout_detail: float = Field(default=10.0, gt=0)
    scm_timeout_list: float = Field(default=15.0, gt=0)
    scm_timeout_stats: float = Field(default=30.0, gt=0)

    scm_auth_cache_ttl: float = Field(default=45.0, ge=0)
    scm_hot_cache_ttl: float = Field(
        default=5.0, ge=0, description="热点只读主数据/字典按用户隔离短时缓存 TTL（秒）。"
    )
    scm_enforce_permissions: bool = Field(
        default=False,
        description="是否开启 RuoYi 权限字符二次校验（待后端确认全量权限点映射后启用）。",
    )
    scm_rate_limit_per_min: int = Field(default=60, ge=1)

    mcp_transport: Literal["streamable-http", "stdio"] = Field(default="streamable-http")
    mcp_host: str = Field(default="127.0.0.1")
    mcp_port: int = Field(default=8000, ge=1, le=65535)
    mcp_stateless_http: bool = Field(
        default=False, description="多副本水平扩展部署时启用无状态 Streamable HTTP。"
    )
    mcp_json_response: bool = Field(
        default=False, description="是否以 JSON 替代 SSE 返回单次 HTTP 响应。"
    )
    mcp_allowed_hosts: str = Field(
        default="",
        description="逗号分隔的允许 Host 白名单（用于 Nginx/K8s 内网域名反代，避免 421）。",
    )

    @field_validator("scm_base_url")
    @classmethod
    def _strip_base_url(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("SCM_BASE_URL 必须以 http:// 或 https:// 开头")
        return cleaned

    @field_validator("scm_static_token")
    @classmethod
    def _clean_static_token(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if stripped.lower().startswith("bearer "):
            stripped = stripped[7:].strip()
        return stripped or None

    @model_validator(mode="after")
    def _validate_consistency(self) -> "Settings":
        if self.scm_default_page_size > self.scm_max_page_size:
            raise ValueError("SCM_DEFAULT_PAGE_SIZE 不能大于 SCM_MAX_PAGE_SIZE")
        if self.scm_auth_mode == "static_token" and not self.scm_static_token:
            raise ValueError("SCM_AUTH_MODE=static_token 时必须配置 SCM_STATIC_TOKEN")
        if self.scm_env == "prod" and self.scm_auth_mode == "static_token":
            raise ValueError("生产环境 (SCM_ENV=prod) 禁止使用 static_token 模式")
        unknown = [d for d in self.enabled_domain_list if d not in ALL_DOMAINS]
        if unknown:
            raise ValueError(f"SCM_ENABLED_DOMAINS 存在未知域: {', '.join(unknown)}")
        return self

    @property
    def enabled_domain_list(self) -> list[str]:
        return [d.strip() for d in self.scm_enabled_domains.split(",") if d.strip()]

    @property
    def enabled_domain_set(self) -> frozenset[str]:
        return frozenset(self.enabled_domain_list)

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]
