"""RuoYi 参数编码复刻与日期/分页规范化工具。

对应前端 src/utils/ruoyi.js:269 的 tansParams 实现。
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote

CST = timezone(timedelta(hours=8))

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_YEAR_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_PATH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}$")


class ParamValidationError(ValueError):
    """Tool 入参格式校验失败。"""


def tans_params(params: Mapping[str, Any] | None) -> str:
    """将 dict 序列化为 RuoYi 风格 query string。

    - 忽略 None 与空字符串 ""。
    - 对嵌套 dict 展开为 key[subKey]=value。
    - 对 list/tuple 展开为重复的 key=item。
    """
    if not params:
        return ""
    parts: list[str] = []
    for prop_name, value in params.items():
        if value is None or value == "":
            continue
        if isinstance(value, Mapping):
            for sub_key, sub_value in value.items():
                if sub_value is None or sub_value == "":
                    continue
                encoded_key = quote(f"{prop_name}[{sub_key}]", safe="")
                encoded_val = quote(str(sub_value), safe="")
                parts.append(f"{encoded_key}={encoded_val}")
        elif isinstance(value, (list, tuple)):
            encoded_key = quote(str(prop_name), safe="")
            for item in value:
                if item is None or item == "":
                    continue
                parts.append(f"{encoded_key}={quote(str(item), safe='')}")
        else:
            encoded_key = quote(str(prop_name), safe="")
            encoded_val = quote(str(value), safe="")
            parts.append(f"{encoded_key}={encoded_val}")
    return "&".join(parts)


def validate_path_segment(value: str, field_name: str = "id") -> str:
    """严格校验动态 URL 路径段，严禁路径穿越或分隔符注入。"""
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not _PATH_SEGMENT_RE.match(cleaned):
        raise ParamValidationError(
            f"{field_name} 包含非法字符，仅允许字母、数字及 _ . : -"
        )
    return cleaned


def validate_date_str(value: str, field_name: str = "date") -> str:
    """严格校验 YYYY-MM-DD 格式及真实日历日期。"""
    cleaned = value.strip()
    if not _DATE_RE.match(cleaned):
        raise ParamValidationError(f"{field_name} 必须为 YYYY-MM-DD 格式，当前值无效")
    try:
        date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ParamValidationError(f"{field_name} 不是有效的日历日期") from exc
    return cleaned


def validate_year_month_or_date(value: str, field_name: str = "search_date") -> str:
    """严格校验 YYYY-MM 或 YYYY-MM-DD 格式。"""
    cleaned = value.strip()
    if _YEAR_MONTH_RE.match(cleaned):
        return cleaned
    if _DATE_RE.match(cleaned):
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ParamValidationError(f"{field_name} 不是有效的日历日期") from exc
        return cleaned
    raise ParamValidationError(f"{field_name} 必须为 YYYY-MM 或 YYYY-MM-DD 格式，当前值无效")


def apply_date_range(
    params: dict[str, Any],
    begin_date: str | None,
    end_date: str | None,
    mode: Literal["params", "start_end", "delivery_start_end"] = "params",
) -> dict[str, Any]:
    """按 RuoYi 三种常见写法写入日期范围参数。"""
    validated_begin = validate_date_str(begin_date, "begin_date") if begin_date else None
    validated_end = validate_date_str(end_date, "end_date") if end_date else None

    if validated_begin and validated_end and validated_begin > validated_end:
        raise ParamValidationError("begin_date 不能晚于 end_date")

    if not validated_begin and not validated_end:
        return params

    if mode == "params":
        nested = dict(params.get("params") or {})
        if validated_begin:
            nested["beginTime"] = validated_begin
        if validated_end:
            nested["endTime"] = validated_end
        params["params"] = nested
    elif mode == "start_end":
        if validated_begin:
            params["startDate"] = validated_begin
        if validated_end:
            params["endDate"] = validated_end
    elif mode == "delivery_start_end":
        if validated_begin:
            params["deliveryStartDate"] = validated_begin
        if validated_end:
            params["deliveryEndDate"] = validated_end
    else:
        raise ValueError(f"不支持的日期范围模式: {mode}")
    return params


def normalize_pagination(
    page_num: int | None,
    page_size: int | None,
    default_size: int = 10,
    max_size: int = 50,
) -> tuple[int, int]:
    """规范化分页参数，强制 page_num >= 1 且 1 <= page_size <= max_size。"""
    p_num = 1 if page_num is None else max(1, int(page_num))
    raw_size = default_size if page_size is None else int(page_size)
    p_size = min(max(1, raw_size), max_size)
    return p_num, p_size
