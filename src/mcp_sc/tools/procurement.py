"""采购与计划域工具：大宗集采（3 个）+ 零星采购（1 个）+ 审批进度（1 个），共 5 个只读工具。"""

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

DOMAIN = "procurement"


def register_procurement_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def search_purchase_plans(
        doc_name: Annotated[str | None, Field(description="单据名称关键字（docName）")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID（deptId）")] = None,
        status: Annotated[str | None, Field(description="单据状态码（字典 purchase_plan_status）")] = None,
        is_in_plan: Annotated[str | None, Field(description="是否在计划内（isInPlan）")] = None,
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

        path = "/commodity/purchasePlan/list"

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
                extra_meta={"frontend_page": "purchaseOrder", "order_model": "bulk_purchase"},
            )

        return await execute_read_tool(
            services,
            tool_name="search_purchase_plans",
            primary_path=path,
            params=params,
            ctx=ctx,
            action=_run,
        )

    async def search_purchase_orders(
        order_id: Annotated[str | None, Field(description="大宗采购单 ID")] = None,
        doc_name: Annotated[str | None, Field(description="单据名称关键字（docName）")] = None,
        project_name: Annotated[str | None, Field(description="项目名称关键字")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID（deptId）")] = None,
        status: Annotated[str | None, Field(description="单据状态码（字典 purchase_order_status）")] = None,
        is_in_plan: Annotated[str | None, Field(description="是否在计划内（isInPlan）")] = None,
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

        path = "/commodity/purchaseOrder/list"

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
                extra_meta={"frontend_page": "procurementPlan", "order_model": "bulk_purchase"},
            )

        return await execute_read_tool(
            services,
            tool_name="search_purchase_orders",
            primary_path=path,
            params=params,
            ctx=ctx,
            action=_run,
        )

    async def get_purchase_order_detail(
        order_id: Annotated[str, Field(description="大宗采购订单 ID（必填）")],
        include_items: Annotated[bool, Field(description="是否一并加载商品明细行")] = True,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        oid = order_id.strip()
        path = f"/commodity/purchaseOrder/{oid}"

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            primary_path=path,
            params={"order_id": oid, "include_items": include_items},
            ctx=ctx,
            action=_run,
            required_permissions=("commodity:order:detail", "commodity:plan:detail"),
        )

    async def search_minor_purchase_orders(
        detail_order_id: Annotated[str | None, Field(description="传入时查询单个零星采购单详情")] = None,
        order_id: Annotated[str | None, Field(description="零星采购订单号")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID")] = None,
        dept_name: Annotated[str | None, Field(description="项目/部门名称关键字")] = None,
        supplier_id: Annotated[str | None, Field(description="供应商 ID")] = None,
        supplier_name: Annotated[str | None, Field(description="供应商名称关键字")] = None,
        status: Annotated[str | None, Field(description="订单状态码")] = None,
        check_status: Annotated[str | None, Field(description="审核/验收状态码")] = None,
        order_time: Annotated[str | None, Field(description="下单日期（YYYY-MM-DD）")] = None,
        page_num: Annotated[int, Field(description="页码，从 1 开始")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if detail_order_id:
            did = detail_order_id.strip()
            path = f"/commodity/offerPrice/offerPriceOrder/detail/{did}"

            async def _run_detail(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                primary_path=path,
                params={"detail_order_id": did},
                ctx=ctx,
                action=_run_detail,
            )

        p_num, p_size = normalize_pagination(
            page_num,
            page_size,
            default_size=services.settings.scm_default_page_size,
            max_size=services.settings.scm_max_page_size,
        )
        path = "/commodity/offerPrice/offerPriceOrder/list"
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
            params["orderTime"] = order_time.strip()

        async def _run_list(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                extra_meta={"order_model": "minor_purchase"},
            )

        return await execute_read_tool(
            services,
            tool_name="search_minor_purchase_orders",
            primary_path=path,
            params=params,
            ctx=ctx,
            action=_run_list,
        )

    async def get_approval_progress(
        mode: Annotated[
            Literal["flow", "todo", "done"],
            Field(description="flow=单据审批流转，todo=待办任务，done=已办任务"),
        ] = "flow",
        business_id: Annotated[str | None, Field(description="业务单据 ID")] = None,
        business_type: Annotated[str | None, Field(description="业务类型编码")] = None,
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
        if mode == "flow":
            path = "/commodity/flow/query"
            params: dict[str, Any] = {}
            if business_id:
                params["businessId"] = business_id.strip()
            if business_type:
                params["businessType"] = business_type.strip()

            async def _run_flow(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                params={**params, "mode": mode},
                ctx=ctx,
                action=_run_flow,
            )

        path = "/oa/myTask/todoTaskList" if mode == "todo" else "/oa/myTask/haveDoneTaskList"
        params = {"pageNum": p_num, "pageSize": p_size}
        if business_id:
            params["businessId"] = business_id.strip()
        if business_type:
            params["businessType"] = business_type.strip()

        async def _run_tasks(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            params={**params, "mode": mode},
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
                "查询 /commodity/purchasePlan/list（注意历史命名交叉：本接口对应前端“采购单”页面"
                " purchaseOrder/index.vue，字典 purchase_plan_status）。"
                "支持 doc_name(docName)、dept_id、status、is_in_plan(isInPlan)、begin_date/end_date（YYYY-MM-DD）。"
                "不含零星采购（自采）。"
                f"{UNTRUSTED_DATA_CLAUSE}"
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
                "查询 /commodity/purchaseOrder/list（注意历史命名交叉：本接口对应前端“采购计划”页面"
                " procurementPlan/index.vue，字典 purchase_order_status）。"
                "支持 order_id(id)、doc_name(docName)、project_name(projectName)、dept_id、status、is_in_plan、"
                "begin_date/end_date。不含零星采购（自采），如需明细请调 get_purchase_order_detail。"
                f"{UNTRUSTED_DATA_CLAUSE}"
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
            description=(
                "根据大宗采购订单 ID 查询单张订单详情，可选一并加载商品明细行。"
                "敏感价格/底价字段按服务端脱敏开关处理。不含零星采购。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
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
            description=(
                "查询零星采购（自采）订单列表或详情（传入 detail_order_id 时查详情）。"
                "注意：这是零星采购（自采）订单，与大宗集采的 search_purchase_orders / search_purchase_plans 不同。"
                "支持 order_id、dept_id、dept_name、supplier_id、supplier_name、status、check_status、order_time。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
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
            description=(
                "查询业务单据审批流转进度或当前用户的待办/已办审批任务。"
                "mode='flow' 查单据审批进度（/commodity/flow/query）；"
                "mode='todo' 查待办（/oa/myTask/todoTaskList）；"
                "mode='done' 查已办（/oa/myTask/haveDoneTaskList）。仅只读，不含审批通过/驳回操作。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
            handler=get_approval_progress,
        )
    )
