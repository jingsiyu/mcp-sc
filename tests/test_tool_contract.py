from __future__ import annotations

import importlib.util
import json
import logging
from pathlib import Path

import httpx
import pytest
import respx
from pydantic import ValidationError

from mcp_sc.config import Settings
from mcp_sc.server import create_mcp_server

BASE_URL = "https://mock-scm.local/prod-api"
SECRET_TOKEN = "very-secret-bearer-token-12345"


def _dev_settings(**overrides: object) -> Settings:
    data: dict[str, object] = {
        "scm_env": "dev",
        "scm_base_url": BASE_URL,
        "scm_auth_mode": "static_token",
        "scm_static_token": SECRET_TOKEN,
        "scm_auth_cache_ttl": 60.0,
        "scm_mask_price": True,
        "scm_mask_phone": True,
    }
    data.update(overrides)
    return Settings(**data)  # type: ignore[arg-type]


def _load_probe_module():
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "verify_upstream.py"
    spec = importlib.util.spec_from_file_location("verify_upstream", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules["verify_upstream"] = module
    spec.loader.exec_module(module)
    return module


def test_settings_requires_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SCM_ENV", raising=False)
    monkeypatch.delenv("SCM_BASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_settings_forbids_static_token_in_prod() -> None:
    with pytest.raises(ValidationError):
        Settings(
            scm_env="prod",
            scm_base_url=BASE_URL,
            scm_auth_mode="static_token",
            scm_static_token="abc",
        )


@pytest.mark.asyncio
async def test_server_exposes_18_tools_and_2_resources() -> None:
    server = create_mcp_server(_dev_settings())
    tools = await server.list_tools()
    resources = await server.list_resources()
    templates = await server.list_resource_templates()

    names = {t.name for t in tools}
    assert len(tools) == 18
    assert "search_minor_purchase_orders" in names
    assert "get_approval_progress" in names
    assert all(t.annotations is not None and t.annotations.read_only_hint is True for t in tools)
    assert len(resources) == 1
    assert str(resources[0].uri) == "supplychain://schema/domains"
    assert len(templates) == 1
    assert templates[0].uri_template == "supplychain://dict/{dict_type}"


@pytest.mark.asyncio
@respx.mock
async def test_calibrated_query_params_sent_upstream() -> None:
    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "user": {"userName": "buyer_cal", "deptId": 1}, "roles": []},
        )
    )
    ing_route = respx.get(url__startswith=f"{BASE_URL}/report/ingredients/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0})
    )
    sup_route = respx.get(url__startswith=f"{BASE_URL}/supplier/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0})
    )
    plan_route = respx.get(url__startswith=f"{BASE_URL}/commodity/purchasePlan/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0})
    )
    minor_route = respx.get(
        url__startswith=f"{BASE_URL}/commodity/offerPrice/offerPriceOrder/list"
    ).mock(return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0}))
    flow_route = respx.get(url__startswith=f"{BASE_URL}/commodity/flow/query").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": []})
    )
    deliv_route = respx.get(url__startswith=f"{BASE_URL}/delivery/plan/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0})
    )
    stat_route = respx.get(
        url__startswith=f"{BASE_URL}/commodity/purchaseStatistics/ingredientPurchase"
    ).mock(return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0}))
    sum_route = respx.get(
        url__startswith=f"{BASE_URL}/report/form/purchase/getSummarizingList"
    ).mock(return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0}))

    server = create_mcp_server(_dev_settings())

    await server.call_tool("list_ingredients", {"keyword": "土豆", "code": "IG01"})
    ing_url = str(ing_route.calls[0].request.url)
    assert "name=" in ing_url and "ingredientName=" not in ing_url and "code=IG01" in ing_url

    await server.call_tool("list_suppliers", {"keyword": "农副", "code": "SP01"})
    sup_url = str(sup_route.calls[0].request.url)
    assert "name=" in sup_url and "supplierName=" not in sup_url and "code=SP01" in sup_url

    await server.call_tool("search_purchase_plans", {"doc_name": "周计划", "is_in_plan": "1"})
    plan_url = str(plan_route.calls[0].request.url)
    assert "docName=" in plan_url and "isInPlan=1" in plan_url and "orderByColumn=createTime" in plan_url

    await server.call_tool("search_minor_purchase_orders", {"supplier_name": "鑫源", "check_status": "1"})
    minor_url = str(minor_route.calls[0].request.url)
    assert "supplierName=" in minor_url and "checkStatus=1" in minor_url

    await server.call_tool("get_approval_progress", {"mode": "flow", "business_id": "B001"})
    assert "businessId=B001" in str(flow_route.calls[0].request.url)

    await server.call_tool(
        "search_delivery_plans", {"begin_date": "2026-12-01", "end_date": "2026-12-29", "code": "DP1"}
    )
    deliv_url = str(deliv_route.calls[0].request.url)
    assert "startDate=2026-12-01" in deliv_url and "endDate=2026-12-29" in deliv_url and "code=DP1" in deliv_url

    await server.call_tool(
        "query_purchase_statistics",
        {"dimension": "ingredient", "begin_date": "2026-12-01", "end_date": "2026-12-29", "top_limit": "20"},
    )
    stat_url = str(stat_route.calls[0].request.url)
    assert "deliveryStartDate=2026-12-01" in stat_url
    assert "deliveryEndDate=2026-12-29" in stat_url
    assert "topLimit=20" in stat_url

    await server.call_tool(
        "query_purchase_sale_summary", {"report_type": "purchase_summary", "search_date": "2026-12"}
    )
    assert "searchDate=2026-12" in str(sum_route.calls[0].request.url)


