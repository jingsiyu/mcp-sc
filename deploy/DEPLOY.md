# 方案 A 自动部署指南（systemd / 宝塔原生 + 软链原子发布）

推送代码到 `main` 分支后，GitHub Actions 会自动执行：
`ci.yml`（全量 `pytest` 与安全黑名单断言） → `deploy.yml`（打包纯源码、SHA-256 校验、SSH 上传、软链原子切换、重启服务、健康检查与失败自动回滚）。

---

## 1. 服务器首次初始化（只需做一次）

以 Linux（含宝塔面板）为例，默认部署目录 `/www/wwwroot/mcp-sc`，运行用户 `www`，端口 `127.0.0.1:8001`：

```bash
# 1) 创建目录并授权给运行用户
mkdir -p /www/wwwroot/mcp-sc/releases /www/wwwroot/mcp-sc/shared
chown -R www:www /www/wwwroot/mcp-sc

# 2) 安装 systemd 服务（如使用宝塔 Python 项目管理器，可跳过此步并在 PROD_RESTART_CMD 配自定义重启命令）
cp deploy/mcp-sc.service /etc/systemd/system/mcp-sc.service
systemctl daemon-reload
systemctl enable mcp-sc

# 3) 若 PROD_USER 为非 root（推荐 www），仅授权免密重启 mcp-sc 单一服务
cat <<'EOF' > /etc/sudoers.d/mcp-sc-deploy
www ALL=(root) NOPASSWD: /bin/systemctl restart mcp-sc
EOF
chmod 440 /etc/sudoers.d/mcp-sc-deploy
```

Nginx 反代配置参考：[nginx-mcp-sc.conf.example](nginx-mcp-sc.conf.example)。注意：
- `proxy_set_header Host $http_host;` 必须与 `MCP_ALLOWED_HOSTS` 匹配，避免 `421 Invalid Host header`；
- `proxy_read_timeout 60s;` 覆盖统计接口 30s 超时。

---

## 2. 配置 GitHub Secrets

打开仓库：`https://github.com/jingsiyu/mcp-sc/settings/secrets/actions`

| Secret 名 | 必填 | 说明 |
| --- | --- | --- |
| `PROD_HOST` | 是 | 服务器 IP 或域名 |
| `PROD_USER` | 是 | 部署 SSH 用户名（推荐 `www`） |
| `PROD_PORT` | 否 | SSH 端口，默认 `22` |
| `PROD_SSH_PRIVATE_KEY_B64` | 是 | 部署专用私钥 Base64（也可用明文 `PROD_SSH_PRIVATE_KEY`） |
| `PROD_KNOWN_HOSTS_B64` | 是 | 服务器 SSH 指纹 Base64（也可用明文 `PROD_KNOWN_HOSTS`） |
| `PROD_ENV_B64` | 是 | 生产 `.env` 内容 Base64（基于 `deploy/prod.env.example` 修改） |
| `PROD_APP_DIR` | 否 | 默认 `/www/wwwroot/mcp-sc` |
| `PROD_RUN_USER` | 否 | 服务端运行用户（以 `root` 发布时自动对齐 `.env` 与版本目录属主，默认自动探测现有属主或 `www`） |
| `PROD_SERVICE_NAME` | 否 | 默认 `mcp-sc` |
| `PROD_HEALTH_URL` | 否 | 默认 `http://127.0.0.1:8001/health` |
| `PROD_RESTART_CMD` | 否 | 宝塔/非 systemd 环境可覆盖重启命令 |

### 生成 Base64 与指纹命令

Windows PowerShell：
```powershell
# 生成 PROD_ENV_B64（先复制并修改好 prod.env）
[Convert]::ToBase64String([IO.File]::ReadAllBytes("deploy\prod.env"))

# 生成 PROD_SSH_PRIVATE_KEY_B64
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$HOME\.ssh\id_ed25519_mcp_sc"))

# 获取服务器指纹（Linux/Git Bash 下执行）
ssh-keyscan -p 22 -H <PROD_HOST> | base64 -w 0
```

Linux：
```bash
base64 -w 0 deploy/prod.env
base64 -w 0 ~/.ssh/id_ed25519_mcp_sc
ssh-keyscan -p 22 -H <PROD_HOST> | base64 -w 0
```

---

## 3. 日常自动发布与跳过开关

- 正常推送 `main` 分支即自动跑测试并发布上线。
- 纯文档改动不想触发重启时，在 commit message 中包含 `[skip deploy]` 即可。
- 也可在 GitHub Actions 页面对 `deploy` 工作流点 **Run workflow** 手动重发布。
- 每次发布打包时会自动注入 `build_sha`（Git SHA），`apply_release.sh` 在健康检查阶段**强校验 `/health` 返回的 `build_sha`** 与本次发布一致，避免出现“Actions 成功但旧进程仍在运行”的假成功。

### 宝塔面板协同说明（避免 `.env` 权限与重复进程冲突）

- **推荐方式**：仅保留宝塔 Nginx 反代到 `127.0.0.1:8001`，**停掉宝塔「Python项目」里的 `mcp-sc` 项目**，改用仓库自带的 `deploy/mcp-sc.service`（原生 `systemd` 托管，开机自启 + 崩溃自动拉起 + 与自动部署天然打通）。
- **如继续保留宝塔「Python项目」托管**：请在 GitHub Secrets 中配置 `PROD_RESTART_CMD` 为宝塔实际重启命令（否则脚本仅会在未找到对应 `systemd` unit 时报错退出，绝不静默跳过）。
- 自动部署会同时做三重配置保障：清洗 BOM/CRLF 并用 `Settings(_env_file=...)` 静默预校验 → 自动对齐 `RUN_USER` 属主并保持 `chmod 600` → 建立 `current/.env -> ../shared/.env` 软链（且 `Settings` 本身也会兜底读取 `../shared/.env`）。

---

## 4. 手动回滚与排障

```bash
# 一键回滚到上一个历史版本
bash /www/wwwroot/mcp-sc/shared/apply_release.sh --rollback

# 指定回滚到某个具体版本目录
ls -lt /www/wwwroot/mcp-sc/releases
bash /www/wwwroot/mcp-sc/shared/apply_release.sh --rollback <版本目录名>

# 查看实时日志（审计 JSON 日志在此输出）
journalctl -u mcp-sc -f -n 100

# 本地健康检查
curl -fsS http://127.0.0.1:8001/health
```
