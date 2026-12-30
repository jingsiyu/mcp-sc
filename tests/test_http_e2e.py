from __future__ import annotations

import json
import logging

import httpx
import pytest
import respx
from starlette.testclient import TestClient

from mcp_sc.config import Settings
from mcp_sc.server import create_http_app, create_mcp_server

BASE_URL = "https://mock-scm.local/prod-api"
TOKEN_A = "token-user-a-secret-999"
TOKEN_B = "token-user-b-secret-888"


def _http_settings(**overrides: object) -> Settings:
    data: dict[str, object] = {
        "scm_env": "dev",
        "scm_base_url": BASE_URL,
        "scm_auth_mode": "passthrough",
        "scm_auth_cache_ttl": 60.0,
        "scm_hot_cache_ttl": 30.0,
        "mcp_stateless_http": True,
        "mcp_json_response": True,
    }
    data.update(overrides)
    return Settings(**data)  # type: ignore[arg-type]


def _rpc(
    client: TestClient,
    method: str,
    params: dict | None = None,
    *,
    token: str | None = None,
    agent_id: str | None = None,
) -> dict:
    headers = {"Accept": "application/json, text/event-stream"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if agent_id is not None:
        headers["X-Agent-Id"] = agent_id
    body: dict = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    resp = client.post("/mcp", headers=headers, json=body)
    assert resp.status_code == 200, f"HTTP {resp.status_code}: {resp.text}"
    return resp.json()


def _extract_tool_payload(rpc_resp: dict) -> dict:
    result = rpc_resp["result"]
    if "structuredContent" in result and result["structuredContent"] is not None:
        return result["structuredContent"]
    return json.loads(result["content"][0]["text"])


@respx.mock
def test_http_health_tools_prompts_and_auth_passthrough(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="mcp_sc.audit")

    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200,
            json={
                "code": 200,
                "user": {"userName": "alice", "deptId": 10},
                "roles": ["buyer"],
                "permissions": [],
            },
        )
    )
    store_route = respx.get(f"{BASE_URL}/store/allStoreList").mock(
        return_value=httpx.Response(
            200, json={"code": 200, "data": [{"storeId": "S1", "storeName": "华东中心仓"}]}
        )
    )
    dept_route = respx.get(f"{BASE_URL}/report/form/purchase/getDeptSearchList").mock(
        return_value=httpx.Response(
            200, json={"code": 200, "data": [{"deptId": "D1", "deptName": "实验小学"}]}
        )
    )

    app = create_http_app(_http_settings())
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        # 1. /health
        h = client.get("/health")
        assert h.status_code == 200
        hdata = h.json()
        assert hdata["status"] == "ok"
        assert isinstance(hdata["build_sha"], str) and hdata["build_sha"]
        assert hdata["scm_env"] == "dev"
        assert hdata["tool_count"] == 18
        assert hdata["prompt_count"] == 3
        assert hdata["resource_count"] == 2
        assert hdata["stateless_http"] is True

        # 2. tools/list & prompts/list & prompts/get
        tools_resp = _rpc(client, "tools/list", token=TOKEN_A)
        assert len(tools_resp["result"]["tools"]) == 18

        prompts_resp = _rpc(client, "prompts/list", token=TOKEN_A)
        prompt_names = {p["name"] for p in prompts_resp["result"]["prompts"]}
        assert prompt_names == {
            "shortage_replenishment_analysis",
            "delayed_delivery_triage",
            "supplier_fulfillment_weekly_report",
        }

        pg = _rpc(
            client,
            "prompts/get",
            {
                "name": "shortage_replenishment_analysis",
                "arguments": {"store_keyword": "华东", "days": "10"},
            },
            token=TOKEN_A,
        )
        prompt_text = pg["result"]["messages"][0]["content"]["text"]
        assert "华东" in prompt_text and "10" in prompt_text

        # 3. tools/call 透传 Authorization + X-Agent-Id
        call_resp = _rpc(
            client,
            "tools/call",
            {"name": "list_warehouses_and_depts", "arguments": {"kind": "all"}},
            token=TOKEN_A,
            agent_id="procurement-agent",
        )
        payload = _extract_tool_payload(call_resp)
        assert payload["ok"] is True
        assert payload["data"]["warehouses"][0]["storeName"] == "华东中心仓"
        assert payload["meta"]["cache_hit"] is False
        assert store_route.called and dept_route.called

        # 4. 无 Authorization 返回 AUTH_REQUIRED
        unauth_resp = _rpc(
            client,
            "tools/call",
            {"name": "list_warehouses_and_depts", "arguments": {"kind": "warehouse"}},
        )
        unauth_payload = _extract_tool_payload(unauth_resp)
        assert unauth_payload["ok"] is False
        assert unauth_payload["error"]["code"] == "AUTH_REQUIRED"

    audit_text = "\n".join(r.getMessage() for r in caplog.records if r.name == "mcp_sc.audit")
    assert "procurement-agent" in audit_text
    assert TOKEN_A not in audit_text


