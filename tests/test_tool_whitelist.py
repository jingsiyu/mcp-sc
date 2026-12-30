from __future__ import annotations

import pytest

from mcp_sc.client.http_client import SupplyChainClient
from mcp_sc.config import Settings
from mcp_sc.middleware.audit import AuditLogger
from mcp_sc.middleware.auth import AuthService
from mcp_sc.middleware.cache import UserScopedTTLCache
from mcp_sc.middleware.guard import (
    SecurityPolicyError,
    SlidingWindowRateLimiter,
    validate_path_allowed,
)
from mcp_sc.registry import RuntimeServices, ToolRegistry, ToolSpec
from mcp_sc.server import build_default_registry


def _make_services() -> RuntimeServices:
    cfg = Settings(
        scm_env="dev",
        scm_base_url="https://example.test/prod-api",
        scm_auth_mode="passthrough",
    )
    auth = AuthService(cfg)
    client = SupplyChainClient(cfg, auth)
    return RuntimeServices(
        settings=cfg,
        auth=auth,
        client=client,
        rate_limiter=SlidingWindowRateLimiter(max_per_minute=60),
        audit=AuditLogger(),
        hot_cache=UserScopedTTLCache(ttl_seconds=cfg.scm_hot_cache_ttl),
    )


def test_default_registry_has_18_safe_readonly_tools() -> None:
    registry = build_default_registry(_make_services())
    names = {s.name for s in registry.specs}
    assert len(registry.specs) == 18
    assert "search_minor_purchase_orders" in names
    assert "get_approval_progress" in names
    assert all(s.read_only and s.http_method == "GET" for s in registry.specs)


@pytest.mark.parametrize(
    "forbidden_path",
    [
        # 8 个 GET 写/删接口
        "/in-store/delete/1",
        "/out-store/delete/1",
        "/store-delivery/delete/1",
        "/store-delivery-return/delete/1",
        "/store-allot/delete/1",
        "/store-allot/findByPage",
        "/settlement/delete/1",
        "/in-store/in-check-order/123",
        "/settlement-report-check/update/123",
        # 敏感凭据与流式
        "/commodity/external-quick-login/resolve",
        "/in-store/return-stream",
        # 高危业务写
        "/check/order/modifyPrice",
        "/check/order/forceAccept",
        "/check/order/forceAcceptPc",
        "/check/order/forceClose",
        "/settlement/create",
        "/commodity/saleAccountInvoice/redBill",
        # 废弃遗留接口
        "/commodity/list",
        # 导出/视频流
        "/commodity/purchaseOrder/export",
        "/commodity/truck/getPreviewURLs",
    ],
)
def test_forbidden_paths_rejected(forbidden_path: str) -> None:
    registry = ToolRegistry()
    with pytest.raises(SecurityPolicyError):
        registry.register(
            ToolSpec(
                name="bad_tool",
                domain="inventory",
                description="bad",
                http_method="GET",
                upstream_paths=(forbidden_path,),
                read_only=True,
            )
        )


def test_readonly_tool_must_use_get() -> None:
    registry = ToolRegistry()
    with pytest.raises(SecurityPolicyError):
        registry.register(
            ToolSpec(
                name="post_readonly",
                domain="procurement",
                description="bad",
                http_method="POST",
                upstream_paths=("/commodity/purchaseOrder/list",),
                read_only=True,
            )
        )


def test_write_tool_must_be_paired() -> None:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="confirm_purchase_plan",
            domain="procurement",
            description="confirm without prepare",
            http_method="POST",
            upstream_paths=("/commodity/purchasePlan",),
            read_only=False,
        )
    )
    with pytest.raises(SecurityPolicyError):
        registry.validate_all()


@pytest.mark.parametrize(
    "bypass_path",
    [
        "/in-store/detail/../delete/1",
        "/in-store/detail/..\\delete\\1",
        "/in-store/detail/1?x=1",
        "/in-store/detail/1#frag",
        "/in-store/detail/%2e%2e/delete/1",
    ],
)
def test_validate_path_allowed_blocks_traversal_and_injection(bypass_path: str) -> None:
    with pytest.raises(SecurityPolicyError):
        validate_path_allowed(bypass_path)


def test_validate_path_allowed_allows_readonly_dict_with_audit_keyword() -> None:
    validate_path_allowed("/system/dict/data/type/transfer_audit_state")
    with pytest.raises(SecurityPolicyError):
        validate_path_allowed("/system/dict/data/type/../delete/1")


def test_rate_limiter_prunes_expired_buckets(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 100.0
    monkeypatch.setattr("mcp_sc.middleware.guard.time.monotonic", lambda: now)
    limiter = SlidingWindowRateLimiter(max_per_minute=5, window_seconds=10.0, max_buckets=3)
    limiter.check_and_consume("a1", "u1")
    limiter.check_and_consume("a2", "u2")
    limiter.check_and_consume("a3", "u3")
    assert len(limiter._buckets) == 3

    now = 120.0
    limiter.check_and_consume("a4", "u4")
    assert len(limiter._buckets) == 1
    assert ("a4", "u4") in limiter._buckets
