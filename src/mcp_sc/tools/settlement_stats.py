"""结算与统计分析域工具：3 个只读工具。"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from mcp_sc.client.ruoyi_params import (
    CST,
    apply_date_range,
    normalize_pagination,
    validate_date_str,
    validate_year_month_or_date,
)
from mcp_sc.client.sanitizer import build_list_envelope
from mcp_sc.registry import (
    RuntimeServices,
    ToolRegistry,
    ToolSpec,
    execute_read_tool,
)

DOMAIN = "settlement_stats"

_STAT_PATHS: dict[str, str] = {
    "ingredient": "/commodity/purchaseStatistics/ingredientPurchase",
    "supplier": "/commodity/purchaseStatistics/supplierPurchase",
    "dept": "/commodity/purchaseStatistics/deptPurchase",
    "daily": "/commodity/purchaseStatistics/ingredientPurchaseDay",
}

_SUMMARY_PATHS: dict[str, str] = {
    "purchase_summary": "/report/form/purchase/getSummarizingList",
    "sale_summary": "/report/form/purchase/getSellSummarizingList",
    "purchase_detail": "/report/form/purchase/getList",
}


def register_settlement_stats_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def search_settlement_bills(
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        status: Annotated[str | None, Field(description="状态码")] = None,
        page_type: Annotated[str | None, Field(description="结算页面类型")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        include_total: Annotated[bool, Field(description="是否查汇总")] = True,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/settlement/findByPage"

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if dept_id:
                params["deptId"] = dept_id.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()
            if page_type is not None and page_type != "":
                params["pageType"] = str(page_type).strip()
            apply_date_range(params, begin_date, end_date, mode="start_end")

            summary: dict[str, Any] | None = None
            if include_total:
                total_params = {k: v for k, v in params.items() if k not in ("pageNum", "pageSize")}
                body, t_body = await asyncio.gather(
                    services.client.get_json(
                        path, token, params=params, timeout_tier="list", trace_id=trace_id
                    ),
                    services.client.get_json(
                        "/settlement/detail/total",
                        token,
                        params=total_params,
                        timeout_tier="list",
                        trace_id=trace_id,
                    ),
                )
                if isinstance(t_body.get("data"), dict):
                    summary = t_body["data"]
            else:
                body = await services.client.get_json(
                    path, token, params=params, timeout_tier="list", trace_id=trace_id
                )

            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                summary=summary,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={"settlement_scope": "check_order_reconciliation"},
            )

        return await execute_read_tool(
            services,
            tool_name="search_settlement_bills",
            primary_path=path,
            params={
                "dept_id": dept_id,
                "supplier_id": supplier_id,
                "status": status,
                "page_type": page_type,
                "begin_date": begin_date,
                "end_date": end_date,
                "include_total": include_total,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def query_purchase_statistics(
        dimension: Annotated[
            Literal["ingredient", "supplier", "dept", "daily"],
            Field(description="ingredient/supplier/dept/daily"),
        ] = "ingredient",
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        ingredient_name: Annotated[str | None, Field(description="食材名称")] = None,
        top_limit: Annotated[str | None, Field(description="Top N(sys_top_limit)")] = None,
        check_order_status: Annotated[str | None, Field(description="验收状态")] = None,
        begin_date: Annotated[str | None, Field(description="配送开始日 YYYY-MM-DD(默认近30天)")] = None,
        end_date: Annotated[str | None, Field(description="配送结束日 YYYY-MM-DD(默认今天)")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = _STAT_PATHS[dimension]

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if dept_id:
                params["deptId"] = dept_id.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if ingredient_name:
                params["ingredientName"] = ingredient_name.strip()
            if top_limit is not None and top_limit != "":
                params["topLimit"] = str(top_limit).strip()
            if check_order_status is not None and check_order_status != "":
                params["checkOrderStatus"] = str(check_order_status).strip()
            applied_default_range: dict[str, str] | None = None
            eff_begin = begin_date
            eff_end = end_date
            if not eff_begin and not eff_end:
                today = datetime.now(tz=CST).date()
                eff_begin = (today - timedelta(days=30)).isoformat()
                eff_end = today.isoformat()
                applied_default_range = {"begin_date": eff_begin, "end_date": eff_end}
            apply_date_range(params, eff_begin, eff_end, mode="delivery_start_end")

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="stats", trace_id=trace_id
            )
            rows: list[Any] = []
            total: int | None = body.get("total")
            summary: dict[str, Any] | None = None

            data_obj = body.get("data")
            if isinstance(data_obj, dict):
                page_obj = data_obj.get("page")
                if isinstance(page_obj, list):
                    rows = page_obj
                elif isinstance(page_obj, dict):
                    for key in ("rows", "records", "list"):
                        if isinstance(page_obj.get(key), list):
                            rows = page_obj[key]
                            break
                    if page_obj.get("total") is not None:
                        total = page_obj.get("total")
                elif isinstance(body.get("rows"), list):
                    rows = body["rows"]
                if isinstance(data_obj.get("summary"), dict):
                    summary = data_obj["summary"]
            elif isinstance(body.get("rows"), list):
                rows = body["rows"]
            elif isinstance(data_obj, list):
                rows = data_obj

            extra_meta: dict[str, Any] = {"dimension": dimension}
            if applied_default_range is not None:
                extra_meta["applied_default_date_range"] = applied_default_range
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=total,
                summary=summary,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta=extra_meta,
            )

        return await execute_read_tool(
            services,
            tool_name="query_purchase_statistics",
            primary_path=path,
            params={
                "dimension": dimension,
                "dept_id": dept_id,
                "supplier_id": supplier_id,
                "ingredient_name": ingredient_name,
                "top_limit": top_limit,
                "check_order_status": check_order_status,
                "begin_date": begin_date,
                "end_date": end_date,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def query_purchase_sale_summary(
        report_type: Annotated[
            Literal["purchase_summary", "sale_summary", "purchase_detail"],
            Field(description="purchase_summary/sale_summary/purchase_detail"),
        ] = "purchase_summary",
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        ingredient_name: Annotated[str | None, Field(description="食材名称")] = None,
        project_name: Annotated[str | None, Field(description="项目名称")] = None,
        search_date: Annotated[str | None, Field(description="YYYY-MM或YYYY-MM-DD")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = _SUMMARY_PATHS[report_type]

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if dept_id:
                params["deptId"] = dept_id.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if ingredient_name:
                params["ingredientName"] = ingredient_name.strip()
            if project_name:
                params["projectName"] = project_name.strip()
            if search_date:
                applied_search_date = validate_year_month_or_date(search_date, "search_date")
            elif begin_date:
                applied_search_date = validate_date_str(begin_date, "begin_date")[:7]
            else:
                applied_search_date = datetime.now(tz=CST).date().strftime("%Y-%m")
            params["searchDate"] = applied_search_date
            apply_date_range(params, begin_date, end_date, mode="start_end")

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="stats", trace_id=trace_id
            )
            rows = body.get("rows")
            if not isinstance(rows, list):
                rows = body.get("data") if isinstance(body.get("data"), list) else []
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={
                    "report_type": report_type,
                    "applied_search_date": applied_search_date,
                },
            )

        return await execute_read_tool(
            services,
            tool_name="query_purchase_sale_summary",
            primary_path=path,
            params={
                "report_type": report_type,
                "dept_id": dept_id,
                "supplier_id": supplier_id,
                "ingredient_name": ingredient_name,
                "project_name": project_name,
                "search_date": search_date,
                "begin_date": begin_date,
                "end_date": end_date,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    registry.register(
        ToolSpec(
            name="search_settlement_bills",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/settlement/findByPage", "/settlement/detail/total"),
            read_only=True,
            description="查验收单维度对账/结算账单(/settlement/*)，日期 startDate/endDate。",
            handler=search_settlement_bills,
        )
    )
    registry.register(
        ToolSpec(
            name="query_purchase_statistics",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=tuple(_STAT_PATHS.values()),
            read_only=True,
            description=(
                "按食材/供应商/项目/每日聚合采购统计。"
                "未传日期默认近30天(回显于 meta.applied_default_date_range)；超时30s。"
            ),
            handler=query_purchase_statistics,
        )
    )
    registry.register(
        ToolSpec(
            name="query_purchase_sale_summary",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=tuple(_SUMMARY_PATHS.values()),
            read_only=True,
            description=(
                "查采购汇总、销售汇总或采购明细；"
                "search_date 未传时自动取 begin_date 所在月或当月(YYYY-MM)；超时30s。"
            ),
            handler=query_purchase_sale_summary,
        )
    )
