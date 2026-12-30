"""只读 MCP Resources：RuoYi 字典与供应链业务域说明。"""

from __future__ import annotations

import json
import re

from mcp.server.mcpserver import Context, MCPServer

from mcp_sc.client.sanitizer import DATA_TRUST_NOTICE, build_detail_envelope
from mcp_sc.registry import RuntimeServices, execute_read_tool

_DICT_TYPE_RE = re.compile(r"^[a-zA-Z0-9_:-]{1,64}$")

COMMON_DICT_TYPES: tuple[str, ...] = (
    "purchase_order_status",
    "purchase_plan_status",
    "sys_delivery_status",
    "store_in_type",
    "store_settlement_type",
    "transfer_audit_state",
    "supplier_category",
    "commodity_tax_rate",
    "sys_top_limit",
)

DOMAIN_SCHEMA_DOC = {
    "system": "团餐/学生餐供应链系统 MCP Server（Phase 1 + 1.5 只读白名单，共 18 个工具）",
    "data_trust_notice": DATA_TRUST_NOTICE,
    "domains": [
        {
            "key": "master_data",
            "title": "基础主数据",
            "tools": ["list_ingredients", "list_suppliers", "list_warehouses_and_depts"],
            "note": "食材主数据使用 /report/ingredients/list（查询字段 name），不使用已废弃的 /commodity/list。",
        },
        {
            "key": "procurement",
            "title": "采购、计划（大宗+零星）与审批进度",
            "tools": [
                "search_purchase_plans",
                "search_purchase_orders",
                "get_purchase_order_detail",
                "search_minor_purchase_orders",
                "get_approval_progress",
            ],
            "note": (
                "历史前后端命名交叉提示：/commodity/purchasePlan/list 对应前端 purchaseOrder/index.vue（采购单，字典 purchase_plan_status）；"
                "/commodity/purchaseOrder/list 对应前端 procurementPlan/index.vue（采购计划，字典 purchase_order_status）。"
                "零星采购（自采）统一使用 search_minor_purchase_orders（/commodity/offerPrice/offerPriceOrder/*）。"
            ),
        },
        {
            "key": "delivery_check",
            "title": "配送与验收",
            "tools": ["search_delivery_plans", "search_check_orders", "get_check_order_detail"],
            "note": "配送计划支持平台视角与供应商视角；日期参数为 startDate/endDate。",
        },
        {
            "key": "inventory",
            "title": "仓储与库存",
            "tools": [
                "query_current_inventory",
                "list_inventory_warnings",
                "search_store_in_out_records",
                "search_store_transfers",
            ],
            "note": "所有 GET 写/删接口已严格黑名单隔离；出入库与调拨日期参数为 startDate/endDate。",
        },
        {
            "key": "settlement_stats",
            "title": "结算与统计分析",
            "tools": [
                "search_settlement_bills",
                "query_purchase_statistics",
                "query_purchase_sale_summary",
            ],
            "note": (
                "search_settlement_bills 为验收单维度对账/结算账单（/settlement/*，startDate/endDate）；"
                "query_purchase_statistics 使用 deliveryStartDate/deliveryEndDate；"
                "query_purchase_sale_summary 支持 searchDate（YYYY-MM 或 YYYY-MM-DD）。"
            ),
        },
    ],
    "key_entities": {
        "deptId": "项目/学校/餐厅/部门编码，来源于 list_warehouses_and_depts",
        "storeId": "仓库编码，来源于 list_warehouses_and_depts",
        "ingredientId": "食材主数据编码，来源于 list_ingredients",
        "supplierId": "供应商编码，来源于 list_suppliers",
    },
    "common_dict_types": list(COMMON_DICT_TYPES),
    "flow": "采购计划 -> 大宗采购订单 -> 配送计划 -> 验收单 -> 入库/出库 -> 验收对账结算单",
}


def register_resources(server: MCPServer, services: RuntimeServices) -> None:
    @server.resource(
        "supplychain://schema/domains",
        name="supplychain_domains_schema",
        description="供应链业务域、主键关联、大宗/零星采购模式、历史命名交叉说明与常用字典索引。",
        mime_type="application/json",
    )
    async def get_domains_schema() -> str:
        payload = {
            **DOMAIN_SCHEMA_DOC,
            "env": services.settings.scm_env,
            "enabled_domains": services.settings.enabled_domain_list,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.resource(
        "supplychain://dict/{dict_type}",
        name="supplychain_dict",
        description="查询 RuoYi 业务字典状态码与中文标签映射（如 purchase_order_status、sys_delivery_status）。",
        mime_type="application/json",
    )
    async def get_dict_resource(dict_type: str, ctx: Context | None = None) -> str:
        cleaned = dict_type.strip()
        if not _DICT_TYPE_RE.match(cleaned):
            return json.dumps(
                {
                    "ok": False,
                    "error": {
                        "code": "INVALID_PARAMS",
                        "message": "dict_type 仅允许字母、数字、下划线、冒号与连字符",
                    },
                },
                ensure_ascii=False,
            )
        path = f"/system/dict/data/type/{cleaned}"

        async def _run(token: str, user_ctx: object, trace_id: str) -> dict[str, object]:
            token_hash = getattr(user_ctx, "token_hash", "")
            cache_key = f"dict:{cleaned}"
            cached = services.hot_cache.get(token_hash, cache_key)
            if cached is not None:
                return build_detail_envelope(
                    cached,
                    mask_price=services.settings.scm_mask_price,
                    mask_phone=services.settings.scm_mask_phone,
                    max_response_bytes=services.settings.scm_max_response_bytes,
                    extra_meta={"dict_type": cleaned, "cache_hit": True},
                )
            body = await services.client.get_json(
                path, token, timeout_tier="detail", trace_id=trace_id
            )
            data = body.get("data")
            services.hot_cache.set(token_hash, cache_key, data)
            return build_detail_envelope(
                data,
                mask_price=services.settings.scm_mask_price,
                mask_phone=services.settings.scm_mask_phone,
                max_response_bytes=services.settings.scm_max_response_bytes,
                extra_meta={"dict_type": cleaned, "cache_hit": False},
            )

        envelope = await execute_read_tool(
            services,
            tool_name="resource:dict",
            primary_path=path,
            params={"dict_type": cleaned},
            ctx=ctx,
            action=_run,
        )
        return json.dumps(envelope, ensure_ascii=False)
