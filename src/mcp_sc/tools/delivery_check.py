"""配送与验收域工具：3 个只读工具。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from mcp_sc.client.ruoyi_params import apply_date_range, normalize_pagination
from mcp_sc.client.sanitizer import build_detail_envelope, build_list_envelope
from mcp_sc.registry import (
    UNTRUSTED_DATA_CLAUSE,
    RuntimeServices,
    ToolRegistry,
    ToolSpec,
    execute_read_tool,
)

DOMAIN = "delivery_check"


def register_delivery_check_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def search_delivery_plans(
        view: Annotated[
            Literal["platform", "supplier"],
            Field(description="platform=平台视角，supplier=供应商视角"),
        ] = "platform",
        name: Annotated[str | None, Field(description="配送单名称关键字")] = None,
        code: Annotated[str | None, Field(description="配送单编号")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商 ID")] = None,
        status: Annotated[str | None, Field(description="配送状态码（字典 sys_delivery_status）")] = None,
        status_list: Annotated[list[str] | None, Field(description="配送状态码列表（多选）")] = None,
        begin_date: Annotated[str | None, Field(description="开始日期（YYYY-MM-DD）")] = None,
        end_date: Annotated[str | None, Field(description="结束日期（YYYY-MM-DD）")] = None,
        page_num: Annotated[int, Field(description="页码，从 1 开始")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        p_num, p_size = normalize_pagination(
            page_num,
            page_size,
            default_size=services.settings.scm_default_page_size,
            max_size=services.settings.scm_max_page_size,
        )
        path = "/supplier/delivery/plan/list" if view == "supplier" else "/delivery/plan/list"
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

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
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
            params={**params, "view": view},
            ctx=ctx,
            action=_run,
        )

    async def search_check_orders(
        name: Annotated[str | None, Field(description="验收单名称关键字")] = None,
        code: Annotated[str | None, Field(description="验收单编号")] = None,
        ingredient_name: Annotated[str | None, Field(description="食材名称关键字")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商 ID")] = None,
        status: Annotated[str | None, Field(description="验收单状态码")] = None,
        begin_date: Annotated[str | None, Field(description="开始日期（YYYY-MM-DD）")] = None,
        end_date: Annotated[str | None, Field(description="结束日期（YYYY-MM-DD）")] = None,
        include_total: Annotated[bool, Field(description="是否附带调用汇总接口")] = False,
        page_num: Annotated[int, Field(description="页码，从 1 开始")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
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

        path = "/check/order/list"

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            summary: dict[str, Any] | None = None
            if include_total:
                total_params = {k: v for k, v in params.items() if k not in ("pageNum", "pageSize")}
                t_body = await services.client.get_json(
                    "/check/order/total",
                    token,
                    params=total_params,
                    timeout_tier="list",
                    trace_id=trace_id,
                )
                if isinstance(t_body.get("data"), dict):
                    summary = t_body["data"]
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                summary=summary,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
            )

        return await execute_read_tool(
            services,
            tool_name="search_check_orders",
            primary_path=path,
            params={**params, "include_total": include_total},
            ctx=ctx,
            action=_run,
        )

    async def get_check_order_detail(
        check_order_id: Annotated[str, Field(description="验收单 ID（必填）")],
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        cid = check_order_id.strip()
        path = f"/check/order/detail/{cid}"

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            primary_path=path,
            params={"check_order_id": cid},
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
            description=(
                "查询配送计划与配送状态（字典 sys_delivery_status）。"
                "view='platform' 为平台视角，view='supplier' 为供应商视角。"
                "日期映射为 startDate/endDate（YYYY-MM-DD）；支持 name、code、status_list 筛选。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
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
            description=(
                "查询验收单列表与审核状态，汇总金额默认关闭（include_total=False，需汇总时显式传 True）。"
                "日期映射为 startDate/endDate（YYYY-MM-DD）；支持 name、code、ingredient_name 筛选。"
                "单张明细差异请调用 get_check_order_detail。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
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
            description=(
                "查询单张验收单明细、实收数量、差异与审核备注。"
                "不含修改价格/强制验收/强制关闭操作；价格字段按脱敏开关处理。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
            handler=get_check_order_detail,
        )
    )
