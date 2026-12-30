"""主数据域工具：食材、供应商、仓库与项目/部门（3 个只读工具）。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from mcp_sc.client.ruoyi_params import normalize_pagination
from mcp_sc.client.sanitizer import build_detail_envelope, build_list_envelope
from mcp_sc.registry import (
    UNTRUSTED_DATA_CLAUSE,
    RuntimeServices,
    ToolRegistry,
    ToolSpec,
    execute_read_tool,
)

DOMAIN = "master_data"


def register_master_data_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def list_ingredients(
        keyword: Annotated[str | None, Field(description="食材名称关键字（映射上游 name）")] = None,
        code: Annotated[str | None, Field(description="食材编码")] = None,
        category_id: Annotated[str | None, Field(description="食材分类 ID")] = None,
        type_id: Annotated[str | None, Field(description="食材类型 ID（仅 mode='master'）")] = None,
        dept_id: Annotated[str | None, Field(description="项目/部门 ID（仅 mode='master'）")] = None,
        mode: Annotated[
            Literal["master", "group"], Field(description="master=食材主数据，group=食材分组")
        ] = "master",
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
        path = "/commodity/ingredient/list" if mode == "group" else "/report/ingredients/list"
        params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
        if keyword:
            params["name"] = keyword.strip()
        if category_id:
            params["categoryId"] = category_id.strip()
        if mode == "master":
            if code:
                params["code"] = code.strip()
            if type_id:
                params["typeId"] = type_id.strip()
            if dept_id:
                params["deptId"] = dept_id.strip()

        async def _run(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
            tool_name="list_ingredients",
            primary_path=path,
            params={**params, "mode": mode},
            ctx=ctx,
            action=_run,
        )

    async def list_suppliers(
        keyword: Annotated[str | None, Field(description="供应商名称关键字（映射上游 name）")] = None,
        code: Annotated[str | None, Field(description="供应商编码")] = None,
        status: Annotated[str | None, Field(description="供应商状态码")] = None,
        supplier_id: Annotated[str | None, Field(description="传入时查询单个供应商详情")] = None,
        scope: Annotated[
            Literal["platform", "dept"], Field(description="platform=全局供应商，dept=项目关联供应商")
        ] = "platform",
        page_num: Annotated[int, Field(description="页码，从 1 开始")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if supplier_id:
            sid = supplier_id.strip()
            path = f"/supplier/detail/{sid}"

            async def _run_detail(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                tool_name="list_suppliers",
                primary_path=path,
                params={"supplier_id": sid},
                ctx=ctx,
                action=_run_detail,
            )

        p_num, p_size = normalize_pagination(
            page_num,
            page_size,
            default_size=services.settings.scm_default_page_size,
            max_size=services.settings.scm_max_page_size,
        )
        path = "/supplier/dept/list" if scope == "dept" else "/supplier/list"
        params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
        if keyword:
            params["name"] = keyword.strip()
        if code:
            params["code"] = code.strip()
        if status is not None and status != "":
            params["status"] = str(status).strip()

        async def _run_list(token: str, _user: Any, trace_id: str) -> dict[str, Any]:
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
                extra_meta={"scope": scope},
            )

        return await execute_read_tool(
            services,
            tool_name="list_suppliers",
            primary_path=path,
            params={**params, "scope": scope},
            ctx=ctx,
            action=_run_list,
        )

    async def list_warehouses_and_depts(
        kind: Annotated[
            Literal["all", "warehouse", "dept"],
            Field(description="查询范围：all=全部，warehouse=仓库，dept=项目/部门"),
        ] = "all",
        keyword: Annotated[str | None, Field(description="名称关键字过滤")] = None,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        primary_path = (
            "/report/form/purchase/getDeptSearchList"
            if kind == "dept"
            else "/store/allStoreList"
        )

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            result_data: dict[str, Any] = {}
            kw = keyword.strip().lower() if keyword else ""
            cache_hit = False

            if kind in ("all", "warehouse"):
                cached_w = services.hot_cache.get(user_ctx.token_hash, "warehouses:all")
                if cached_w is not None:
                    stores = cached_w
                    cache_hit = True
                else:
                    w_body = await services.client.get_json(
                        "/store/allStoreList", token, timeout_tier="list", trace_id=trace_id
                    )
                    raw_stores = w_body.get("data") or w_body.get("rows") or []
                    stores = raw_stores if isinstance(raw_stores, list) else []
                    services.hot_cache.set(user_ctx.token_hash, "warehouses:all", stores)
                if kw:
                    stores = [s for s in stores if kw in str(s).lower()]
                result_data["warehouses"] = stores

            if kind in ("all", "dept"):
                cached_d = services.hot_cache.get(user_ctx.token_hash, "depts:all")
                if cached_d is not None:
                    depts = cached_d
                    cache_hit = True
                else:
                    d_body = await services.client.get_json(
                        "/report/form/purchase/getDeptSearchList",
                        token,
                        timeout_tier="list",
                        trace_id=trace_id,
                    )
                    d_data = d_body.get("data")
                    if isinstance(d_data, dict):
                        if isinstance(d_data.get("deptList"), list):
                            depts = d_data["deptList"]
                        elif isinstance(d_data.get("deptIdList"), list):
                            depts = d_data["deptIdList"]
                        else:
                            depts = []
                    elif isinstance(d_data, list):
                        depts = d_data
                    elif isinstance(d_body.get("rows"), list):
                        depts = d_body["rows"]
                    else:
                        depts = []
                    services.hot_cache.set(user_ctx.token_hash, "depts:all", depts)
                if kw:
                    depts = [d for d in depts if kw in str(d).lower()]
                result_data["depts"] = depts

            return build_detail_envelope(
                result_data,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={"kind": kind, "cache_hit": cache_hit},
            )

        return await execute_read_tool(
            services,
            tool_name="list_warehouses_and_depts",
            primary_path=primary_path,
            params={"kind": kind, "keyword": keyword},
            ctx=ctx,
            action=_run,
        )

    registry.register(
        ToolSpec(
            name="list_ingredients",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/report/ingredients/list", "/commodity/ingredient/list"),
            read_only=True,
            description=(
                "查询食材主数据（mode='master'，对应 /report/ingredients/list，支持 name/code/categoryId/typeId/deptId）"
                "或食材分组（mode='group'，对应 /commodity/ingredient/list）。"
                "用于检索 ingredientId 编码，不使用已废弃的 /commodity/list。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
            handler=list_ingredients,
        )
    )
    registry.register(
        ToolSpec(
            name="list_suppliers",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/supplier/list", "/supplier/detail", "/supplier/dept/list"),
            read_only=True,
            description=(
                "查询供应商档案列表（支持 name/code/status）或单个供应商详情（传入 supplier_id 时查详情）。"
                "scope='platform' 查全局供应商，scope='dept' 查项目关联供应商。"
                "联系方式默认脱敏。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
            handler=list_suppliers,
        )
    )
    registry.register(
        ToolSpec(
            name="list_warehouses_and_depts",
            domain=DOMAIN,
            http_method="GET",
            upstream_paths=("/store/allStoreList", "/report/form/purchase/getDeptSearchList"),
            read_only=True,
            description=(
                "获取仓库（storeId）与项目/学校/部门（deptId）编码清单，"
                "常用作其他查询工具的入参依据。kind 可选 'all'、'warehouse'、'dept'。"
                f"{UNTRUSTED_DATA_CLAUSE}"
            ),
            handler=list_warehouses_and_depts,
        )
    )