@respx.mock
def test_http_allowed_hosts_for_reverse_proxy() -> None:
    app = create_http_app(_http_settings(mcp_allowed_hosts="scm-mcp.internal:8000,127.0.0.1:8000"))
    with TestClient(app, base_url="http://scm-mcp.internal:8000") as client:
        resp = _rpc(client, "tools/list", token=TOKEN_A)
        assert len(resp["result"]["tools"]) == 18


@respx.mock
def test_hot_cache_user_isolation_and_401_eviction() -> None:
    def _info_handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") == f"Bearer {TOKEN_A}":
            return httpx.Response(200, json={"code": 200, "user": {"userName": "userA", "deptId": 1}})
        return httpx.Response(200, json={"code": 200, "user": {"userName": "userB", "deptId": 2}})

    respx.get(f"{BASE_URL}/getInfo").mock(side_effect=_info_handler)

    def _store_handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("Authorization") == f"Bearer {TOKEN_A}":
            return httpx.Response(200, json={"code": 200, "data": [{"storeName": "A专属仓"}]})
        return httpx.Response(200, json={"code": 200, "data": [{"storeName": "B专属仓"}]})

    store_route = respx.get(f"{BASE_URL}/store/allStoreList").mock(side_effect=_store_handler)
    warn_route = respx.get(url__startswith=f"{BASE_URL}/store-warn/findByPage").mock(
        return_value=httpx.Response(200, json={"code": 401, "msg": "expired"})
    )

    app = create_http_app(_http_settings())
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        # User A 第一次查询未命中，第二次命中缓存
        a1 = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "list_warehouses_and_depts", "arguments": {"kind": "warehouse"}}, token=TOKEN_A)
        )
        a2 = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "list_warehouses_and_depts", "arguments": {"kind": "warehouse"}}, token=TOKEN_A)
        )
        assert a1["data"]["warehouses"][0]["storeName"] == "A专属仓"
        assert a1["meta"]["cache_hit"] is False
        assert a2["meta"]["cache_hit"] is True
        assert store_route.call_count == 1

        # User B 不能串到 User A 的缓存
        b1 = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "list_warehouses_and_depts", "arguments": {"kind": "warehouse"}}, token=TOKEN_B)
        )
        assert b1["data"]["warehouses"][0]["storeName"] == "B专属仓"
        assert b1["meta"]["cache_hit"] is False
        assert store_route.call_count == 2

        # User A 遇到 401 后，其缓存必须被同步逐出
        err_a = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "list_inventory_warnings", "arguments": {}}, token=TOKEN_A)
        )
        assert err_a["error"]["code"] == "AUTH_EXPIRED"
        assert warn_route.called

        a3 = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "list_warehouses_and_depts", "arguments": {"kind": "warehouse"}}, token=TOKEN_A)
        )
        assert a3["meta"]["cache_hit"] is False
        assert store_route.call_count == 3

        # User B 缓存仍独立有效
        b2 = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "list_warehouses_and_depts", "arguments": {"kind": "warehouse"}}, token=TOKEN_B)
        )
        assert b2["meta"]["cache_hit"] is True
        assert store_route.call_count == 3


@respx.mock
def test_permission_enforcement_on_detail_tool() -> None:
    def _info_handler(request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("Authorization")
        if auth == f"Bearer {TOKEN_A}":
            perms: list[str] = []
        elif auth == f"Bearer {TOKEN_B}":
            perms = ["commodity:accept:detail"]
        else:
            perms = ["*:*:*"]
        return httpx.Response(
            200,
            json={"code": 200, "user": {"userName": "perm_user", "deptId": 1}, "permissions": perms},
        )

    respx.get(f"{BASE_URL}/getInfo").mock(side_effect=_info_handler)
    detail_route = respx.get(f"{BASE_URL}/check/order/detail/CO-1").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"id": "CO-1", "status": "1"}})
    )

    app = create_http_app(_http_settings(scm_enforce_permissions=True))
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        denied = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "get_check_order_detail", "arguments": {"check_order_id": "CO-1"}}, token=TOKEN_A)
        )
        assert denied["ok"] is False
        assert denied["error"]["code"] == "FORBIDDEN"
        assert detail_route.call_count == 0

        allowed = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "get_check_order_detail", "arguments": {"check_order_id": "CO-1"}}, token=TOKEN_B)
        )
        assert allowed["ok"] is True
        assert allowed["data"]["id"] == "CO-1"

        wildcard = _extract_tool_payload(
            _rpc(client, "tools/call", {"name": "get_check_order_detail", "arguments": {"check_order_id": "CO-1"}}, token="admin-tok")
        )
        assert wildcard["ok"] is True


