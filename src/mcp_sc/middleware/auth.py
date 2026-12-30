"""鉴权上下文提取、/getInfo 校验与 Token SHA-256 哈希缓存。"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

from mcp_sc.config import Settings


class AuthError(RuntimeError):
    """鉴权失败（缺失或过期）。"""

    def __init__(self, code: str, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint


@dataclass(frozen=True)
class UserContext:
    user_name: str
    dept_id: int | str | None
    roles: frozenset[str] = field(default_factory=frozenset)
    permissions: frozenset[str] = field(default_factory=frozenset)
    token_hash: str = ""
    agent_id: str = "unknown"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def extract_bearer_token(headers: Mapping[str, str] | None) -> str | None:
    if not headers:
        return None
    auth_value = None
    for k, v in headers.items():
        if k.lower() == "authorization":
            auth_value = v
            break
    if not auth_value:
        return None
    parts = auth_value.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


def extract_agent_id(headers: Mapping[str, str] | None) -> str:
    if not headers:
        return "unknown"
    for k, v in headers.items():
        if k.lower() == "x-agent-id" and v.strip():
            return v.strip()[:64]
    return "unknown"


def _parse_user_info(payload: Mapping[str, Any], token_hash: str, agent_id: str) -> UserContext:
    user_obj = payload.get("user") if isinstance(payload.get("user"), Mapping) else payload
    user_name = str(user_obj.get("userName") or user_obj.get("nickName") or "unknown")
    dept_id = user_obj.get("deptId")
    roles_raw = payload.get("roles") or []
    perms_raw = payload.get("permissions") or []
    roles = frozenset(str(r) for r in roles_raw) if isinstance(roles_raw, list) else frozenset()
    perms = frozenset(str(p) for p in perms_raw) if isinstance(perms_raw, list) else frozenset()
    return UserContext(
        user_name=user_name,
        dept_id=dept_id,
        roles=roles,
        permissions=perms,
        token_hash=token_hash,
        agent_id=agent_id,
    )


class AuthService:
    """支持 passthrough / static_token 双模式及 SHA-256 哈希缓存。"""

    def __init__(
        self,
        settings: Settings,
        on_evict: Callable[[str], None] | None = None,
        max_entries: int = 1024,
    ) -> None:
        self._settings = settings
        self._max_entries = max(1, int(max_entries))
        self._cache: dict[str, tuple[float, UserContext]] = {}
        self._evict_listeners: list[Callable[[str], None]] = []
        if on_evict is not None:
            self._evict_listeners.append(on_evict)
        self._lock = Lock()
        self._inflight: dict[tuple[int, str], tuple[asyncio.Lock, int]] = {}

    def add_evict_listener(self, callback: Callable[[str], None]) -> None:
        with self._lock:
            self._evict_listeners.append(callback)

    def resolve_token(self, headers: Mapping[str, str] | None) -> tuple[str, str]:
        """返回 (raw_token, agent_id)。缺失 Token 时抛出 AUTH_REQUIRED。"""
        agent_id = extract_agent_id(headers)
        if self._settings.scm_auth_mode == "static_token":
            token = self._settings.scm_static_token
            if not token:
                raise AuthError("AUTH_REQUIRED", "未配置静态测试 Token")
            return token, agent_id

        token = extract_bearer_token(headers)
        if not token:
            raise AuthError(
                "AUTH_REQUIRED",
                "缺少 Authorization: Bearer <token> 请求头",
                hint="请在 MCP HTTP 请求头中透传有效的供应链用户 Bearer Token。",
            )
        return token, agent_id

    def evict(self, token: str) -> None:
        """下游返回 401 时立即逐出对应缓存项并通知关联缓存。"""
        token_hash = hash_token(token)
        with self._lock:
            self._cache.pop(token_hash, None)
            listeners = list(self._evict_listeners)
        for listener in listeners:
            listener(token_hash)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _get_cached_locked(self, t_hash: str, now: float, agent_id: str) -> UserContext | None:
        entry = self._cache.get(t_hash)
        if entry is None:
            return None
        if entry[0] <= now:
            self._cache.pop(t_hash, None)
            return None
        cached = entry[1]
        if cached.agent_id != agent_id:
            return UserContext(
                user_name=cached.user_name,
                dept_id=cached.dept_id,
                roles=cached.roles,
                permissions=cached.permissions,
                token_hash=t_hash,
                agent_id=agent_id,
            )
        return cached

    def _set_cached_locked(self, t_hash: str, expires_at: float, user_ctx: UserContext, now: float) -> None:
        if len(self._cache) >= self._max_entries and t_hash not in self._cache:
            expired = [k for k, (exp, _) in self._cache.items() if exp <= now]
            for k in expired:
                self._cache.pop(k, None)
            if len(self._cache) >= self._max_entries:
                oldest_key = min(self._cache, key=lambda k: self._cache[k][0])
                self._cache.pop(oldest_key, None)
        self._cache[t_hash] = (expires_at, user_ctx)

    async def authenticate(
        self,
        headers: Mapping[str, str] | None,
        fetch_user_info: Callable[[str], Awaitable[Mapping[str, Any]]],
    ) -> tuple[str, UserContext]:
        """校验 Token 并返回 (raw_token, UserContext)。

        缓存键与值中均不保存明文 token；同一事件循环内按 token_hash 做 singleflight 去重。
        """
        token, agent_id = self.resolve_token(headers)
        t_hash = hash_token(token)
        ttl = self._settings.scm_auth_cache_ttl

        if ttl > 0:
            now = time.monotonic()
            with self._lock:
                cached = self._get_cached_locked(t_hash, now, agent_id)
                if cached is not None:
                    return token, cached

        if ttl <= 0:
            payload = await fetch_user_info(token)
            return token, _parse_user_info(payload, t_hash, agent_id)

        loop_key = (id(asyncio.get_running_loop()), t_hash)
        with self._lock:
            inflight_entry = self._inflight.get(loop_key)
            if inflight_entry is None:
                inflight_lock = asyncio.Lock()
                self._inflight[loop_key] = (inflight_lock, 1)
            else:
                inflight_lock, count = inflight_entry
                self._inflight[loop_key] = (inflight_lock, count + 1)

        try:
            async with inflight_lock:
                now = time.monotonic()
                with self._lock:
                    cached = self._get_cached_locked(t_hash, now, agent_id)
                    if cached is not None:
                        return token, cached

                payload = await fetch_user_info(token)
                user_ctx = _parse_user_info(payload, t_hash, agent_id)
                write_now = time.monotonic()
                with self._lock:
                    self._set_cached_locked(t_hash, write_now + ttl, user_ctx, write_now)
                return token, user_ctx
        finally:
            with self._lock:
                current = self._inflight.get(loop_key)
                if current is not None:
                    lock_obj, count = current
                    if count <= 1:
                        self._inflight.pop(loop_key, None)
                    else:
                        self._inflight[loop_key] = (lock_obj, count - 1)