@pytest.mark.asyncio
@respx.mock
async def test_tool_contract_auth_cache_and_audit(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="mcp_sc.audit")

    get_info_route = respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "user": {"userName": "buyer_01", "deptId": 101},
                "roles": ["buyer"],
                "permissions": ["commodity:purchaseOrder:list"],
            },
        )
    )
    po_route = respx.get(url__startswith=f"{BASE_URL}/commodity/purchaseOrder/list").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "rows": [
                    {
                        "id": 1001,
                        "orderNo": "PO2026122901",
                        "purchasePrice": 28.5,
                        "supplierPhone": "13800138000",
                        "searchValue": "ignore",
                    }
                ],
                "total": 1,
            },
        )
    )
    po_detail_route = respx.get(f"{BASE_URL}/commodity/purchaseOrder/1001").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "data": {"id": 1001, "orderNo": "PO2026122901"}},
        )
    )
    po_items_route = respx.get(
        url__startswith=f"{BASE_URL}/commodity/purchaseOrderItems/listByOrderIds"
    ).mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "data": [{"ingredientName": "大米", "thePurchasePrice": 3.5}]},
        )
    )
    dict_route = respx.get(f"{BASE_URL}/system/dict/data/type/supplier_check_status").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "data": [{"dictValue": "0", "dictLabel": "待审核"}],
            },
        )
    )

    server = create_mcp_server(_dev_settings())

    res = await server.call_tool(
        "search_purchase_orders",
        {"begin_date": "2026-12-01", "end_date": "2026-12-29", "page_size": 10},
    )
    assert po_route.called
    assert "params%5BbeginTime%5D=2026-12-01" in str(po_route.calls[0].request.url)
    payload = res.structured_content
    assert payload is not None
    assert payload["ok"] is True
    assert payload["items"][0]["purchasePrice"] == "***"
    assert payload["items"][0]["supplierPhone"] == "138****8000"
    assert "searchValue" not in payload["items"][0]

    # 第二次调用应命中 /getInfo SHA-256 哈希缓存
    detail_res = await server.call_tool("get_purchase_order_detail", {"order_id": "1001"})
    assert po_detail_route.called and po_items_route.called
    assert detail_res.structured_content["data"]["items"][0]["thePurchasePrice"] == "***"
    assert get_info_route.call_count == 1

    # Resource 读取
    dict_contents = await server.read_resource("supplychain://dict/supplier_check_status")
    assert dict_route.called
    dict_payload = json.loads(dict_contents[0].content)
    assert dict_payload["ok"] is True
    assert dict_payload["data"][0]["dictLabel"] == "待审核"

    # 审计日志不得包含明文 Token
    audit_text = "\n".join(r.getMessage() for r in caplog.records if r.name == "mcp_sc.audit")
    assert "search_purchase_orders" in audit_text
    assert SECRET_TOKEN not in audit_text


