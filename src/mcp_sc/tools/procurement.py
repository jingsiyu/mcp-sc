"""采购与计划域工具：大宗集采（3 个）+ 零星采购（1 个）+ 审批进度（1 个），共 5 个只读工具。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from mcp_sc.client.ruoyi_params import (
    apply_date_range,
    normalize_pagination,
    validate_date_str,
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

DOMAIN = "procurement"

_MINOR_ORDER_SUMMARY_EXCLUDES: tuple[str, ...] = (
    "createTime",
    "dataSource",
    "publishType",
    "updateStatus",
    "useWarehouseType",
    "voluntarilyTakeOrdersType",
    "taxAmount",
    "taxPurchaseAmount",
    "theAmount",
    "thePurchaseAmount",
)


def register_procurement_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def search_purchase_plans(
        doc_name: Annotated[str | None, Field(description="单据名(docName)")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        status: Annotated[str | None, Field(description="状态码(purchase_plan_status)")] = None,
        is_in_plan: Annotated[str | None, Field(description="是否计划内(isInPlan)")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/commodity/purchasePlan/list"

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {
                "pageNum": p_num,
                "pageSize": p_size,
                "orderByColumn": "createTime",
                "isAsc": "desc",
            }
            if doc_name:
                params["docName"] = doc_name.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()
            if is_in_plan is not None and is_in_plan != "":
                params["isInPlan"] = str(is_in_plan).strip()
            apply_date_range(params, begin_date, end_date, mode="params")

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            rows = await enrich_dict_labels(
                services,
                token,
                user_ctx.token_hash,
                rows,
                dict_type="purchase_plan_status",
                code_field="status",
                label_field="statusLabel",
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
                extra_meta={"frontend_page": "purchaseOrder", "order_model": "bulk_purchase"},
            )

        return await execute_read_tool(
            services,
            tool_name="search_purchase_plans",
            primary_path=path,
            params={
                "doc_name": doc_name,
                "dept_id": dept_id,
                "status": status,
                "is_in_plan": is_in_plan,
                "begin_date": begin_date,
                "end_date": end_date,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def search_purchase_orders(
        order_id: Annotated[str | None, Field(description="大宗采购单ID")] = None,
        doc_name: Annotated[str | None, Field(description="单据名(docName)")] = None,
        project_name: Annotated[str | None, Field(description="项目名称")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        status: Annotated[str | None, Field(description="状态码(purchase_order_status)")] = None,
        is_in_plan: Annotated[str | None, Field(description="是否计划内(isInPlan)")] = None,
        begin_date: Annotated[str | None, Field(description="开始日 YYYY-MM-DD")] = None,
        end_date: Annotated[str | None, Field(description="结束日 YYYY-MM-DD")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/commodity/purchaseOrder/list"

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if order_id:
                params["id"] = order_id.strip()
            if doc_name:
                params["docName"] = doc_name.strip()
            if project_name:
                params["projectName"] = project_name.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()
            if is_in_plan is not None and is_in_plan != "":
                params["isInPlan"] = str(is_in_plan).strip()
            apply_date_range(params, begin_date, end_date, mode="params")

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            rows = await enrich_dict_labels(
                services,
                token,
                user_ctx.token_hash,
                rows,
                dict_type="purchase_order_status",
                code_field="status",
                label_field="statusLabel",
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
                extra_meta={"frontend_page": "procurementPlan", "order_model": "bulk_purchase"},
            )

        return await execute_read_tool(
            services,
            tool_name="search_purchase_orders",
            primary_path=path,
            params={
                "order_id": order_id,
                "doc_name": doc_name,
                "project_name": project_name,
                "dept_id": dept_id,
                "status": status,
                "is_in_plan": is_in_plan,
                "begin_date": begin_date,
                "end_date": end_date,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def get_purchase_order_detail(
        order_id: Annotated[str, Field(description="大宗采购单ID")],
        include_items: Annotated[bool, Field(description="是否含明细行")] = True,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            oid = validate_path_segment(order_id, "order_id")
            path = f"/commodity/purchaseOrder/{oid}"
            body = await services.client.get_json(
                path, token, timeout_tier="detail", trace_id=trace_id
            )
            detail = body.get("data")
            if isinstance(detail, dict):
                detail = dict(detail)
            if include_items and isinstance(detail, dict) and not detail.get("items"):
                items_body = await services.client.get_json(
                    "/commodity/purchaseOrderItems/listByOrderIds",
                    token,
                    params={"orderIds": oid},
                    timeout_tier="detail",
                    trace_id=trace_id,
                )
                items = items_body.get("data") or items_body.get("rows")
                if isinstance(items, list):
                    detail["items"] = items
            detail = await enrich_dict_labels(
                services,
                token,
                user_ctx.token_hash,
                detail,
                dict_type="purchase_order_status",
                code_field="status",
                label_field="statusLabel",
                trace_id=trace_id,
            )
            return build_detail_envelope(
                detail,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={"order_model": "bulk_purchase"},
            )

        return await execute_read_tool(
            services,
            tool_name="get_purchase_order_detail",
            primary_path="/commodity/purchaseOrder",
            params={"order_id": order_id, "include_items": include_items},
            ctx=ctx,
            action=_run,
            required_permissions=("commodity:order:detail", "commodity:plan:detail"),
        )

    async def search_minor_purchase_orders(
        detail_order_id: Annotated[str | None, Field(description="传入查详情")] = None,
        order_id: Annotated[str | None, Field(description="零星订单号")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID")] = None,
        dept_name: Annotated[str | None, Field(description="部门名称")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商ID")] = None,
        supplier_name: Annotated[str | None, Field(description="供应商名称")] = None,
        status: Annotated[str | None, Field(description="订单状态码")] = None,
        check_status: Annotated[str | None, Field(description="审核/验收状态")] = None,
        order_time: Annotated[str | None, Field(description="下单日 YYYY-MM-DD")] = None,
        detail_level: Annotated[
            Literal["summary", "full"], Field(description="summary摘要/full全字段")
        ] = "summary",
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if detail_order_id:
            async def _run_detail(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
                did = validate_path_segment(detail_order_id, "detail_order_id")
                path = f"/commodity/offerPrice/offerPriceOrder/detail/{did}"
                body = await services.client.get_json(
                    path, token, timeout_tier="detail", trace_id=trace_id
                )
                return build_detail_envelope(
                    body.get("data"),
                    mask_price=services.settings.scm_mask_price,
                    mask_phone=services.settings.scm_mask_phone,
                    max_response_bytes=services.settings.scm_max_response_bytes,
                    extra_meta={"order_model": "minor_purchase"},
                )

            return await execute_read_tool(
                services,
                tool_name="search_minor_purchase_orders",
                primary_path="/commodity/offerPrice/offerPriceOrder/detail",
                params={"detail_order_id": detail_order_id},
                ctx=ctx,
                action=_run_detail,
            )

        path = "/commodity/offerPrice/offerPriceOrder/list"

        async def _run_list(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if order_id:
                params["orderId"] = order_id.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()
            if dept_name:
                params["deptName"] = dept_name.strip()
            if supplier_id:
                params["supplierId"] = supplier_id.strip()
            if supplier_name:
                params["supplierName"] = supplier_name.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()
            if check_status is not None and check_status != "":
                params["checkStatus"] = str(check_status).strip()
            if order_time:
                params["orderTime"] = validate_date_str(order_time, "order_time")

            body = await services.client.get_json(
                path, token, params=params, timeout_tier="stats", trace_id=trace_id
            )
            rows = body.get("rows") if isinstance(body.get("rows"), list) else []
            exclude_fields = (
                _MINOR_ORDER_SUMMARY_EXCLUDES if detail_level == "summary" else None
            )
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=body.get("total"),
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                exclude_fields=exclude_fields,
                extra_meta={
                    "order_model": "minor_purchase",
                    "detail_level": detail_level,
                },
            )

        return await execute_read_tool(
            services,
            tool_name="search_minor_purchase_orders",
            primary_path=path,
            params={
                "order_id": order_id,
                "dept_id": dept_id,
                "dept_name": dept_name,
                "supplier_id": supplier_id,
                "supplier_name": supplier_name,
                "status": status,
                "check_status": check_status,
                "order_time": order_time,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run_list,
        )

    async def get_approval_progress(
        mode: Annotated[
            Literal["flow", "todo", "done"],
            Field(description="flow流转/todo待办/done已办"),
        ] = "flow",
        business_id: Annotated[str | None, Field(description="业务单据ID")] = None,
        business_type: Annotated[str | None, Field(description="业务类型码")] = None,
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if mode == "flow":
            path = "/commodity/flow/query"

            async def _run_flow(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
                params: dict[str, Any] = {}
                if business_id:
                    params["businessId"] = business_id.strip()
                if business_type:
                    params["businessType"] = business_type.strip()
                body = await services.client.get_json(
                    path, token, params=params, timeout_tier="detail", trace_id=trace_id
                )
                return build_detail_envelope(
                    body.get("data") if body.get("data") is not None else body.get("rows"),
                    mask_price=services.settings.scm_mask_price,
                    mask_phone=services.settings.scm_mask_phone,
                    max_response_bytes=services.settings.scm_max_response_bytes,
                    extra_meta={"mode": mode},
                )

            return await execute_read_tool(
                services,
                tool_name="get_approval_progress",
                primary_path=path,
                params={"business_id": business_id, "business_type": business_type, "mode": mode},
                ctx=ctx,
                action=_run_flow,
            )

        path = "/oa/myTask/todoTaskList" if mode == "todo" else "/oa/myTask/haveDoneTaskList"

        async def _run_tasks(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if business_id:
                params["businessId"] = business_id.strip()
            if business_type:
                params["businessType"] = business_type.strip()
            body = await services.client.get_json(
                path, token, params=params, timeout_tier="list", trace_id=trace_id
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
                extra_meta={"mode": mode},
            )

        return await execute_read_tool(
            services,
            tool_name="get_approval_progress",
            primary_path=path,
            params={
                "business_id": business_id,
                "business_type": business_type,
                "mode": mode,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run_tasks,
        )

    registry.register(
        ToolSpec(
            name="search_purchase_plans",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/commodity/purchasePlan/list",),
            read_only=True,
            description=(
                "查 /commodity/purchasePlan/list（对应前端采购单页，字典 purchase_plan_status）。"
                "不含零星自采。"
            ),
            handler=search_purchase_plans,
        )
    )
    registry.register(
        ToolSpec(
            name="search_purchase_orders",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/commodity/purchaseOrder/list",),
            read_only=True,
            description=(
                "查 /commodity/purchaseOrder/list（对应前端采购计划页，字典 purchase_order_status）。"
                "不含零星自采；明细请调 get_purchase_order_detail。"
            ),
            handler=search_purchase_orders,
        )
    )
    registry.register(
        ToolSpec(
            name="get_purchase_order_detail",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=(
                "/commodity/purchaseOrder",
                "/commodity/purchaseOrderItems/listByOrderIds",
            ),
            read_only=True,
            required_permissions=("commodity:order:detail", "commodity:plan:detail"),
            description="查大宗采购单详情及商品明细行（不含零星采购）。",
            handler=get_purchase_order_detail,
        )
    )
    registry.register(
        ToolSpec(
            name="search_minor_purchase_orders",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=(
                "/commodity/offerPrice/offerPriceOrder/list",
                "/commodity/offerPrice/offerPriceOrder/detail",
            ),
            read_only=True,
            description="查零星采购(自采)订单列表或详情(传 detail_order_id)；区别于大宗集采；超时30s，建议带 order_time/dept_id 筛选。",
            handler=search_minor_purchase_orders,
        )
    )
    registry.register(
        ToolSpec(
            name="get_approval_progress",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=(
                "/commodity/flow/query",
                "/oa/myTask/todoTaskList",
                "/oa/myTask/haveDoneTaskList",
            ),
            read_only=True,
            description="查审批流转(flow)、待办(todo)或已办(done)任务，仅只读。",
            handler=get_approval_progress,
        )
    )
