from __future__ import annotations

import json

from mcp_sc.client.sanitizer import (
    DATA_TRUST_NOTICE,
    build_detail_envelope,
    build_error_envelope,
    build_list_envelope,
    sanitize_value,
)


def test_sanitize_strips_system_fields_and_masks_sensitive() -> None:
    raw = {
        "orderNo": "PO20261229001",
        "searchValue": "internal",
        "createBy": "admin",
        "updateBy": "ops",
        "updateTime": "2026-12-29 10:00:00",
        "params": {},
        "delFlag": "0",
        "thePurchasePrice": 12.5,
        "purchasePrice": "13.00",
        "purchaseAmount": 1200.5,
        "thePurchaseAmount": 1100.0,
        "taxPurchaseAmount": 1250.0,
        "taxAmount": 100.5,
        "theAmount": 1050.0,
        "thePurchaseRealAmount": 980.0,
        "purchaseTotalAmount": 1500.0,
        "avgPrice": 12.3,
        "supplierPhone": "13812345678",
        "userPhonenumber": "13700001111",
        "remark": "联系人电话 13987654321 请注意送货",
        "ingredientImage": "data:image/png;base64,AAAA",
    }
    cleaned = sanitize_value(raw, mask_price=True, mask_phone=True)
    for key in ("searchValue", "createBy", "updateBy", "updateTime", "params", "delFlag"):
        assert key not in cleaned
    assert cleaned["orderNo"] == "PO20261229001"
    for pkey in (
        "thePurchasePrice",
        "purchasePrice",
        "purchaseAmount",
        "thePurchaseAmount",
        "taxPurchaseAmount",
        "taxAmount",
        "theAmount",
        "thePurchaseRealAmount",
        "purchaseTotalAmount",
        "avgPrice",
    ):
        assert cleaned[pkey] == "***"
    assert cleaned["supplierPhone"] == "138****5678"
    assert cleaned["userPhonenumber"] == "137****1111"
    assert "139****4321" in cleaned["remark"]
    assert cleaned["ingredientImage"] is True


def test_sanitize_allows_price_when_mask_disabled() -> None:
    raw = {"purchasePrice": 18.8, "contactPhone": "13812345678"}
    cleaned = sanitize_value(raw, mask_price=False, mask_phone=True)
    assert cleaned["purchasePrice"] == 18.8
    assert cleaned["contactPhone"] == "138****5678"


def test_list_envelope_truncates_over_byte_limit() -> None:
    items = [{"id": i, "name": "食材" + ("A" * 200)} for i in range(60)]
    env = build_list_envelope(
        items,
        page=1,
        page_size=50,
        total=60,
        max_response_bytes=4096,
    )
    raw_bytes = len(json.dumps(env, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    assert env["ok"] is True
    assert raw_bytes <= 4096
    assert len(env["items"]) < 60
    assert env["has_more"] is True
    assert env["meta"]["truncated"] is True
    assert env["meta"]["data_trust_notice"] == DATA_TRUST_NOTICE


def test_detail_and_error_envelopes() -> None:
    detail = build_detail_envelope({"id": "1", "costPrice": 99})
    assert detail["ok"] is True
    assert detail["data"]["costPrice"] == "***"
    assert detail["meta"]["data_trust_notice"] == DATA_TRUST_NOTICE

    err = build_error_envelope("AUTH_EXPIRED", "过期", retryable=False, hint="刷新")
    assert err["ok"] is False
    assert err["data"] is None
    assert err["error"]["code"] == "AUTH_EXPIRED"
    assert err["error"]["retryable"] is False


def test_sanitize_strips_create_time2_masks_amount_and_truncates_text() -> None:
    raw = {
        "createTime": "2026-12-29 10:00:00",
        "createTime2": "2026-12-29",
        "amount": 256.8,
        "saleDeptName": "部" * 350,
    }
    cleaned = sanitize_value(raw, mask_price=True, mask_phone=True)
    assert cleaned["createTime"] == "2026-12-29 10:00:00"
    assert "createTime2" not in cleaned
    assert cleaned["amount"] == "***"
    assert cleaned["saleDeptName"].endswith("...[truncated]")
    assert len(cleaned["saleDeptName"]) < 350


def test_list_envelope_exclude_fields_only_applies_to_top_level_items() -> None:
    items = [
        {
            "id": 1,
            "name": "土豆",
            "mnemonicCode": "TD",
            "createTime": "2026-12-29",
            "nested": {"mnemonicCode": "KEEP_ME", "label": "ok"},
        }
    ]
    env = build_list_envelope(
        items,
        page=1,
        page_size=10,
        total=1,
        exclude_fields=("mnemonicCode", "createTime"),
    )
    row = env["items"][0]
    assert row["id"] == 1 and row["name"] == "土豆"
    assert "mnemonicCode" not in row
    assert "createTime" not in row
    assert row["nested"]["mnemonicCode"] == "KEEP_ME"
