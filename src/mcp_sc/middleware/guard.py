"""安全防护：路径黑名单、危险模式断言、写工具成对校验与滑动窗口限流。"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from collections.abc import Iterable
from threading import Lock
from typing import Protocol


class SecurityPolicyError(ValueError):
    """工具注册违反安全白名单/黑名单策略。"""


class RateLimitExceededError(RuntimeError):
    """调用方触发限流。"""


# 完整覆盖方案 2.3 & 7.1 节明确隔离的接口前缀（含 8 个 GET 写/删接口及废弃/敏感接口）
FORBIDDEN_EXACT_PREFIXES: tuple[str, ...] = (
    # 陷阱 1：8 个 GET 写/删接口（注：/store-allot 全系因后端表 g_store_allot 已下线一并封禁）
    "/in-store/delete",
    "/out-store/delete",
    "/store-delivery/delete",
    "/store-delivery-return/delete",
    "/store-allot",
    "/settlement/delete",
    "/in-store/in-check-order",
    "/settlement-report-check/update",
    # 陷阱 2：返回解密密码的第三方快捷登录接口
    "/commodity/external-quick-login",
    # 陷阱 3：流式接口
    "/in-store/return-stream",
    # 高危写/改价/红冲/强采/强关
    "/check/order/forceAccept",
    "/check/order/forceAcceptPc",
    "/check/order/forceClose",
    "/check/order/modifyPrice",
    "/settlement/create",
    "/commodity/saleAccountInvoice/redBill",
    # 废弃/无页面引用的遗留接口
    "/commodity/list",
    # 系统管理高危接口
    "/system/user",
    "/system/role",
    "/system/menu",
    "/system/config",
)

DANGEROUS_PATH_PATTERN = re.compile(
    r"(delete|remove|audit|force|modifyPrice|redBill|cancel|revoke|resolve|"
    r"return-stream|export|print|download|getPreviewURLs|getPlaybackURLs|"
    r"in-check-order|settlement-report-check/update)",
    re.IGNORECASE,
)


class ToolSpecLike(Protocol):
    name: str
    read_only: bool
    http_method: str
    upstream_paths: tuple[str, ...]


def validate_path_allowed(path: str) -> None:
    """校验单个上游路径未命中黑名单及危险模式。"""
    normalized = "/" + path.strip().lstrip("/")
    for forbidden in FORBIDDEN_EXACT_PREFIXES:
        if normalized == forbidden or normalized.startswith(forbidden + "/"):
            raise SecurityPolicyError(f"路径命中显式黑名单: {normalized} (规则: {forbidden})")
    match = DANGEROUS_PATH_PATTERN.search(normalized)
    if match:
        raise SecurityPolicyError(
            f"路径包含危险操作关键字 '{match.group(1)}': {normalized}"
        )


def validate_tool_registration(spec: ToolSpecLike) -> None:
    """静态校验单个工具是否符合只读/安全策略。"""
    if not spec.upstream_paths:
        raise SecurityPolicyError(f"工具 {spec.name} 未声明 upstream_paths")

    if spec.read_only:
        if spec.http_method.upper() != "GET":
            raise SecurityPolicyError(
                f"只读工具 {spec.name} 只能使用 GET 方法，当前为 {spec.http_method}"
            )
        for path in spec.upstream_paths:
            validate_path_allowed(path)
    else:
        for path in spec.upstream_paths:
            # 写工具仍受显式黑名单保护
            normalized = "/" + path.strip().lstrip("/")
            for forbidden in FORBIDDEN_EXACT_PREFIXES:
                if normalized == forbidden or normalized.startswith(forbidden + "/"):
                    raise SecurityPolicyError(
                        f"写工具 {spec.name} 路径命中显式黑名单: {normalized}"
                    )


def validate_write_tool_pairs(specs: Iterable[ToolSpecLike]) -> None:
    """校验非只读工具必须以 prepare_<action> / confirm_<action> 成对注册。"""
    prepares: set[str] = set()
    confirms: set[str] = set()
    for spec in specs:
        if spec.read_only:
            continue
        if spec.name.startswith("prepare_"):
            prepares.add(spec.name.removeprefix("prepare_"))
        elif spec.name.startswith("confirm_"):
            confirms.add(spec.name.removeprefix("confirm_"))
        else:
            raise SecurityPolicyError(
                f"写工具 {spec.name} 必须遵循 prepare_<action> / confirm_<action> 命名规范"
            )
    unpaired_prepare = sorted(prepares - confirms)
    unpaired_confirm = sorted(confirms - prepares)
    if unpaired_prepare or unpaired_confirm:
        raise SecurityPolicyError(
            f"写工具未成对注册: missing_confirm={unpaired_prepare}, missing_prepare={unpaired_confirm}"
        )


class SlidingWindowRateLimiter:
    """按 (agent_id, user_name) 维度的内存滑动窗口限流器。"""

    def __init__(self, max_per_minute: int = 60, window_seconds: float = 60.0) -> None:
        self._max_requests = max_per_minute
        self._window_seconds = window_seconds
        self._buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_consume(self, agent_id: str, user_name: str) -> None:
        key = (agent_id or "unknown", user_name or "anonymous")
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._max_requests:
                raise RateLimitExceededError(
                    f"调用频率超限（上限 {self._max_requests} 次/{int(self._window_seconds)}s）"
                )
            bucket.append(now)
