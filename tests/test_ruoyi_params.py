from __future__ import annotations

import pytest

from mcp_sc.client.ruoyi_params import (
    ParamValidationError,
    apply_date_range,
    normalize_pagination,
    tans_params,
    validate_date_str,
    validate_path_segment,
    validate_year_month_or_date,
)


def test_tans_params_nested_and_skip_empty() -> None:
    params = {
        "pageNum": 1,
        "pageSize": 10,
        "empty": "",
        "missing": None,
        "orderNo": "PO 001",
        "params": {
            "beginTime": "2026-12-01",
            "endTime": "2026-12-29",
            "blank": "",
            "noneVal": None,
        },
    }
    qs = tans_params(params)
    assert "pageNum=1" in qs
    assert "pageSize=10" in qs
    assert "orderNo=PO%20001" in qs
    assert "params%5BbeginTime%5D=2026-12-01" in qs
    assert "params%5BendTime%5D=2026-12-29" in qs
    assert "empty" not in qs
    assert "missing" not in qs
    assert "blank" not in qs
    assert "noneVal" not in qs


def test_tans_params_list_values() -> None:
    qs = tans_params({"ids": ["10", "20", "", None]})
    assert qs == "ids=10&ids=20"


def test_validate_date_str() -> None:
    assert validate_date_str("2026-12-29", "begin_date") == "2026-12-29"
    with pytest.raises(ParamValidationError):
        validate_date_str("2026/12/29", "begin_date")
    with pytest.raises(ParamValidationError):
        validate_date_str("2026-02-30", "begin_date")


def test_apply_date_range_modes() -> None:
    p1 = apply_date_range({}, "2026-12-01", "2026-12-29", mode="params")
    assert p1 == {"params": {"beginTime": "2026-12-01", "endTime": "2026-12-29"}}

    p2 = apply_date_range({}, "2026-12-01", "2026-12-29", mode="start_end")
    assert p2 == {"startDate": "2026-12-01", "endDate": "2026-12-29"}

    p3 = apply_date_range({}, "2026-12-01", "2026-12-29", mode="delivery_start_end")
    assert p3 == {"deliveryStartDate": "2026-12-01", "deliveryEndDate": "2026-12-29"}

    with pytest.raises(ParamValidationError):
        apply_date_range({}, "2026-12-30", "2026-12-01", mode="params")


def test_validate_year_month_or_date() -> None:
    assert validate_year_month_or_date("2026-12") == "2026-12"
    assert validate_year_month_or_date("2026-12-29") == "2026-12-29"
    with pytest.raises(ParamValidationError):
        validate_year_month_or_date("2026-13")
    with pytest.raises(ParamValidationError):
        validate_year_month_or_date("2026/12")
    with pytest.raises(ParamValidationError):
        validate_year_month_or_date("2026-02-30")


def test_normalize_pagination() -> None:
    assert normalize_pagination(0, 999, default_size=10, max_size=50) == (1, 50)
    assert normalize_pagination(None, None, default_size=10, max_size=50) == (1, 10)
    assert normalize_pagination(2, -5, default_size=10, max_size=50) == (2, 1)


def test_validate_path_segment() -> None:
    assert validate_path_segment("PO-2026_01.a:b", "order_id") == "PO-2026_01.a:b"
    for bad in ("", "  ", "../delete/1", "a/b", "a\\b", "1?x=1", "1#frag", "1%2f2", "a b", ".."):
        with pytest.raises(ParamValidationError):
            validate_path_segment(bad, "record_id")
