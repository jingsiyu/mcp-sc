from __future__ import annotations

import pytest

from mcp_sc.client.http_client import SupplyChainClient
from mcp_sc.config import Settings
from mcp_sc.middleware.audit import AuditLogger
from mcp_sc.middleware.auth import AuthService
from mcp_sc.middleware.cache import UserScopedTTLCache
from mcp_sc.middleware.guard import SecurityPolicyError, SlidingWindowRateLimiter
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
