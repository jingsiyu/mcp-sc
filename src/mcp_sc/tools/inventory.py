"""仓储与库存域工具：实时库存、预警、出入库与调拨（4 个只读工具）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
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

DOMAIN = "inventory"
_CST = timezone(timedelta(hours=8))


def register_inventory_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def query_current_inventory(
        store_id: Annotated[str | None, Field(description="仓库 ID（来源 list_warehouses_and_depts）")] = None,
        keyword: Annotated[str | None, Field(description="食材名称关键字")] = None,
        category_id: Annotated[str | None, Field(description="食材分类 ID")] = None,
        warn_type: Annotated[str | None, Field(description="预警类型筛选（仅 view='page'）")] = None,
        view: Annotated[
            Literal["page", "tree"], Field(description="page=分页库存列表，tree=库存树")
        ] = "page",
        page_num: Annotated[int, Field(description="页码，从 1 开始")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if view == "tree":
            path = "/inventory/query/tree"
            params: dict[str, Any] = {}
            if store_id:
                params["storeId"] = store_id.strip()
            if keyword:
                params["ingredientName"] = keyword.strip()
            if category_id:
                params["categoryId"] = category_id.strip()

            async def _run_tree(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                params={**params, "view": "tree"},
                ctx=ctx,
                action=_run_tree,
            )

        p_num, p_size = normalize_pagination(
            page_num,
            page_size,
            default_size=services.settings.scm_default_page_size,
            max_size=services.settings.scm_max_page_size,
        )
        path = "/store-current/findByPage"
        params = {"pageNum": p_num, "pageSize": p_size}
        if store_id:
            params["storeId"] = store_id.strip()
        if keyword:
            params["ingredientName"] = keyword.strip()
        if category_id:
            params["categoryId"] = category_id.strip()
        if warn_type is not None and warn_type != "":
            params["warnType"] = str(warn_type).strip()

        async def _run_page(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            params={**params, "view": "page"},
            ctx=ctx,
            action=_run_page,
        )

    async def list_inventory_warnings(
        store_id: Annotated[str | None, Field(description="仓库 ID")] = None,
        keyword: Annotated[str | None, Field(description="食材名称关键字")] = None,
        category_id: Annotated[str | None, Field(description="食材分类 ID")] = None,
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
        path = "/store-warn/findByPage"
        params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
        if store_id:
            params["storeId"] = store_id.strip()
        if keyword:
            params["ingredientName"] = keyword.strip()
        if category_id:
            params["categoryId"] = category_id.strip()

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            params=params,
            ctx=ctx,
            action=_run,
        )

    async def search_store_in_out_records(
        direction: Annotated[
            Literal["in", "out"], Field(description="in=入库单，out=出库单")
        ] = "in",
        record_id: Annotated[str | None, Field(description="传入时查询单张出入库单详情")] = None,
        store_id: Annotated[str | None, Field(description="仓库 ID")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商 ID")] = None,
        canteen_id: Annotated[str | None, Field(description="餐厅/食堂 ID")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID")] = None,
        in_code: Annotated[str | None, Field(description="入库单号")] = None,
        check_code: Annotated[str | None, Field(description="验收单号")] = None,
        delivery_code: Annotated[str | None, Field(description="配送单号")] = None,
        begin_date: Annotated[str | None, Field(description="开始日期（YYYY-MM-DD，空则默认近 7 天）")] = None,
        end_date: Annotated[str | None, Field(description="结束日期（YYYY-MM-DD，空则默认今天）")] = None,
        include_total_amount: Annotated[
            bool, Field(description="是否查询出库总金额汇总（仅 direction='out'）")
        ] = False,
        page_num: Annotated[int, Field(description="页码，从 1 开始")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if record_id:
            rid = record_id.strip()
            path = f"/in-store/detail/{rid}" if direction == "in" else f"/out-store/detail/{rid}"

            async def _run_detail(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                primary_path=path,
                params={"direction": direction, "record_id": rid},
                ctx=ctx,
                action=_run_detail,
            )

        p_num, p_size = normalize_pagination(
            page_num,
            page_size,
            default_size=services.settings.scm_default_page_size,
            max_size=services.settings.scm_max_page_size,
        )
        path = "/in-store/findByPage" if direction == "in" else "/out-store/findByPage"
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
            today = datetime.now(tz=_CST).date()
            eff_begin = (today - timedelta(days=7)).isoformat()
            eff_end = today.isoformat()
            applied_default_range = {"begin_date": eff_begin, "end_date": eff_end}
        apply_date_range(params, eff_begin, eff_end, mode="start_end")

        async def _run_list(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            summary: dict[str, Any] | None = None
            if direction == "out" and include_total_amount:
                total_params = {k: v for k, v in params.items() if k not in ("pageNum", "pageSize")}
                t_body = await services.client.get_json(
                    "/out-store/findTotalAmount",
                    token,
                    params=total_params,
                    timeout_tier="list",
                    trace_id=trace_id,
                )
                if t_body.get("data") is not None:
                    summary = (
                        t_body["data"]
                        if isinstance(t_body["data"], dict)
                        else {"totalAmount": t_body["data"]}
                    )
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
            params={**params, "direction": direction},
            ctx=ctx,
            action=_run_list,
        )

    async def search_store_transfers(
        store_id: Annotated[str | None, Field(description="仓库 ID")] = None,
        remove_store_id: Annotated[str | None, Field(description="调出仓库 ID")] = None,
        move_in_store_id: Annotated[str | None, Field(description="调入仓库 ID")] = None,
        code: Annotated[str | None, Field(description="调拨单编号")] = None,
        audit_state: Annotated[str | None, Field(description="审核状态码（字典 transfer_audit_state）")] = None,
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
        path = "/store/transfer/findByPage"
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

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            tool_name="search_store_transfers",
            primary_path=path,
            params=params,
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
            description=(
                "查询当前实时库存、批次与可用量。view='page' 分页查询（支持 store_id/keyword/category_id/warn_type），"
                "view='tree' 返回库存树。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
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
            description=(
                "查询低库存或效期预警商品列表，支持 store_id、keyword(ingredientName)、category_id 筛选。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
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
                "查询入库（direction='in'）或出库（direction='out'）单据列表及详情（传入 record_id）。"
                "日期映射为 startDate/endDate（YYYY-MM-DD）；未传日期时默认自动限定近 7 天"
                "（防全表扫超时，结果 meta.applied_default_date_range 会显式回显）。"
                "出库总金额汇总默认关闭（include_total_amount=False），需要时显式传 True。"
                "支持 in_code/check_code/delivery_code/supplier_id/canteen_id/dept_id。"
                "仅只读查询，不包含新增/审核/删除/退货流式操作。"
                f"{UNTRUSTED_DATA_CLAUSE}"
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
            description=(
                "查询仓库调拨单列表（统一走 /store/transfer/findByPage，字典 transfer_audit_state；"
                "旧 /store-allot/* 因后端表已下线已禁用）。"
                "日期映射为 startDate/endDate；支持 remove_store_id/move_in_store_id/code/audit_state。仅只读。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
            handler=search_store_transfers,
        )
    )
