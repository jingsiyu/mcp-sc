"""结构化 JSON 审计日志（绝不记录明文 Token 或敏感凭据）。"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from threading import Lock
from typing import Any

from mcp_sc.client.sanitizer import now_cst_iso, sanitize_value

_AUDIT_LOGGER = logging.getLogger("mcp_sc.audit")

_SENSITIVE_PARAM_KEYS = frozenset(
    {"token", "authorization", "password", "secret", "api_key", "apikey", "cookie"}
)


def summarize_params(params: Mapping[str, Any] | None) -> str:
    """生成脱敏后的参数摘要（不含 token/password/secret）。"""
    if not params:
        return "{}"
    cleaned: dict[str, Any] = {}
    for k, v in params.items():
        if str(k).lower() in _SENSITIVE_PARAM_KEYS:
            cleaned[str(k)] = "[redacted]"
        else:
            cleaned[str(k)] = sanitize_value(
                v, field_name=str(k), mask_price=True, mask_phone=True, max_text_len=80
            )
    text = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"), default=str)
    if len(text) > 512:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        return text[:400] + f"...(sha256:{digest})"
    return text


class AuditLogger:
    def __init__(
        self,
        logger: logging.Logger | None = None,
        slow_threshold_ms: float = 2000.0,
    ) -> None:
        self._logger = logger or _AUDIT_LOGGER
        self._slow_threshold_ms = max(0.0, float(slow_threshold_ms))
        self._lock = Lock()
        self._total_calls = 0
        self._error_calls = 0
        self._rate_limited_calls = 0
        self._slow_calls = 0
        self._cache_hits = 0

    def log_call(
        self,
        *,
        trace_id: str,
        agent_id: str,
        user_name: str,
        dept_id: int | str | None,
        tool_name: str,
        params: Mapping[str, Any] | None,
        upstream_path: str,
        upstream_code: int | str | None,
        result_status: str,
        duration_ms: float,
        cache_hit: bool = False,
        business_no: str | None = None,
        confirmed_by: str | None = None,
    ) -> dict[str, Any]:
        is_slow = duration_ms >= self._slow_threshold_ms
        with self._lock:
            self._total_calls += 1
            if result_status != "ok":
                self._error_calls += 1
            if result_status == "rate_limited":
                self._rate_limited_calls += 1
            if is_slow:
                self._slow_calls += 1
            if cache_hit:
                self._cache_hits += 1

        record: dict[str, Any] = {
            "timestamp": now_cst_iso(),
            "trace_id": trace_id,
            "agent_id": agent_id or "unknown",
            "user_name": user_name or "unknown",
            "dept_id": dept_id,
            "tool_name": tool_name,
            "params_digest": summarize_params(params),
            "upstream_path": upstream_path,
            "upstream_code": upstream_code,
            "business_no": business_no,
            "result_status": result_status,
            "duration_ms": round(duration_ms, 2),
        }
        if is_slow:
            record["slow_query"] = True
        if cache_hit:
            record["cache_hit"] = True
        if confirmed_by is not None:
            record["confirmed_by"] = confirmed_by
        self._logger.info(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        return record

    def snapshot_metrics(self) -> dict[str, Any]:
        """返回非敏感的进程内调用指标快照。"""
        with self._lock:
            total = self._total_calls
            cache_hit_rate = round(self._cache_hits / total, 4) if total > 0 else 0.0
            return {
                "total_calls": total,
                "error_calls": self._error_calls,
                "rate_limited_calls": self._rate_limited_calls,
                "slow_calls": self._slow_calls,
                "cache_hits": self._cache_hits,
                "cache_hit_rate": cache_hit_rate,
            }