@pytest.mark.asyncio
@respx.mock
async def test_error_mapping_and_401_cache_eviction() -> None:
    get_info_route = respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "user": {"userName": "buyer_02", "deptId": 102}, "roles": []},
        )
    )
    warn_route = respx.get(url__startswith=f"{BASE_URL}/store-warn/findByPage").mock(
        side_effect=[
            httpx.Response(200, json={"code": 601, "msg": "日期范围无效"}),
            httpx.Response(200, json={"code": 401, "msg": "token expired"}),
            httpx.Response(403, json={"code": 403, "msg": "forbidden"}),
        ]
    )
    stats_route = respx.get(
        url__startswith=f"{BASE_URL}/commodity/purchaseStatistics/ingredientPurchase"
    ).mock(return_value=httpx.Response(200, json={"code": 500, "msg": "sql error"}))

    server = create_mcp_server(_dev_settings())

    r601 = await server.call_tool("list_inventory_warnings", {})
    assert r601.structured_content["ok"] is False
    assert r601.structured_content["error"]["code"] == "BUSINESS_WARNING"
    assert r601.structured_content["error"]["retryable"] is False

    # 401 应逐出缓存
    r401 = await server.call_tool("list_inventory_warnings", {})
    assert r401.structured_content["error"]["code"] == "AUTH_EXPIRED"

    r403 = await server.call_tool("list_inventory_warnings", {})
    assert r403.structured_content["error"]["code"] == "FORBIDDEN"
    assert get_info_route.call_count == 2
    assert warn_route.call_count == 3

    # 500 最多重试 1 次（总调用 2 次）
    r500 = await server.call_tool("query_purchase_statistics", {"dimension": "ingredient"})
    assert r500.structured_content["error"]["code"] == "UPSTREAM_ERROR"
    assert stats_route.call_count == 2


@pytest.mark.asyncio
async def test_passthrough_mode_requires_bearer_header() -> None:
    server = create_mcp_server(
        _dev_settings(scm_auth_mode="passthrough", scm_static_token=None)
    )
    res = await server.call_tool("list_ingredients", {})
    assert res.structured_content["ok"] is False
    assert res.structured_content["error"]["code"] == "AUTH_REQUIRED"


@pytest.mark.asyncio
@respx.mock
async def test_probe_script_generates_report_without_secret_token() -> None:
    mod = _load_probe_module()
    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200, json={"code": 200, "user": {"userName": "probe_user", "deptId": 10}}
        )
    )
    respx.get(url__startswith=f"{BASE_URL}/report/ingredients/list").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "rows": [{"id": 1, "name": "白菜", "supplierPhone": "13800138000"}],
                "total": 1,
            },
        )
    )
    targets = (
        mod.ProbeTarget("auth:getInfo", "/getInfo", {}),
        mod.ProbeTarget("list_ingredients", "/report/ingredients/list", {"pageNum": 1, "pageSize": 1}),
        mod.ProbeTarget("blocked_delete", "/in-store/delete/1", {}),
    )
    results = await mod.probe_targets(BASE_URL, SECRET_TOKEN, targets=targets)
    assert [r.status for r in results] == ["OK", "OK", "BLOCKED"]
    report = mod.render_markdown_report(BASE_URL, results)
    assert "Step 0" in report
    assert "2 / 3" in report
    assert SECRET_TOKEN not in report


