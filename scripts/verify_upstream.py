r"""Step 0 真实测试环境一键只读联调探针脚本。

特性：
- 仅探测白名单只读 GET 接口，探测前强制经过 guard.validate_path_allowed 校验。
- 列表接口强制携带 pageNum=1&pageSize=1；大表/统计接口默认携带近 7 天日期及当月 searchDate，防无条件全表扫超时。
- 自动剥离 --token 中多余的 Bearer 前缀与首尾空白。
- CLI 模式实时向 stderr 输出探测进度，遇网络/超时瞬时抖动自动重试 1 次。
- 输出经 sanitizer 脱敏后的顶层键名与首条样本字段名，绝不输出明文 Token。

用法示例：
  .\.venv\Scripts\python.exe scripts/verify_upstream.py --base-url https://tc.gromeal.cn/prod-api --token "<your-readonly-token>" --out docs/step0-probe-report.md
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from mcp_sc.client.ruoyi_params import tans_params
from mcp_sc.client.sanitizer import now_cst_iso, sanitize_value
from mcp_sc.middleware.guard import SecurityPolicyError, validate_path_allowed

_CST = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class ProbeTarget:
    name: str
    path: str
    params: dict[str, Any]
    timeout: float = 15.0


def normalize_token(raw: str) -> str:
    """去除首尾空白及多余的 'Bearer ' 前缀（忽略大小写）。"""
    cleaned = raw.strip()
    if cleaned.lower().startswith("bearer "):
        cleaned = cleaned[7:].strip()
    return cleaned


def build_default_targets(now_dt: datetime | None = None) -> tuple[ProbeTarget, ...]:
    """构建带近 7 天日期与当月 searchDate 的默认只读探测清单。"""
    today = (now_dt or datetime.now(tz=_CST)).date()
    start_7d = (today - timedelta(days=7)).isoformat()
    end_today = today.isoformat()
    cur_month = today.strftime("%Y-%m")
    page1 = {"pageNum": 1, "pageSize": 1}
    page1_start_end = {**page1, "startDate": start_7d, "endDate": end_today}
    page1_delivery = {**page1, "deliveryStartDate": start_7d, "deliveryEndDate": end_today}

    return (
        ProbeTarget("auth:getInfo", "/getInfo", {}, timeout=10.0),
        ProbeTarget("list_ingredients(master)", "/report/ingredients/listv2", dict(page1)),
        ProbeTarget("list_ingredients(group)", "/commodity/ingredient/list", dict(page1)),
        ProbeTarget("list_suppliers(platform)", "/supplier/list", dict(page1)),
        ProbeTarget("list_suppliers(dept)", "/supplier/dept/list", dict(page1)),
        ProbeTarget("list_warehouses", "/store/allStoreList", {}),
        ProbeTarget("list_depts", "/report/form/purchase/getDeptSearchList", {}),
        ProbeTarget("search_purchase_plans", "/commodity/purchasePlan/list", dict(page1)),
        ProbeTarget("search_purchase_orders", "/commodity/purchaseOrder/list", dict(page1)),
        ProbeTarget(
            "search_minor_purchase_orders",
            "/commodity/offerPrice/offerPriceOrder/list",
            dict(page1),
        ),
        ProbeTarget("get_approval_progress(todo)", "/oa/myTask/todoTaskList", dict(page1)),
        ProbeTarget("search_delivery_plans(platform)", "/delivery/plan/list", dict(page1_start_end)),
        ProbeTarget(
            "search_delivery_plans(supplier)",
            "/supplier/delivery/plan/list",
            dict(page1_start_end),
        ),
        ProbeTarget("search_check_orders", "/check/order/list", dict(page1_start_end)),
        ProbeTarget("query_current_inventory", "/store-current/findByPage", dict(page1)),
        ProbeTarget("list_inventory_warnings", "/store-warn/findByPage", dict(page1)),
        ProbeTarget("search_store_in_records", "/in-store/findByPage", dict(page1_start_end)),
        ProbeTarget("search_store_out_records", "/out-store/findByPage", dict(page1_start_end)),
        ProbeTarget(
            "search_store_transfers",
            "/store/transfer/findByPage",
            dict(page1_start_end),
        ),
        ProbeTarget("search_settlement_bills", "/settlement/findByPage", dict(page1_start_end)),
        ProbeTarget(
            "query_purchase_statistics(ingredient)",
            "/commodity/purchaseStatistics/ingredientPurchase",
            dict(page1_delivery),
            timeout=30.0,
        ),
        ProbeTarget(
            "query_purchase_sale_summary(purchase)",
            "/report/form/purchase/getSummarizingList",
            {**page1, "searchDate": cur_month},
            timeout=30.0,
        ),
        ProbeTarget(
            "resource:dict(purchase_order_status)",
            "/system/dict/data/type/purchase_order_status",
            {},
            timeout=10.0,
        ),
    )


DEFAULT_TARGETS: tuple[ProbeTarget, ...] = build_default_targets()


@dataclass(frozen=True)
class ProbeResult:
    name: str
    path: str
    status: str
    biz_code: int | str | None
    elapsed_ms: float
    top_keys: list[str]
    sample_keys: list[str]
    note: str = ""


def _extract_keys(body: dict[str, Any]) -> tuple[list[str], list[str]]:
    top_keys = sorted(str(k) for k in body.keys())
    sample: Any = None
    rows = body.get("rows")
    data = body.get("data")
    if isinstance(rows, list) and rows:
        sample = rows[0]
    elif isinstance(data, list) and data:
        sample = data[0]
    elif isinstance(data, dict):
        sample = data
    if isinstance(sample, dict):
        cleaned = sanitize_value(sample, mask_price=True, mask_phone=True)
        if isinstance(cleaned, dict):
            return top_keys, sorted(str(k) for k in cleaned.keys())
    return top_keys, []


async def probe_targets(
    base_url: str,
    token: str,
    *,
    targets: tuple[ProbeTarget, ...] | None = None,
    timeout_override: float | None = None,
    retries: int = 1,
    verbose: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ProbeResult]:
    """执行只读探测并返回结构化结果（绝不保存或返回明文 token）。"""
    clean_base = base_url.strip().rstrip("/")
    clean_token = normalize_token(token)
    active_targets = targets if targets is not None else build_default_targets()
    total = len(active_targets)
    max_attempts = max(1, 1 + max(0, retries))
    headers = {
        "Authorization": f"Bearer {clean_token}",
        "Accept": "application/json",
    }
    results: list[ProbeResult] = []

    def _emit_progress(idx: int, res: ProbeResult) -> None:
        if verbose:
            print(
                f"[{idx}/{total}] {res.name} -> {res.status} ({res.elapsed_ms:.1f}ms)",
                file=sys.stderr,
                flush=True,
            )

    async with httpx.AsyncClient(transport=transport) as client:
        for idx, target in enumerate(active_targets, start=1):
            try:
                validate_path_allowed(target.path)
            except SecurityPolicyError as exc:
                res = ProbeResult(
                    name=target.name,
                    path=target.path,
                    status="BLOCKED",
                    biz_code=None,
                    elapsed_ms=0.0,
                    top_keys=[],
                    sample_keys=[],
                    note=str(exc),
                )
                results.append(res)
                _emit_progress(idx, res)
                continue

            qs = tans_params(target.params)
            url = f"{clean_base}{target.path}" + (f"?{qs}" if qs else "")
            req_timeout = httpx.Timeout(timeout_override or target.timeout)

            resp: httpx.Response | None = None
            elapsed_ms = 0.0
            last_fail_status = "ERROR"
            last_fail_note = ""

            for attempt in range(1, max_attempts + 1):
                start = time.monotonic()
                try:
                    resp = await client.get(url, headers=headers, timeout=req_timeout)
                    elapsed_ms = (time.monotonic() - start) * 1000.0
                    break
                except httpx.TimeoutException:
                    elapsed_ms = (time.monotonic() - start) * 1000.0
                    last_fail_status = "TIMEOUT"
                    last_fail_note = f"请求超时（重试 {attempt - 1} 次）" if attempt > 1 else "请求超时"
                except httpx.RequestError as exc:
                    elapsed_ms = (time.monotonic() - start) * 1000.0
                    last_fail_status = "ERROR"
                    last_fail_note = type(exc).__name__

            if resp is None:
                res = ProbeResult(
                    name=target.name,
                    path=target.path,
                    status=last_fail_status,
                    biz_code=None,
                    elapsed_ms=round(elapsed_ms, 1),
                    top_keys=[],
                    sample_keys=[],
                    note=last_fail_note,
                )
                results.append(res)
                _emit_progress(idx, res)
                continue

            if resp.status_code == 401:
                res = ProbeResult(
                    name=target.name,
                    path=target.path,
                    status="AUTH_EXPIRED",
                    biz_code=401,
                    elapsed_ms=round(elapsed_ms, 1),
                    top_keys=[],
                    sample_keys=[],
                    note="HTTP 401",
                )
                results.append(res)
                _emit_progress(idx, res)
                continue
            if resp.status_code == 403:
                res = ProbeResult(
                    name=target.name,
                    path=target.path,
                    status="FORBIDDEN",
                    biz_code=403,
                    elapsed_ms=round(elapsed_ms, 1),
                    top_keys=[],
                    sample_keys=[],
                    note="HTTP 403",
                )
                results.append(res)
                _emit_progress(idx, res)
                continue

            try:
                body = resp.json()
            except ValueError:
                res = ProbeResult(
                    name=target.name,
                    path=target.path,
                    status="ERROR",
                    biz_code=resp.status_code,
                    elapsed_ms=round(elapsed_ms, 1),
                    top_keys=[],
                    sample_keys=[],
                    note="非 JSON 响应",
                )
                results.append(res)
                _emit_progress(idx, res)
                continue

            if not isinstance(body, dict):
                res = ProbeResult(
                    name=target.name,
                    path=target.path,
                    status="ERROR",
                    biz_code=resp.status_code,
                    elapsed_ms=round(elapsed_ms, 1),
                    top_keys=[],
                    sample_keys=[],
                    note="响应非对象",
                )
                results.append(res)
                _emit_progress(idx, res)
                continue

            biz_code = body.get("code", resp.status_code)
            top_keys, sample_keys = _extract_keys(body)
            if biz_code == 401:
                status = "AUTH_EXPIRED"
            elif biz_code == 403:
                status = "FORBIDDEN"
            elif biz_code in (200, None):
                status = "OK"
            else:
                status = "ERROR"
            msg = "" if status == "OK" else str(body.get("msg") or "")[:120]
            res = ProbeResult(
                name=target.name,
                path=target.path,
                status=status,
                biz_code=biz_code,
                elapsed_ms=round(elapsed_ms, 1),
                top_keys=top_keys,
                sample_keys=sample_keys,
                note=msg,
            )
            results.append(res)
            _emit_progress(idx, res)
    return results


def render_markdown_report(base_url: str, results: list[ProbeResult]) -> str:
    """生成不含明文 Token 的 Markdown 联调核对报告。"""
    ok_count = sum(1 for r in results if r.status == "OK")
    lines = [
        "# Step 0 供应链只读接口联调核对报告",
        "",
        f"- 探测时间：{now_cst_iso()}",
        f"- 目标网关：`{base_url.rstrip('/')}`",
        f"- 通过统计：**{ok_count} / {len(results)}** 接口返回 OK",
        "- 安全说明：所有探测均为白名单只读 GET（列表强制 `pageNum=1&pageSize=1`，大表/统计带近 7 天日期及当月 `searchDate`），报告不含任何 Token 明文或敏感值。",
        "",
        "| 工具/检查项 | 路径 | 状态 | 业务码 | 耗时(ms) | 顶层键名 | 首条样本键名（已脱敏） | 备注 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        top = ", ".join(r.top_keys) if r.top_keys else "-"
        sample = ", ".join(r.sample_keys[:20]) if r.sample_keys else "-"
        note = r.note.replace("|", "\\|") if r.note else "-"
        lines.append(
            f"| `{r.name}` | `{r.path}` | `{r.status}` | `{r.biz_code}` | {r.elapsed_ms:.1f} | {top} | {sample} | {note} |"
        )
    return "\n".join(lines) + "\n"


def _load_dotenv_value(key: str) -> str | None:
    env_path = Path(".env")
    if not env_path.exists():
        return None
    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            return v.strip().strip('"').strip("'") or None
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Step 0 供应链只读接口联调探针")
    parser.add_argument(
        "--base-url",
        default=os.getenv("SCM_BASE_URL") or _load_dotenv_value("SCM_BASE_URL"),
        help="供应链后端 /prod-api 地址（默认读取 SCM_BASE_URL 或 .env）",
    )
    parser.add_argument(
        "--token",
        default=os.getenv("SCM_STATIC_TOKEN") or _load_dotenv_value("SCM_STATIC_TOKEN"),
        help="只读测试 Token（自动剥离 Bearer 前缀；绝不会回显或写入报告）",
    )
    parser.add_argument("--timeout", type=float, default=None, help="覆盖默认单接口超时（秒）")
    parser.add_argument("--retries", type=int, default=1, help="网络/超时瞬时抖动重试次数（默认 1）")
    parser.add_argument("--quiet", action="store_true", help="关闭实时逐条进度输出")
    parser.add_argument("--out", default=None, help="可选：输出 Markdown 报告文件路径")
    args = parser.parse_args(argv)

    if not args.base_url:
        print("错误：缺少 --base-url 或 SCM_BASE_URL", file=sys.stderr)
        return 2
    if not args.token:
        print("错误：缺少 --token 或 SCM_STATIC_TOKEN", file=sys.stderr)
        return 2

    results = asyncio.run(
        probe_targets(
            args.base_url,
            args.token,
            timeout_override=args.timeout,
            retries=args.retries,
            verbose=not args.quiet,
        )
    )
    report = render_markdown_report(args.base_url, results)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report, encoding="utf-8")
        print(f"报告已写入: {out_path}")
    else:
        print(report)
    return 0 if all(r.status == "OK" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
