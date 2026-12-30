# mcp-sc

供应链系统 MCP Server（Phase 1 + Phase 1.5 独立适配层，显式白名单 18 个只读工具 + 2 个 Resource，供其他 Agent 通过 MCP 协议调用团餐供应链系统能力）。

- 文档：[docs/mcp-scm-plan.md](docs/mcp-scm-plan.md)｜接入指南：[docs/agent-integration.md](docs/agent-integration.md)
- 前端代码依据：`D:\workspace\yicheng\团餐\group-meal-web`
- 当前状态：已完成 18 个只读工具 + 2 个 Resource + 3 个标准化 Prompts + 按用户隔离热点缓存 + 反代 Host 白名单 + 端到端 HTTP 集成测试与黄金任务回归测试。

## 目录结构

```text
scripts/
└── verify_upstream.py      # Step 0 真实环境一键只读联调探针脚本
src/mcp_sc/
├── server.py               # MCP Server 入口（Streamable HTTP / stdio / /health）
├── config.py               # 环境强隔离配置（SCM_ENV 必填）
├── registry.py             # 显式白名单工具注册表与静态安全校验
├── client/
│   ├── http_client.py      # SupplyChainClient（Bearer 透传、tansParams、超时分级、错误翻译）
│   ├── ruoyi_params.py     # RuoYi tansParams 复刻、日期校验（params/start_end/delivery_start_end）与分页规范化
│   └── sanitizer.py        # 冗余字段剔除、脱敏、体量截断与统一响应包结构
├── middleware/
│   ├── auth.py             # Token 提取、SHA-256 哈希缓存与 /getInfo 校验（联动缓存逐出）
│   ├── cache.py            # 按用户 (token_hash) 隔离的热点只读 TTL 缓存
│   ├── guard.py            # 黑名单/危险路径断言、写工具成对校验与滑动窗口限流
│   └── audit.py            # 结构化 JSON 审计日志（不含明文 Token）
├── prompts/
│   └── workflows.py        # 3 个标准化作业 Prompts（缺货分析、延期排查、履约周报）
├── tools/                  # 5 大业务域（18 个只读工具）
│   ├── master_data.py      # 3 个主数据工具
│   ├── procurement.py      # 5 个采购与审批工具（含零星采购与审批进度）
│   ├── delivery_check.py   # 3 个配送与验收工具
│   ├── inventory.py        # 4 个仓储与库存工具
│   └── settlement_stats.py # 3 个结算与统计工具
└── resources/
    └── dicts.py            # 字典与业务域说明 Resource（含常用 dict_type 索引）
tests/                      # 参数编码、脱敏、白名单安全断言、探针与契约单测
```

## 环境安装

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## 配置说明

复制 `.env.example` 为 `.env`，并按实际环境修改：

- `SCM_ENV`：必填（`dev` / `stage` / `prod`），缺失时拒绝启动以防环境混用。
- `SCM_BASE_URL`：后端 `/prod-api` 地址。
- `SCM_AUTH_MODE`：生产推荐 `passthrough`（透传请求头 `Authorization: Bearer <token>`）；仅联调/只读巡检可使用 `static_token`。
- `SCM_MASK_PRICE` / `SCM_MASK_PHONE`：默认开启价格/成本/毛利与手机号脱敏。
- `SCM_HOT_CACHE_TTL`：热点主数据/字典按用户隔离短时缓存秒数（默认 `5`）。
- `SCM_ENFORCE_PERMISSIONS`：是否开启 RuoYi 权限字符二次校验（默认 `false`，待后端确认全量权限点映射后开启）。
- `MCP_STATELESS_HTTP` / `MCP_JSON_RESPONSE` / `MCP_ALLOWED_HOSTS`：多副本与 Nginx/K8s 内网域名反代部署配置，详见 [docs/agent-integration.md](docs/agent-integration.md)。

## Step 0 一键只读联调核对

```powershell
.\.venv\Scripts\python.exe scripts/verify_upstream.py `
  --base-url https://zhtctest.ectas.com.cn/prod-api `
  --token "<your-readonly-token>" `
  --out docs/step0-probe-report.md
```

说明：探针仅调用经过 `guard.validate_path_allowed` 校验的白名单只读 GET 接口（列表强制 `pageNum=1&pageSize=1`），输出脱敏后的顶层键名与样本键名，绝不回显或落盘明文 Token。

## 启动方式

Streamable HTTP（推荐远程 Agent 接入）：

```powershell
$env:SCM_ENV = "dev"
$env:SCM_BASE_URL = "https://zhtctest.ectas.com.cn/prod-api"
$env:MCP_TRANSPORT = "streamable-http"
.\.venv\Scripts\mcp-sc.exe
```

本地 CLI / stdio 调试：

```powershell
$env:SCM_ENV = "dev"
$env:SCM_BASE_URL = "https://zhtctest.ectas.com.cn/prod-api"
$env:SCM_AUTH_MODE = "static_token"
$env:SCM_STATIC_TOKEN = "<your-test-token>"
$env:MCP_TRANSPORT = "stdio"
.\.venv\Scripts\mcp-sc.exe
```

## 运行单测

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## 自动部署与 CI/CD（方案 A）

推送到 `main` 分支后自动执行 GitHub Actions 测试门禁、纯源码打包、SSH 上传、软链原子切换、服务重启、`/health` 健康检查与失败自动回滚。

- 部署与 GitHub Secrets 配置指南：[deploy/DEPLOY.md](deploy/DEPLOY.md)
- 工作流：[ci.yml](.github/workflows/ci.yml)、[deploy.yml](.github/workflows/deploy.yml)
- 服务端脚本与模板：[apply_release.sh](deploy/apply_release.sh)、[mcp-sc.service](deploy/mcp-sc.service)、[nginx-mcp-sc.conf.example](deploy/nginx-mcp-sc.conf.example)、[prod.env.example](deploy/prod.env.example)