def test_settings_strips_bearer_prefix() -> None:
    cfg = _dev_settings(scm_static_token=f"  Bearer {SECRET_TOKEN}  ")
    assert cfg.scm_static_token == SECRET_TOKEN


def test_probe_normalize_token_and_default_targets_with_dates() -> None:
    mod = _load_probe_module()
    assert mod.normalize_token(f"  bearer {SECRET_TOKEN}  ") == SECRET_TOKEN
    by_name = {t.name: t for t in mod.DEFAULT_TARGETS}
    assert "startDate" in by_name["search_check_orders"].params
    assert "endDate" in by_name["search_check_orders"].params
    assert "startDate" in by_name["search_store_in_records"].params
    assert "deliveryStartDate" in by_name["query_purchase_statistics(ingredient)"].params
    assert "searchDate" in by_name["query_purchase_sale_summary(purchase)"].params


@pytest.mark.asyncio
@respx.mock
async def test_real_backend_contract_fixes() -> None:
    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "user": {"userName": "real_fix_user", "deptId": 10}, "roles": []},
        )
    )
    # 1. /report/form/purchase/getDeptSearchList 返回 data: {deptIdList, deptList}
    respx.get(f"{BASE_URL}/report/form/purchase/getDeptSearchList").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "data": {
                    "deptIdList": [101, 102],
                    "deptList": [{"deptId": 101, "deptName": "实验中学"}],
                },
            },
        )
    )
    # 2. /report/form/purchase/getSummarizingList 未传 searchDate 时自动补当月
    sum_route = respx.get(
        url__startswith=f"{BASE_URL}/report/form/purchase/getSummarizingList"
    ).mock(return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0}))
    # 3. /commodity/purchaseStatistics/ingredientPurchase 未传日期时默认近 30 天
    stat_route = respx.get(
        url__startswith=f"{BASE_URL}/commodity/purchaseStatistics/ingredientPurchase"
    ).mock(return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0}))

    server = create_mcp_server(_dev_settings())

    dept_res = (await server.call_tool("list_warehouses_and_depts", {"kind": "dept"})).structured_content
    assert dept_res["ok"] is True
    assert dept_res["data"]["depts"] == [{"deptId": 101, "deptName": "实验中学"}]

    sum_res = (
        await server.call_tool("query_purchase_sale_summary", {"report_type": "purchase_summary"})
    ).structured_content
    assert sum_res["ok"] is True
    assert "searchDate=" in str(sum_route.calls[0].request.url)
    assert len(sum_res["meta"]["applied_search_date"]) == 7

    sum_begin_res = (
        await server.call_tool(
            "query_purchase_sale_summary",
            {"report_type": "purchase_summary", "begin_date": "2026-11-15"},
        )
    ).structured_content
    assert sum_begin_res["meta"]["applied_search_date"] == "2026-11"
    assert "searchDate=2026-11" in str(sum_route.calls[1].request.url)

    stat_res = (
        await server.call_tool("query_purchase_statistics", {"dimension": "ingredient"})
    ).structured_content
    assert stat_res["ok"] is True
    stat_url = str(stat_route.calls[0].request.url)
    assert "deliveryStartDate=" in stat_url and "deliveryEndDate=" in stat_url
    assert "applied_default_date_range" in stat_res["meta"]


@pytest.mark.asyncio
@respx.mock
async def test_probe_retries_once_on_timeout() -> None:
    mod = _load_probe_module()
    route = respx.get(f"{BASE_URL}/getInfo").mock(
        side_effect=[
            httpx.ReadTimeout("slow"),
            httpx.Response(200, json={"code": 200, "user": {"userName": "retry_ok"}}),
        ]
    )
    targets = (mod.ProbeTarget("auth:getInfo", "/getInfo", {}),)
    results = await mod.probe_targets(BASE_URL, f"Bearer {SECRET_TOKEN}", targets=targets, retries=1)
    assert route.call_count == 2
    assert results[0].status == "OK"


