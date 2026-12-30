"""配送与验收域工具：3 个只读工具。"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from mcp_sc.client.ruoyi_params import (
    apply_date_range,
    normalize_pagination,
    validate_path_segment,
)
from mcp_sc.client.sanitizer import build_detail_envelope, build_list_envelope
from mcp_sc.registry import (
    RuntimeServices,
    ToolRegistry,
    ToolSpec,
    execute_read_tool,
)
from mcp_sc.resources.dicts import enrich_dict_labels

DOMAIN = "delivery_check"

_CHECK_ORDER_SUMMARY_EXCLUDES: tuple[str, ...] = (
    "createTime",
    "deliveryId",
    "requestId",
    "contactPerson",
    "contactPhone",
    "purchasePayStatus",
    "purchaseSettlementComleteFlag",
    "salePayStatus",
)


def register_delivery_check_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def search_delivery_plans(
        view: Annotated[
            Literal["platform", "supplier"],
            Field(description="platform平台/supplier供应商"),
        ] = "platform",
        name: Annotated[str | None, Field(description="配送单名称")] = None,
        code: Annotated[str | None, Field(description="配送单编号")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        status: Annotated[str | None, Field(description="状态码(sys_delivery_status)")] = None,
        status_list: Annotated[list[str] | None, Field(description="状态码多选")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/supplier/delivery/plan/list" if view == "supplier" else "/delivery/plan/list"

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if name:
                params["name"] = name.strip()
            if code:
                params["code"] = code.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()
            if status_list:
                params["statusList"] = [str(s).strip() for s in status_list if str(s).strip()]
            apply_date_range(params, begin_date, end_date, mode="start_end")

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            rows = await enrich_dict_labels(
                services,
                token,
                user_ctx.token_hash,
                rows,
                dict_type="sys_delivery_status",
                code_field="status",
                label_field="statusLabel",
                existing_label_fields=("statusName",),
                trace_id=trace_id,
            )
            summary: dict[str, Any] | None = None
            if view == "supplier":
                sup_summary = {
                    k: body[k]
                    for k in ("totalAmount", "thePurchaseRealAmount")
                    if body.get(k) is not None
                }
                if sup_summary:
                    summary = sup_summary
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                summary=summary,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={"view": view},
            )

        return await execute_read_tool(
            services,
            tool_name="search_delivery_plans",
            primary_path=path,
            params={
                "view": view,
                "name": name,
                "code": code,
                "dept_id": dept_id,
                "supplier_id": supplier_id,
                "status": status,
                "status_list": status_list,
                "begin_date": begin_date,
                "end_date": end_date,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def search_check_orders(
        name: Annotated[str | None, Field(description="验收单名称")] = None,
        code: Annotated[str | None, Field(description="验收单编号")] = None,
        ingredient_name: Annotated[str | None, Field(description="食材名称")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        status: Annotated[str | None, Field(description="验收状态码")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        include_total: Annotated[bool, Field(description="是否查汇总")] = False,
        detail_level: Annotated[
            Literal["summary", "full"], Field(description="summary摘要/full全字段")
        ] = "summary",
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/check/order/list"

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if name:
                params["name"] = name.strip()
            if code:
                params["code"] = code.strip()
            if ingredient_name:
                params["ingredientName"] = ingredient_name.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()
            apply_date_range(params, begin_date, end_date, mode="start_end")

            summary: dict[str, Any] | None = None
            if include_total:
                total_params = {k: v for k, v in params.items() if k not in ("pageNum", "pageSize")}
                body, t_body = await asyncio.gather(
                    services.client.get_json(
                        path, token, params=params, timeout_tier="list", trace_id=trace_id
                    ),
                    services.client.get_json(
                        "/check/order/total",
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
            exclude_fields = (
                _CHECK_ORDER_SUMMARY_EXCLUDES if detail_level == "summary" else None
            )
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                summary=summary,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                exclude_fields=exclude_fields,
                extra_meta={"detail_level": detail_level},
            )

        return await execute_read_tool(
            services,
            tool_name="search_check_orders",
            primary_path=path,
            params={
                "name": name,
                "code": code,
                "ingredient_name": ingredient_name,
                "dept_id": dept_id,
                "supplier_id": supplier_id,
                "status": status,
                "begin_date": begin_date,
                "end_date": end_date,
                "include_total": include_total,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def get_check_order_detail(
        check_order_id: Annotated[str, Field(description="验收单ID")],
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            cid = validate_path_segment(check_order_id, "check_order_id")
            path = f"/check/order/detail/{cid}"
            body = await services.client.get_json(
                path, token, timeout_tier="detail", trace_id=trace_id
            )
            return build_detail_envelope(
                body.get("data"),
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
            )

        return await execute_read_tool(
            services,
            tool_name="get_check_order_detail",
            primary_path="/check/order/detail",
            params={"check_order_id": check_order_id},
            ctx=ctx,
            action=_run,
            required_permissions=("commodity:accept:detail",),
        )

    registry.register(
        ToolSpec(
            name="search_delivery_plans",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/delivery/plan/list", "/supplier/delivery/plan/list"),
            read_only=True,
            description="查配送计划与状态(sys_delivery_status)，支持平台/供应商视角，日期 startDate/endDate。",
            handler=search_delivery_plans,
        )
    )
    registry.register(
        ToolSpec(
            name="search_check_orders",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/check/order/list", "/check/order/total"),
            read_only=True,
            description="查验收单列表与审核状态，include_total 默认关；明细请调 get_check_order_detail。",
            handler=search_check_orders,
        )
    )
    registry.register(
        ToolSpec(
            name="get_check_order_detail",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/check/order/detail",),
            read_only=True,
            required_permissions=("commodity:accept:detail",),
            description="查验收单明细、实收数量、差异与审核备注，仅只读。",
            handler=get_check_order_detail,
        )
    )