@pytest.mark.asyncio
@respx.mock
async def test_three_golden_business_workflows() -> None:
    respx.get(f"{BASE_URL}/getInfo").mock(
        return_value=httpx.Response(
            200, json={"code": 200, "user": {"userName": "ops_user", "deptId": 100}, "permissions": ["*:*:*"]}
        )
    )
    respx.get(f"{BASE_URL}/store/allStoreList").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": [{"storeId": "W1", "storeName": "主仓"}]})
    )
    respx.get(f"{BASE_URL}/report/form/purchase/getDeptSearchList").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": [{"deptId": "D1", "deptName": "一中食堂"}]})
    )
    respx.get(url__startswith=f"{BASE_URL}/store-warn/findByPage").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"ingredientName": "大米", "warnNum": 50}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/store-current/findByPage").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"ingredientName": "大米", "currentNum": 12}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/out-store/findByPage").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"outCode": "OUT1", "amount": 320}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/out-store/findTotalAmount").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"totalAmount": 320}})
    )
    respx.get(url__startswith=f"{BASE_URL}/delivery/plan/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"code": "DP1", "status": "2"}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/check/order/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"id": "CO1", "diffNum": -2}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/check/order/total").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"totalCount": 1}})
    )
    respx.get(f"{BASE_URL}/check/order/detail/CO1").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"id": "CO1", "remark": "缺货2件"}})
    )
    respx.get(url__startswith=f"{BASE_URL}/supplier/list").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"id": "SP1", "name": "绿源供应商", "contactPhone": "13811112222"}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/commodity/purchaseStatistics/supplierPurchase").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"supplierName": "绿源供应商", "checkOrderNum": 8}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/settlement/findByPage").mock(
        return_value=httpx.Response(200, json={"code": 200, "rows": [{"billNo": "ST1", "status": "1"}], "total": 1})
    )
    respx.get(url__startswith=f"{BASE_URL}/settlement/detail/total").mock(
        return_value=httpx.Response(200, json={"code": 200, "data": {"count": 1}})
    )

    server = create_mcp_server(
        _http_settings(scm_auth_mode="static_token", scm_static_token=TOKEN_A)
    )

    # 黄金链路 1：缺货补货排查
    w = (await server.call_tool("list_warehouses_and_depts", {"kind": "warehouse"})).structured_content
    warn = (await server.call_tool("list_inventory_warnings", {"store_id": "W1"})).structured_content
    inv = (await server.call_tool("query_current_inventory", {"store_id": "W1"})).structured_content
    out_r = (
        await server.call_tool(
            "search_store_in_out_records",
            {"direction": "out", "store_id": "W1", "include_total_amount": True},
        )
    ).structured_content
    assert w["ok"] and warn["items"][0]["ingredientName"] == "大米" and inv["items"][0]["currentNum"] == 12 and out_r["summary"]["totalAmount"] == 320

    # 黄金链路 2：延期配送与验收差异排查
    dp = (await server.call_tool("search_delivery_plans", {"dept_id": "D1", "begin_date": "2026-12-01", "end_date": "2026-12-29"})).structured_content
    co = (await server.call_tool("search_check_orders", {"dept_id": "D1"})).structured_content
    cod = (await server.call_tool("get_check_order_detail", {"check_order_id": "CO1"})).structured_content
    assert dp["ok"] and co["ok"] and cod["data"]["remark"] == "缺货2件"

    # 黄金链路 3：供应商履约周报
    sup = (await server.call_tool("list_suppliers", {"keyword": "绿源"})).structured_content
    stat = (await server.call_tool("query_purchase_statistics", {"dimension": "supplier", "begin_date": "2026-12-22", "end_date": "2026-12-29"})).structured_content
    stl = (await server.call_tool("search_settlement_bills", {"supplier_id": "SP1"})).structured_content
    assert sup["items"][0]["contactPhone"] == "138****2222" and stat["items"][0]["checkOrderNum"] == 8 and stl["items"][0]["billNo"] == "ST1"
