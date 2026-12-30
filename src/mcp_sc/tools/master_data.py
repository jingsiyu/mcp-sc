"""主数据域工具：食材、供应商、仓库与项目/部门（3 个只读工具）。"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from mcp.server.mcpserver import Context
from pydantic import Field

from mcp_sc.client.ruoyi_params import (
    normalize_pagination,
    tans_params,
    validate_path_segment,
)
from mcp_sc.client.sanitizer import build_detail_envelope, build_list_envelope
from mcp_sc.registry import (
    RuntimeServices,
    ToolRegistry,
    ToolSpec,
    execute_read_tool,
)

DOMAIN = "master_data"

_INGREDIENT_SUMMARY_EXCLUDES: tuple[str, ...] = (
    "createTime",
    "deptId",
    "guidePriceUpdateTime",
    "manualCode",
    "mnemonicCode",
    "relationId",
    "riseFallFlag",
    "unitId",
)

_SUPPLIER_SUMMARY_EXCLUDES: tuple[str, ...] = (
    "createTime",
    "categoryId",
    "deptId",
    "saleArea",
    "saleDeptId",
    "saleDeptStr",
)


def register_master_data_tools(registry: ToolRegistry, services: RuntimeServices) -> None:
    async def list_ingredients(
        keyword: Annotated[str | None, Field(description="食材名称关键字(name)")] = None,
        code: Annotated[str | None, Field(description="食材编码")] = None,
        category_id: Annotated[str | None, Field(description="分类ID")] = None,
        type_id: Annotated[str | None, Field(description="类型ID(仅master)")] = None,
        dept_id: Annotated[str | None, Field(description="部门ID(仅master)")] = None,
        mode: Annotated[
            Literal["master", "group"], Field(description="master主数据/group分组")
        ] = "master",
        detail_level: Annotated[
            Literal["summary", "full"], Field(description="summary摘要/full全字段")
        ] = "summary",
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        path = "/commodity/ingredient/list" if mode == "group" else "/report/ingredients/listv2"

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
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

            cache_key = f"ingredients:{path}:{tans_params(params)}"
            cached = services.hot_cache.get(user_ctx.token_hash, cache_key)
            if cached is not None:
                rows, total = cached
                cache_hit = True
            else:
                body = await services.client.get_json(
                    path, token, params=params, timeout_tier="list", trace_id=trace_id
                )
                rows = body.get("rows")
                if not isinstance(rows, list):
                    rows = body.get("data") if isinstance(body.get("data"), list) else []
                total = body.get("total")
                services.hot_cache.set(user_ctx.token_hash, cache_key, (rows, total))
                cache_hit = False

            exclude_fields = (
                _INGREDIENT_SUMMARY_EXCLUDES
                if mode == "master" and detail_level == "summary"
                else None
            )
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=total,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                exclude_fields=exclude_fields,
                extra_meta={
                    "mode": mode,
                    "cache_hit": cache_hit,
                    "detail_level": detail_level,
                },
            )

        return await execute_read_tool(
            services,
            tool_name="list_ingredients",
            primary_path=path,
            params={
                "keyword": keyword,
                "code": code,
                "category_id": category_id,
                "type_id": type_id,
                "dept_id": dept_id,
                "mode": mode,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run,
        )

    async def list_suppliers(
        keyword: Annotated[str | None, Field(description="供应商名称(name)")] = None,
        code: Annotated[str | None, Field(description="供应商编码")] = None,
        status: Annotated[str | None, Field(description="状态码")] = None,
        supplier_id: Annotated[str | None, Field(description="传入查单条详情")] = None,
        scope: Annotated[
            Literal["platform", "dept"], Field(description="platform全局/dept项目关联")
        ] = "platform",
        detail_level: Annotated[
            Literal["summary", "full"], Field(description="summary摘要/full全字段")
        ] = "summary",
        page_num: Annotated[int, Field(description="页码")] = 1,
        page_size: Annotated[int, Field(description="每页条数")] = 10,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        if supplier_id:
            async def _run_detail(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
                sid = validate_path_segment(supplier_id, "supplier_id")
                path = f"/supplier/detail/{sid}"
                cache_key = f"supplier_detail:{sid}"
                cached = services.hot_cache.get(user_ctx.token_hash, cache_key)
                if cached is not None:
                    detail = cached
                    cache_hit = True
                else:
                    body = await services.client.get_json(
                        path, token, timeout_tier="detail", trace_id=trace_id
                    )
                    detail = body.get("data")
                    services.hot_cache.set(user_ctx.token_hash, cache_key, detail)
                    cache_hit = False
                return build_detail_envelope(
                    detail,
                    mask_price=services.settings.scm_mask_price,
                    mask_phone=services.settings.scm_mask_phone,
                    max_response_bytes=services.settings.scm_max_response_bytes,
                    extra_meta={"cache_hit": cache_hit},
                )

            return await execute_read_tool(
                services,
                tool_name="list_suppliers",
                primary_path="/supplier/detail",
                params={"supplier_id": supplier_id},
                ctx=ctx,
                action=_run_detail,
            )

        path = "/supplier/dept/list" if scope == "dept" else "/supplier/list"

        async def _run_list(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            p_num, p_size = normalize_pagination(
                page_num,
                page_size,
                default_size=services.settings.scm_default_page_size,
                max_size=services.settings.scm_max_page_size,
            )
            params: dict[str, Any] = {"pageNum": p_num, "pageSize": p_size}
            if keyword:
                params["name"] = keyword.strip()
            if code:
                params["code"] = code.strip()
            if status is not None and status != "":
                params["status"] = str(status).strip()

            cache_key = f"suppliers:{path}:{tans_params(params)}"
            cached = services.hot_cache.get(user_ctx.token_hash, cache_key)
            if cached is not None:
                rows, total = cached
                cache_hit = True
            else:
                body = await services.client.get_json(
                    path, token, params=params, timeout_tier="list", trace_id=trace_id
                )
                rows = body.get("rows")
                if not isinstance(rows, list):
                    rows = body.get("data") if isinstance(body.get("data"), list) else []
                total = body.get("total")
                services.hot_cache.set(user_ctx.token_hash, cache_key, (rows, total))
                cache_hit = False

            exclude_fields = (
                _SUPPLIER_SUMMARY_EXCLUDES if detail_level == "summary" else None
            )
            return build_list_envelope(
                rows,
                page=p_num,
                page_size=p_size,
                total=total,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                exclude_fields=exclude_fields,
                extra_meta={
                    "scope": scope,
                    "cache_hit": cache_hit,
                    "detail_level": detail_level,
                },
            )

        return await execute_read_tool(
            services,
            tool_name="list_suppliers",
            primary_path=path,
            params={
                "keyword": keyword,
                "code": code,
                "status": status,
                "scope": scope,
                "page_num": page_num,
                "page_size": page_size,
            },
            ctx=ctx,
            action=_run_list,
        )

    async def list_warehouses_and_depts(
        kind: Annotated[
            Literal["all", "warehouse", "dept"],
            Field(description="all/warehouse/dept"),
        ] = "all",
        keyword: Annotated[str | None, Field(description="名称关键字")] = None,
        ctx: Context | None = None,
    ) -> dict[str, Any]:
        primary_path = (
            "/report/form/purchase/getDeptSearchList"
            if kind == "dept"
            else "/store/allStoreList"
        )

        async def _fetch_warehouses(token: str, user_ctx: Any, trace_id: str) -> tuple[list[Any], bool]:
            cached_w = services.hot_cache.get(user_ctx.token_hash, "warehouses:all")
            if cached_w is not None:
                return cached_w, True
            w_body = await services.client.get_json(
                "/store/allStoreList", token, timeout_tier="list", trace_id=trace_id
            )
            raw_stores = w_body.get("data") or w_body.get("rows") or []
            stores = raw_stores if isinstance(raw_stores, list) else []
            services.hot_cache.set(user_ctx.token_hash, "warehouses:all", stores)
            return stores, False

        async def _fetch_depts(token: str, user_ctx: Any, trace_id: str) -> tuple[list[Any], bool]:
            cached_d = services.hot_cache.get(user_ctx.token_hash, "depts:all")
            if cached_d is not None:
                return cached_d, True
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
            return depts, False

        async def _run(token: str, user_ctx: Any, trace_id: str) -> dict[str, Any]:
            result_data: dict[str, Any] = {}
            kw = keyword.strip().lower() if keyword else ""
            cache_hit = False

            if kind == "all":
                (stores, hit_w), (depts, hit_d) = await asyncio.gather(
                    _fetch_warehouses(token, user_ctx, trace_id),
                    _fetch_depts(token, user_ctx, trace_id),
                )
                cache_hit = hit_w or hit_d
                if kw:
                    stores = [s for s in stores if kw in str(s).lower()]
                    depts = [d for d in depts if kw in str(d).lower()]
                result_data["warehouses"] = stores
                result_data["depts"] = depts
            elif kind == "warehouse":
                stores, cache_hit = await _fetch_warehouses(token, user_ctx, trace_id)
                if kw:
                    stores = [s for s in stores if kw in str(s).lower()]
                result_data["warehouses"] = stores
            else:
                depts, cache_hit = await _fetch_depts(token, user_ctx, trace_id)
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
            upstream_paths=("/report/ingredients/listv2", "/commodity/ingredient/list"),
            read_only=True,
            description=(
                "查询食材主数据(mode='master')或分组(mode='group')，用于检索 ingredientId。"
                "不含已废弃的 /commodity/list。"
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
                "查询供应商列表或详情(传 supplier_id)。"
                "scope='platform' 全局，'dept' 项目关联；联系方式默认脱敏。"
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
            description="获取仓库(storeId)与项目/部门(deptId)编码清单。",
            handler=list_warehouses_and_depts,
        )
    )