@pytest.mark.asyncio
@respx.mock
async def test_purchase_statistics_nested_page_summary_and_supplier_delivery_summary() -> None:
    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "user": {"userName": "closure_user", "deptId": 10}, "roles": []},
        )
    )
    respx.get(
        url__startswith=f"{BASE_URL}/commodity/purchaseStatistics/ingredientPurchase"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "data": {
                    "page": {
                        "records": [
                            {"ingredientName": "土豆", "purchaseAmount": 500, "avgPrice": 2.5}
                        ],
                        "total": 12,
                    },
                    "summary": {"purchaseTotalAmount": 8800, "orderCount": 4},
                },
            },
        )
    )
    respx.get(url__startswith=f"{BASE_URL}/supplier/delivery/plan/list").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "rows": [{"code": "DP-S1", "thePurchaseRealAmount": 320}],
                "total": 1,
                "totalAmount": 360,
                "thePurchaseRealAmount": 320,
            },
        )
    )

    server = create_mcp_server(_dev_settings())

    stat_res = (
        await server.call_tool("query_purchase_statistics", {"dimension": "ingredient"})
    ).structured_content
    assert stat_res["ok"] is True
    assert stat_res["total"] == 12
    assert stat_res["items"][0]["ingredientName"] == "土豆"
    assert stat_res["items"][0]["purchaseAmount"] == "***"
    assert stat_res["items"][0]["avgPrice"] == "***"
    assert stat_res["summary"]["purchaseTotalAmount"] == "***"
    assert stat_res["summary"]["orderCount"] == 4

    deliv_res = (
        await server.call_tool("search_delivery_plans", {"view": "supplier"})
    ).structured_content
    assert deliv_res["ok"] is True
    assert deliv_res["items"][0]["thePurchaseRealAmount"] == "***"
    assert deliv_res["summary"]["totalAmount"] == 360
    assert deliv_res["summary"]["thePurchaseRealAmount"] == "***"


@pytest.mark.asyncio
@respx.mock
async def test_in_out_default_7d_and_optional_totals() -> None:
    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={"code": 200, "user": {"userName": "perf_user", "deptId": 10}, "roles": []},
        )
    )
    out_route = respx.get(url__startswith=f"{BASE_URL}/out-store/findByPage").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0})
    )
    out_total_route = respx.get(url__startswith=f"{BASE_URL}/out-store/findTotalAmount").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"totalAmount": 100}})
    )
    check_route = respx.get(url__startswith=f"{BASE_URL}/check/order/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [], "total": 0})
    )
    check_total_route = respx.get(url__startswith=f"{BASE_URL}/check/order/total").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"totalCount": 5}})
    )

    server = create_mcp_server(_dev_settings())

    # 出库未传日期：默认补近 7 天且默认不调 findTotalAmount
    out_res = (
        await server.call_tool("search_store_in_out_records", {"direction": "out"})
    ).structured_content
    assert out_res["ok"] is True
    out_url = str(out_route.calls[0].request.url)
    assert "startDate=" in out_url and "endDate=" in out_url
    assert "applied_default_date_range" in out_res["meta"]
    assert out_total_route.call_count == 0
    assert "summary" not in out_res

    # 验收单默认不调 /check/order/total，显式 include_total=True 时才调用
    chk_default = (await server.call_tool("search_check_orders", {})).structured_content
    assert chk_default["ok"] is True
    assert check_route.call_count == 1
    assert check_total_route.call_count == 0
    assert "summary" not in chk_default

    chk_with_total = (
        await server.call_tool("search_check_orders", {"include_total": True})
    ).structured_content
    assert chk_with_total["ok"] is True
    assert check_total_route.call_count == 1
    assert chk_with_total["summary"]["totalCount"] == 5
