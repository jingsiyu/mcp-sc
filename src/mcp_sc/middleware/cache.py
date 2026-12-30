"""按用户（token_hash）隔离的线程安全短时 TTL 缓存。"""

from __future__ import annotations

import copy
import time
from threading import Lock
from typing import Any


class UserScopedTTLCache:
    """热点只读主数据与字典缓存。

    所有缓存键强制绑定 (token_hash, key)，严禁跨用户共享数据。
    """

    def __init__(self, ttl_seconds: float = 5.0, max_entries: int = 512) -> None:
        self._ttl_seconds = max(0.0, float(ttl_seconds))
        self._max_entries = max(1, int(max_entries))
        self._entries: dict[tuple[str, str], tuple[float, Any]] = {}
        self._lock = Lock()

    def get(self, token_hash: str, key: str) -> Any | None:
        if self._ttl_seconds <= 0 or not token_hash:
            return None
        now = time.monotonic()
        composite = (token_hash, key)
        with self._lock:
            item = self._entries.get(composite)
            if item is None:
                return None
            expires_at, value = item
            if expires_at <= now:
                self._entries.pop(composite, None)
                return None
            return copy.deepcopy(value)

    def set(self, token_hash: str, key: str, value: Any) -> None:
        if self._ttl_seconds <= 0 or not token_hash:
            return
        now = time.monotonic()
        composite = (token_hash, key)
        with self._lock:
            if len(self._entries) >= self._max_entries and composite not in self._entries:
                expired = [k for k, (exp, _) in self._entries.items() if exp <= now]
                for k in expired:
                    self._entries.pop(k, None)
                if len(self._entries) >= self._max_entries:
                    oldest_key = min(self._entries, key=lambda k: self._entries[k][0])
                    self._entries.pop(oldest_key, None)
            self._entries[composite] = (now + self._ttl_seconds, copy.deepcopy(value))

    def invalidate_user(self, token_hash: str) -> None:
        if not token_hash:
            return
        with self._lock:
            to_remove = [k for k in self._entries if k[0] == token_hash]
            for k in to_remove:
                self._entries.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
