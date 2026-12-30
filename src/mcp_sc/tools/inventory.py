"""仓储与库存域工具：实时库存、预警、出入库与调拨（4 个只读工具）。"""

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

DOMAIN = "inventory"


def register_inventory_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def query_current_inventory(
        store_id: Annotated[str | None, Field(description="仓库ID")] = None,
        keyword: Annotated[str | None, Field(description="食材名称")] = None,
        category_id: Annotated[str | None, Field(description="分类ID")] = None,
        warn_type: Annotated[str | None, Field(description="预警类型(仅page)")] = None,
        view: Annotated[
            Literal["page", "tree"], Field(description="page列表/tree树")
        ] = "page",
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if view == "tree":
            path = "/inventory/query/tree"

            async def _run_tree(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
                params: dict[str, Any] = {}
                if store_id:
                    params["storeId"] = store_id.strip()
                if keyword:
                    params["ingredientName"] = keyword.strip()
                if category_id:
                    params["categoryId"] = category_id.strip()
                body = await services.client.get_json(
                    path, token, params=params, timeout_tier="list", trace_id=trace_id
                )
                return build_detail_envelope(
                    body.get("data"),
                    mask_price=services.settings.scm_mask_price,
                    mask_phone=services.settings.scm_mask_phone,
                    max_response_bytes=services.settings.scm_max_response_bytes,
                    extra_meta={"view": "tree"},
                )

            return await execute_read_tool(
                services,
                tool_name="query_current_inventory",
                primary_path=path,
                params={
                    "store_id": store_id,
                    "keyword": keyword,
                    "category_id": category_id,
                    "view": "tree",
                },
                ctx=ctx,
                action=_run_tree,
            )

        path = "/store-current/findByPage"

        async def _run_page(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if store_id:
                params["storeId"] = store_id.strip()
            if keyword:
                params["ingredientName"] = keyword.strip()
            if category_id:
                params["categoryId"] = category_id.strip()
            if warn_type is not None and warn_type != "":
                params["warnType"] = str(warn_type).strip()

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={"view": "page"},
            )

        return await execute_read_tool(
            services,
            tool_name="query_current_inventory",
            primary_path=path,
            params={
                "store_id": store_id,
                "keyword": keyword,
                "category_id": category_id,
                "warn_type": warn_type,
                "view": "page",
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run_page,
        )

    async def list_inventory_warnings(
        store_id: Annotated[str | None, Field(description="仓库ID")] = None,
        keyword: Annotated[str | None, Field(description="食材名称")] = None,
        category_id: Annotated[str | None, Field(description="分类ID")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/store-warn/findByPage"

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if store_id:
                params["storeId"] = store_id.strip()
            if keyword:
                params["ingredientName"] = keyword.strip()
            if category_id:
                params["categoryId"] = category_id.strip()

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
            )

        return await execute_read_tool(
            services,
            tool_name="list_inventory_warnings",
            primary_path=path,
            params={
                "store_id": store_id,
                "keyword": keyword,
                "category_id": category_id,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def search_store_in_out_records(
        direction: Annotated[
            Literal["in", "out"], Field(description="in入库/out出库")
        ] = "in",
        record_id: Annotated[str | None, Field(description="传入查单条详情")] = None,
        store_id: Annotated[str | None, Field(description="仓库ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        canteen_id: Annotated[str | None, Field(description="餐厅ID")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        in_code: Annotated[str | None, Field(description="入库单号")] = None,
        check_code: Annotated[str | None, Field(description="验收单号")] = None,
        delivery_code: Annotated[str | None, Field(description="配送单号")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD(默认近7天)")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD(默认今天)")] = None,
        include_total_amount: Annotated[
            bool, Field(description="是否查出库总金额(仅out)")
        ] = False,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if record_id:
            detail_prefix = "/in-store/detail" if direction == "in" else "/out-store/detail"

            async def _run_detail(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
                rid = validate_path_segment(record_id, "record_id")
                path = f"{detail_prefix}/{rid}"
                body = await services.client.get_json(
                    path, token, timeout_tier="detail", trace_id=trace_id
                )
                return build_detail_envelope(
                    body.get("data"),
                    mask_price=services.settings.scm_mask_price,
                    mask_phone=services.settings.scm_mask_phone,
                    max_response_bytes=services.settings.scm_max_response_bytes,
                    extra_meta={"direction": direction},
                )

            return await execute_read_tool(
                services,
                tool_name="search_store_in_out_records",
                primary_path=detail_prefix,
                params={"direction": direction, "record_id": record_id},
                ctx=ctx,
                action=_run_detail,
            )

        path = "/in-store/findByPage" if direction == "in" else "/out-store/findByPage"

        async def _run_list(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if store_id:
                params["storeId"] = store_id.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if canteen_id:
                params["canteenId"] = canteen_id.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()
            if in_code:
                params["inCode"] = in_code.strip()
            if check_code:
                params["checkCode"] = check_code.strip()
            if delivery_code:
                params["deliveryCode"] = delivery_code.strip()
            applied_default_range: dict[str, str] | None = None
            eff_begin = begin_date
            eff_end = end_date
            if not eff_begin and not eff_end:
                today = datetime.now(tz=CST).date()
                eff_begin = (today - timedelta(days=7)).isoformat()
                eff_end = today.isoformat()
                applied_default_range = {"begin_date": eff_begin, "end_date": eff_end}
            apply_date_range(params, eff_begin, eff_end, mode="start_end")

            summary: dict[str, Any] | None = None
            if direction == "out" and include_total_amount:
                total_params = {k: v for k, v in params.items() if k not in ("pageNum", "pageSize")}
                body, t_body = await asyncio.gather(
                    services.client.get_json(
                        path, token, params=params, timeout_tier="list", trace_id=trace_id
                    ),
                    services.client.get_json(
                        "/out-store/findTotalAmount",
                        token,
                        params=total_params,
                        timeout_tier="list",
                        trace_id=trace_id,
                    ),
                )
                if t_body.get("data") is not None:
                    summary = (
                        t_body["data"]
                        if isinstance(t_body["data"], dict)
                        else {"totalAmount": t_body["data"]}
                    )
            else:
                body = await services.client.get_json(
                    path, token, params=params, timeout_tier="list", trace_id=trace_id
                )

            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            extra_meta: dict[str, Any] = {"direction": direction}
            if applied_default_range is not None:
                extra_meta["applied_default_date_range"] = applied_default_range
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                summary=summary,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta=extra_meta,
            )

        return await execute_read_tool(
            services,
            tool_name="search_store_in_out_records",
            primary_path=path,
            params={
                "direction": direction,
                "store_id": store_id,
                "supplier_id": supplier_id,
                "canteen_id": canteen_id,
                "dept_id": dept_id,
                "in_code": in_code,
                "check_code": check_code,
                "delivery_code": delivery_code,
                "begin_date": begin_date,
                "end_date": end_date,
                "include_total_amount": include_total_amount,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run_list,
        )

    async def search_store_transfers(
        store_id: Annotated[str | None, Field(description="仓库ID")] = None,
        remove_store_id: Annotated[str | None, Field(description="调出仓ID")] = None,
        move_in_store_id: Annotated[str | None, Field(description="调入仓ID")] = None,
        code: Annotated[str | None, Field(description="调拨单号")] = None,
        audit_state: Annotated[str | None, Field(description="审核状态(transfer_audit_state)")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/store/transfer/findByPage"

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if store_id:
                params["storeId"] = store_id.strip()
            if remove_store_id:
                params["removeStoreId"] = remove_store_id.strip()
            if move_in_store_id:
                params["moveInStoreId"] = move_in_store_id.strip()
            if code:
                params["code"] = code.strip()
            if audit_state is not None and audit_state != "":
                params["auditState"] = str(audit_state).strip()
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
                dict_type="transfer_audit_state",
                code_field="auditState",
                label_field="auditStateLabel",
                existing_label_fields=(),
                trace_id=trace_id,
            )
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
            )

        return await execute_read_tool(
            services,
            tool_name="search_store_transfers",
            primary_path=path,
            params={
                "store_id": store_id,
                "remove_store_id": remove_store_id,
                "move_in_store_id": move_in_store_id,
                "code": code,
                "audit_state": audit_state,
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
            name="query_current_inventory",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/store-current/findByPage", "/inventory/query/tree"),
            read_only=True,
            description="查实时库存(view='page'分页或'tree'树)。",
            handler=query_current_inventory,
        )
    )
    registry.register(
        ToolSpec(
            name="list_inventory_warnings",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/store-warn/findByPage",),
            read_only=True,
            description="查低库存/效期预警列表。",
            handler=list_inventory_warnings,
        )
    )
    registry.register(
        ToolSpec(
            name="search_store_in_out_records",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=(
                "/in-store/findByPage",
                "/in-store/detail",
                "/out-store/findByPage",
                "/out-store/detail",
                "/out-store/findTotalAmount",
            ),
            read_only=True,
            description=(
                "查入库(in)/出库(out)单列表或详情(传 record_id)。"
                "未传日期默认近7天(回显于 meta.applied_default_date_range)；include_total_amount 默认关。"
            ),
            handler=search_store_in_out_records,
        )
    )
    registry.register(
        ToolSpec(
            name="search_store_transfers",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/store/transfer/findByPage",),
            read_only=True,
            description="查仓库调拨单(字典 transfer_audit_state；旧 /store-allot/* 已禁用)。",
            handler=search_store_transfers,
        )
    )
