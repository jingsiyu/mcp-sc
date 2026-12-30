"""供应链后端 HTTP 客户端适配层（RuoYi 协议）。"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Mapping
from typing import Any, Literal

import httpx

from mcp_sc.client.ruoyi_params import tans_params
from mcp_sc.config import Settings
from mcp_sc.middleware.auth import AuthService
from mcp_sc.middleware.guard import validate_path_allowed

TimeoutTier = Literal["detail", "list", "stats"]

_BINARY_CONTENT_TYPES = (
    "application/octet-stream",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument",
    "application/pdf",
    "image/",
    "video/",
    "audio/",
)


class UpstreamError(RuntimeError):
    """统一的下游错误抽象，对应方案 4.4 节错误码映射。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        hint: str | None = None,
        upstream_code: int | str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.hint = hint
        self.upstream_code = upstream_code


class SupplyChainClient:
    """只读 RuoYi HTTP 客户端：Bearer 透传、tansParams、超时分级与错误翻译。"""

    def __init__(
        self,
        settings: Settings,
        auth_service: AuthService,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_backoff: float = 0.15,
    ) -> None:
        self._settings = settings
        self._auth = auth_service
        self._transport = transport
        self._retry_backoff = max(0.0, float(retry_backoff))
        self._client: httpx.AsyncClient | None = None
        self._client_loop: asyncio.AbstractEventLoop | None = None

    def _get_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if (
            self._client is None
            or self._client.is_closed
            or self._client_loop is not loop
        ):
            limits = httpx.Limits(
                max_connections=50,
                max_keepalive_connections=20,
                keepalive_expiry=30.0,
            )
            self._client = httpx.AsyncClient(
                limits=limits,
                transport=self._transport,
            )
            self._client_loop = loop
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            try:
                loop = asyncio.get_running_loop()
                if self._client_loop is loop:
                    await self._client.aclose()
            finally:
                self._client = None
                self._client_loop = None

    async def _sleep_backoff(self) -> None:
        if self._retry_backoff > 0:
            delay = self._retry_backoff + random.uniform(0.0, self._retry_backoff * 0.5)
            await asyncio.sleep(delay)

    def _timeout_for(self, tier: TimeoutTier) -> float:
        if tier == "detail":
            return self._settings.scm_timeout_detail
        if tier == "stats":
            return self._settings.scm_timeout_stats
        return self._settings.scm_timeout_list

    def _build_url(self, path: str, params: Mapping[str, Any] | None) -> str:
        normalized = "/" + path.strip().lstrip("/")
        validate_path_allowed(normalized)
        query = tans_params(params)
        base = self._settings.scm_base_url + normalized
        return f"{base}?{query}" if query else base

    async def get_json(
        self,
        path: str,
        token: str,
        *,
        params: Mapping[str, Any] | None = None,
        timeout_tier: TimeoutTier = "list",
        trace_id: str | None = None,
    ) -> dict[str, Any]:
        """发送只读 GET 请求并按 RuoYi 规范解包。

        - 运行期强制通过 guard.validate_path_allowed 复检路径安全。
        - 复用连接池；仅对 RequestError、HTTP 5xx、biz_code=500 及 detail 档超时最多重试 1 次（带抖动退避）。
        """
        url = self._build_url(path, params)
        headers: dict[str, str] = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        if trace_id:
            headers["X-Trace-Id"] = trace_id
        timeout = httpx.Timeout(self._timeout_for(timeout_tier))

        max_attempts = 2
        last_error: UpstreamError | None = None
        client = self._get_client()

        for attempt in range(1, max_attempts + 1):
            try:
                resp = await client.get(url, headers=headers, timeout=timeout)
            except httpx.TimeoutException:
                last_error = UpstreamError(
                    "UPSTREAM_TIMEOUT",
                    f"供应链接口响应超时（>{self._timeout_for(timeout_tier)}s）",
                    retryable=True,
                    hint="请缩小日期范围或减少 page_size 后重试。",
                )
                if timeout_tier == "detail" and attempt < max_attempts:
                    await self._sleep_backoff()
                    continue
                raise last_error
            except httpx.RequestError:
                last_error = UpstreamError(
                    "UPSTREAM_UNAVAILABLE",
                    "供应链后端连接失败",
                    retryable=True,
                    hint="请检查后端服务状态或网络连通性。",
                )
                if attempt < max_attempts:
                    await self._sleep_backoff()
                    continue
                raise last_error

            # HTTP 层状态码处理
            if resp.status_code == 401:
                self._auth.evict(token)
                raise UpstreamError(
                    "AUTH_EXPIRED",
                    "认证已失效或已过期，请刷新 Token",
                    retryable=False,
                    hint="重新获取有效的供应链 Bearer Token 后再调用。",
                    upstream_code=401,
                )
            if resp.status_code == 403:
                raise UpstreamError(
                    "FORBIDDEN",
                    "当前用户无权访问该业务数据",
                    retryable=False,
                    hint="请确认当前账号具备对应业务角色与数据范围权限。",
                    upstream_code=403,
                )
            if resp.status_code >= 500:
                last_error = UpstreamError(
                    "UPSTREAM_ERROR",
                    "供应链服务内部异常",
                    retryable=True,
                    hint="上游服务暂时异常，可稍后重试。",
                    upstream_code=resp.status_code,
                )
                if attempt < max_attempts:
                    await self._sleep_backoff()
                    continue
                raise last_error
            if resp.status_code >= 400:
                raise UpstreamError(
                    "UPSTREAM_BUSINESS_ERROR",
                    f"上游请求失败（HTTP {resp.status_code}）",
                    retryable=False,
                    upstream_code=resp.status_code,
                )

            content_type = resp.headers.get("content-type", "").lower()
            if any(ct in content_type for ct in _BINARY_CONTENT_TYPES):
                raise UpstreamError(
                    "UNSUPPORTED_MEDIA_TYPE",
                    "下游返回二进制或流式内容，MCP 仅支持结构化 JSON 查询",
                    retryable=False,
                    upstream_code=resp.status_code,
                )

            try:
                body = resp.json()
            except ValueError as exc:
                raise UpstreamError(
                    "UPSTREAM_ERROR",
                    "下游返回非合法 JSON 响应",
                    retryable=False,
                    upstream_code=resp.status_code,
                ) from exc

            if not isinstance(body, dict):
                raise UpstreamError(
                    "UPSTREAM_ERROR",
                    "下游返回结构不符合预期",
                    retryable=False,
                    upstream_code=resp.status_code,
                )

            biz_code = body.get("code", 200)
            if biz_code == 200 or biz_code is None:
                return body
            if biz_code == 401:
                self._auth.evict(token)
                raise UpstreamError(
                    "AUTH_EXPIRED",
                    "认证已失效或已过期，请刷新 Token",
                    retryable=False,
                    hint="重新获取有效的供应链 Bearer Token 后再调用。",
                    upstream_code=401,
                )
            if biz_code == 403:
                raise UpstreamError(
                    "FORBIDDEN",
                    "当前用户无权访问该业务数据",
                    retryable=False,
                    hint="请确认当前账号具备对应业务角色与数据范围权限。",
                    upstream_code=403,
                )
            if biz_code == 601:
                msg = str(body.get("msg") or "业务提示或警告")[:200]
                raise UpstreamError(
                    "BUSINESS_WARNING",
                    msg,
                    retryable=False,
                    hint="请核对查询条件或单据状态后调整重试。",
                    upstream_code=601,
                )
            if biz_code == 500:
                msg = str(body.get("msg") or "供应链服务内部异常")[:200]
                last_error = UpstreamError(
                    "UPSTREAM_ERROR",
                    msg,
                    retryable=True,
                    hint="上游业务处理失败，可稍后重试或联系管理员。",
                    upstream_code=500,
                )
                if attempt < max_attempts:
                    await self._sleep_backoff()
                    continue
                raise last_error

            msg = str(body.get("msg") or f"业务异常（code={biz_code}）")[:200]
            raise UpstreamError(
                "UPSTREAM_BUSINESS_ERROR",
                msg,
                retryable=False,
                upstream_code=biz_code,
            )

        assert last_error is not None
        raise last_error

    async def get_user_info(self, token: str) -> dict[str, Any]:
        """调用 /getInfo 获取并校验当前用户上下文。"""
        return await self.get_json("/getInfo", token, timeout_tier="detail")
