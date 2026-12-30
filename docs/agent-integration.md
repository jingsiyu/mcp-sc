# 供应链 MCP Server 多 Agent 接入指南

本文档说明如何将 `mcp-sc` 接入 Dify、LangGraph、自研 Multi-Agent 或本地 CLI/IDE Agent。

---

## 1. Streamable HTTP 接入（生产推荐）

### 1.1 启动服务端

```powershell
$env:SCM_ENV = "dev"
$env:SCM_BASE_URL = "https://zhtctest.ectas.com.cn/prod-api"
$env:SCM_AUTH_MODE = "passthrough"
$env:MCP_TRANSPORT = "streamable-http"
$env:MCP_HOST = "0.0.0.0"
# 默认端口 8000；若与本地 RAG(8000) 同机共存，可改为 8001
$env:MCP_PORT = "8000"
# 多副本水平扩展部署建议开启无状态模式
$env:MCP_STATELESS_HTTP = "true"
# 供仅支持 JSON 响应的 HTTP 客户端直连时开启（兼容 SSE 的客户端可保持 false）
$env:MCP_JSON_RESPONSE = "true"
# 若通过 Nginx/K8s 内网域名反代访问，必须配置允许的 Host 白名单，避免 421 Misdirected Request
$env:MCP_ALLOWED_HOSTS = "scm-mcp.internal:8000,127.0.0.1:8000"

.\.venv\Scripts\mcp-sc.exe
```

健康检查：

```text
GET http://scm-mcp.internal:8000/health
```

### 1.2 请求头约定

所有调用 `/mcp` 的 Agent 必须携带：

| Header | 必填 | 说明 |
| --- | --- | --- |
| `Accept` | 是 | `application/json, text/event-stream` |
| `Authorization` | 是（`passthrough` 模式） | `Bearer <真实供应链用户Token>`，原样透传给 `/prod-api` |
| `X-Agent-Id` | 推荐 | Agent 标识（如 `procurement-assistant`、`fulfillment-bot`），用于审计与限流维度隔离 |

---

## 2. 本地 stdio 调试接入（仅限开发/只读巡检）

在桌面 Agent / IDE MCP 配置中使用以下 JSON（**严禁在 `SCM_ENV=prod` 下使用 `static_token`**）：

```json
{
  "mcpServers": {
    "mcp-sc": {
      "command": "D:\\workspace\\demo\\mcp-sc\\.venv\\Scripts\\mcp-sc.exe",
      "env": {
        "SCM_ENV": "dev",
        "SCM_BASE_URL": "https://zhtctest.ectas.com.cn/prod-api",
        "SCM_AUTH_MODE": "static_token",
        "SCM_STATIC_TOKEN": "<your-readonly-test-token>",
        "MCP_TRANSPORT": "stdio"
      }
    }
  }
}
```

---

## 3. 调用方集成示例

### 3.1 Python HTTP JSON-RPC 调用示例（`stateless_http=true` + `json_response=true`）

```python
import httpx

resp = httpx.post(
    "http://127.0.0.1:8000/mcp",
    headers={
        "Accept": "application/json, text/event-stream",
        "Authorization": "Bearer <supply-chain-user-token>",
        "X-Agent-Id": "buyer-agent",
    },
    json={
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "list_warehouses_and_depts",
            "arguments": {"kind": "all"},
        },
    },
    timeout=15.0,
)
print(resp.json())
```

### 3.2 Dify / LangGraph 接入要点

- **Dify**：在工具/MCP 管理中添加 Streamable HTTP 服务 `http://<host>:8000/mcp`，在鉴权配置中选择 Bearer Token 并注入当前会话用户的供应链 Token。
- **LangGraph**：通过 MCP 客户端在会话级 Header 中动态注入 `Authorization: Bearer <token>` 与 `X-Agent-Id`，禁止在图状态中硬编码全局高权限 Token。

---

## 4. 可用 Prompts 与 Resources

- **Prompts（3 个）**：
  - `shortage_replenishment_analysis`（缺货与补货分析）
  - `delayed_delivery_triage`（延期配送与验收差异排查）
  - `supplier_fulfillment_weekly_report`（供应商履约周报）
- **Resources（2 个）**：
  - `supplychain://schema/domains`（业务域、历史命名交叉说明、常用字典索引）
  - `supplychain://dict/{dict_type}`（实时查询 RuoYi 字典码表）

---

## 5. 常见错误码排查

| 错误现象 / 错误码 | 含义 | 处理建议 |
| --- | --- | --- |
| `HTTP 421 Invalid Host header` | 反代或内网域名未加入 DNS Rebinding 白名单 | 在服务端配置 `MCP_ALLOWED_HOSTS`（逗号分隔） |
| `AUTH_REQUIRED` | 请求头缺失 `Authorization: Bearer <token>` | 检查 Agent 是否透传了用户态 Bearer Token |
| `AUTH_EXPIRED` | Token 过期或已注销（已自动逐出鉴权与热点缓存） | 引导用户重新登录或刷新供应链 Token，禁止重试循环 |
| `FORBIDDEN` | 下游 403 或开启 `SCM_ENFORCE_PERMISSIONS=true` 时缺菜单权限 | 确认用户角色权限字符与数据范围 |
| `BUSINESS_WARNING` | 下游返回 `code=601` 业务提示 | 按 `message` / `hint` 调整查询参数 |
| `UPSTREAM_TIMEOUT` | 统计或列表接口超过分级超时（10/15/30s） | 缩小日期范围或降低 `page_size` |
| `RATE_LIMITED` | 超过 `(agent_id, user_name)` 每分钟限流阈值 | 降低调用频率或调大 `SCM_RATE_LIMIT_PER_MIN` |
