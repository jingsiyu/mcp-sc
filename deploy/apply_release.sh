#!/usr/bin/env bash
# 服务器端原子发布脚本（方案 A：systemd / 宝塔原生 + 软链原子切换）。
# 用法：
#   正向发布：apply_release.sh <package.tar.gz> <expected_sha256> <stamp> <git_sha> [env_file]
#   手动回滚：apply_release.sh --rollback [release_dir_name]
set -Eeuo pipefail

APP_DIR="${APP_DIR:-/www/wwwroot/mcp-sc}"
SERVICE_NAME="${SERVICE_NAME:-mcp-sc}"
HEALTH_URL="${HEALTH_URL:-http://127.0.0.1:8001/health}"
RESTART_CMD="${RESTART_CMD:-}"
PYTHON_BIN="${PYTHON_BIN:-}"
KEEP_RELEASES="${KEEP_RELEASES:-5}"
LOCK_FILE="${LOCK_FILE:-/tmp/mcp-sc-deploy.lock}"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-20}"

RELEASES_DIR="${APP_DIR}/releases"
SHARED_DIR="${APP_DIR}/shared"
CURRENT_LINK="${APP_DIR}/current"
VENV_DIR="${SHARED_DIR}/.venv"
ENV_FILE="${SHARED_DIR}/.env"
DEPS_STAMP="${SHARED_DIR}/.deps.sha256"

PREV_RELEASE=""
ENV_BACKUP=""
SWITCHED=0
ROLLBACK_MODE=0

log()  { printf '[mcp-sc-deploy] %s\n' "$*"; }
warn() { printf '[mcp-sc-deploy][WARN] %s\n' "$*" >&2; }
die()  { printf '[mcp-sc-deploy][FAIL] %s\n' "$*" >&2; exit 1; }

ensure_build_backend() {
  if ! "${VENV_DIR}/bin/python" -c "import setuptools.build_meta" >/dev/null 2>&1; then
    log "共享虚拟环境缺少 setuptools 构建后端，自动补装..."
    "${VENV_DIR}/bin/python" -m pip install --disable-pip-version-check "setuptools>=68.0"
  fi
}

detect_python() {
  if [ -n "${PYTHON_BIN}" ]; then
    [ -x "${PYTHON_BIN}" ] || die "PYTHON_BIN 不可执行：${PYTHON_BIN}"
    printf '%s\n' "${PYTHON_BIN}"
    return
  fi
  local candidate
  for candidate in \
    /www/server/pyporject_evn/versions/3.13.*/bin/python3 \
    /www/server/pyporject_evn/versions/3.12.*/bin/python3 \
    /www/server/pyporject_evn/versions/3.11.*/bin/python3 \
    /www/server/pyporject_evn/versions/*/bin/python3 \
    "$(command -v python3.13 2>/dev/null || true)" \
    "$(command -v python3.12 2>/dev/null || true)" \
    "$(command -v python3.11 2>/dev/null || true)" \
    "$(command -v python3 2>/dev/null || true)"; do
    if [ -n "${candidate}" ] && [ -x "${candidate}" ]; then
      printf '%s\n' "${candidate}"
      return
    fi
  done
  die "未找到可用的 Python 3.11+ 解释器，请通过 PYTHON_BIN 指定。"
}

restart_service() {
  if [ -n "${RESTART_CMD}" ]; then
    log "执行自定义重启命令..."
    bash -lc "${RESTART_CMD}"
  elif [ "$(id -u)" -eq 0 ]; then
    log "执行 systemctl restart ${SERVICE_NAME}..."
    systemctl restart "${SERVICE_NAME}"
  else
    log "执行 sudo -n systemctl restart ${SERVICE_NAME}..."
    sudo -n systemctl restart "${SERVICE_NAME}"
  fi
}

check_health_once() {
  local body
  body="$(curl -fsS --max-time 3 "${HEALTH_URL}" 2>/dev/null)" || return 1
  local py
  py="${VENV_DIR}/bin/python"
  if [ ! -x "${py}" ]; then
    py="$(command -v python3)"
  fi
  printf '%s' "${body}" | "${py}" -c '
import json, sys
data = json.load(sys.stdin)
ok = data.get("status") == "ok" and int(data.get("tool_count") or 0) >= 1
raise SystemExit(0 if ok else 1)
'
}

wait_healthy() {
  local i
  for i in $(seq 1 "${HEALTH_TIMEOUT_SECONDS}"); do
    if check_health_once; then
      log "健康检查通过（第 ${i}s）：${HEALTH_URL}"
      return 0
    fi
    sleep 1
  done
  return 1
}

restore_env() {
  if [ -n "${ENV_BACKUP}" ] && [ -f "${ENV_BACKUP}" ]; then
    cp -f "${ENV_BACKUP}" "${ENV_FILE}"
    chmod 600 "${ENV_FILE}"
    log "已恢复旧版 ${ENV_FILE}"
  fi
}

rollback_to_prev() {
  if [ -z "${PREV_RELEASE}" ] || [ ! -d "${PREV_RELEASE}" ]; then
    warn "无可用历史版本，跳过自动切回。"
    return 1
  fi
  warn "开始自动回滚至 ${PREV_RELEASE}..."
  ln -sfn "${PREV_RELEASE}" "${CURRENT_LINK}"
  ensure_build_backend || true
  "${VENV_DIR}/bin/python" -m pip install --no-deps --no-build-isolation --disable-pip-version-check "${PREV_RELEASE}" >/dev/null 2>&1 || true
  restart_service || true
  if wait_healthy; then
    warn "自动回滚成功，服务已恢复至 ${PREV_RELEASE}"
  else
    warn "自动回滚后健康检查仍未通过，请立即人工排查 journalctl -u ${SERVICE_NAME}"
  fi
}

on_exit() {
  local code=$?
  trap - ERR EXIT
  if [ "${code}" -ne 0 ] && [ "${ROLLBACK_MODE}" -eq 0 ]; then
    warn "发布失败（退出码 ${code}）"
    restore_env
    if [ "${SWITCHED}" -eq 1 ]; then
      rollback_to_prev || true
    fi
  fi
  if [ -n "${ENV_BACKUP}" ] && [ -f "${ENV_BACKUP}" ]; then
    rm -f "${ENV_BACKUP}"
  fi
  exit "${code}"
}

cleanup_old_releases() {
  local keep="${KEEP_RELEASES}"
  if [ "${keep}" -lt 1 ]; then
    keep=1
  fi
  local current_real
  current_real="$(readlink -f "${CURRENT_LINK}" 2>/dev/null || true)"
  mapfile -t all_dirs < <(find "${RELEASES_DIR}" -mindepth 1 -maxdepth 1 -type d | sort -r)
  local count=0
  local dir
  for dir in "${all_dirs[@]}"; do
    count=$((count + 1))
    if [ "${count}" -le "${keep}" ]; then
      continue
    fi
    if [ -n "${current_real}" ] && [ "$(readlink -f "${dir}")" = "${current_real}" ]; then
      continue
    fi
    log "清理过期版本：${dir}"
    rm -rf "${dir}"
  done
}

# 加锁防止并发发布冲突
mkdir -p "${RELEASES_DIR}" "${SHARED_DIR}"
exec 9>"${LOCK_FILE}"
flock -w 60 9 || die "获取发布锁超时：${LOCK_FILE}"

trap on_exit ERR EXIT

if [ "${1:-}" = "--rollback" ]; then
  ROLLBACK_MODE=1
  target_name="${2:-}"
  if [ -n "${target_name}" ]; then
    TARGET_DIR="${RELEASES_DIR}/${target_name}"
  else
    current_real="$(readlink -f "${CURRENT_LINK}" 2>/dev/null || true)"
    TARGET_DIR=""
    while IFS= read -r d; do
      if [ "$(readlink -f "${d}")" != "${current_real}" ]; then
        TARGET_DIR="${d}"
        break
      fi
    done < <(find "${RELEASES_DIR}" -mindepth 1 -maxdepth 1 -type d | sort -r)
  fi
  [ -n "${TARGET_DIR}" ] && [ -d "${TARGET_DIR}" ] || die "未找到可回滚的历史版本目录。"
  log "手动回滚到：${TARGET_DIR}"
  ln -sfn "${TARGET_DIR}" "${CURRENT_LINK}"
  ensure_build_backend
  "${VENV_DIR}/bin/python" -m pip install --no-deps --no-build-isolation --disable-pip-version-check "${TARGET_DIR}" >/dev/null
  restart_service
  wait_healthy || die "回滚后健康检查未通过！"
  log "回滚完成。"
  exit 0
fi

PACKAGE="${1:-}"
EXPECTED_SHA="${2:-}"
STAMP="${3:-}"
GIT_SHA="${4:-unknown}"
INCOMING_ENV="${5:-}"

[ -n "${PACKAGE}" ] && [ -f "${PACKAGE}" ] || die "发布包不存在：${PACKAGE}"
[ -n "${EXPECTED_SHA}" ] || die "缺少预期 sha256。"
[ -n "${STAMP}" ] || die "缺少发布时间戳。"

ACTUAL_SHA="$(sha256sum "${PACKAGE}" | awk '{print $1}')"
[ "${ACTUAL_SHA}" = "${EXPECTED_SHA}" ] || die "发布包 sha256 校验失败：期望 ${EXPECTED_SHA}，实际 ${ACTUAL_SHA}"

SHORT_SHA="${GIT_SHA:0:7}"
RELEASE_DIR="${RELEASES_DIR}/${STAMP}-${SHORT_SHA}"
[ ! -e "${RELEASE_DIR}" ] || die "目标版本目录已存在：${RELEASE_DIR}"

log "解压发布包到 ${RELEASE_DIR}"
mkdir -p "${RELEASE_DIR}"
tar -xzf "${PACKAGE}" -C "${RELEASE_DIR}"

# 初始化共享虚拟环境
if [ ! -x "${VENV_DIR}/bin/python" ]; then
  BASE_PY="$(detect_python)"
  log "首次初始化虚拟环境：${VENV_DIR}（基于 ${BASE_PY}）"
  "${BASE_PY}" -m venv "${VENV_DIR}"
  "${VENV_DIR}/bin/python" -m pip install --upgrade pip "setuptools>=68.0" --disable-pip-version-check
fi

# 安装或增量更新项目依赖
NEW_DEPS_SHA="$(sha256sum "${RELEASE_DIR}/pyproject.toml" | awk '{print $1}')"
OLD_DEPS_SHA=""
if [ -f "${DEPS_STAMP}" ]; then
  OLD_DEPS_SHA="$(cat "${DEPS_STAMP}")"
fi

if [ "${NEW_DEPS_SHA}" = "${OLD_DEPS_SHA}" ]; then
  log "依赖清单未变化，仅更新 mcp-sc 源码包（跳过重复下载依赖）"
  ensure_build_backend
  "${VENV_DIR}/bin/python" -m pip install --no-deps --no-build-isolation --disable-pip-version-check "${RELEASE_DIR}"
else
  log "检测到 pyproject.toml 变更，执行完整依赖安装"
  "${VENV_DIR}/bin/python" -m pip install --disable-pip-version-check "${RELEASE_DIR}"
  ensure_build_backend
  printf '%s' "${NEW_DEPS_SHA}" > "${DEPS_STAMP}"
fi

# 备份当前发布脚本到 shared 目录，便于后续离线手动回滚
SCRIPT_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
if [ "${SCRIPT_SRC}" != "${SHARED_DIR}/apply_release.sh" ]; then
  cp -f "${SCRIPT_SRC}" "${SHARED_DIR}/apply_release.sh"
  chmod 755 "${SHARED_DIR}/apply_release.sh"
fi

# 安全更新共享 .env（先备份，失败自动还原；绝不打印内容）
if [ -n "${INCOMING_ENV}" ] && [ -f "${INCOMING_ENV}" ]; then
  if [ -f "${ENV_FILE}" ]; then
    ENV_BACKUP="$(mktemp)"
    cp -f "${ENV_FILE}" "${ENV_BACKUP}"
    chmod 600 "${ENV_BACKUP}"
  fi
  cp -f "${INCOMING_ENV}" "${ENV_FILE}"
  chmod 600 "${ENV_FILE}"
  log "已更新共享配置文件 ${ENV_FILE}"
fi

# 记录旧版本并原子切换软链
if [ -L "${CURRENT_LINK}" ] || [ -d "${CURRENT_LINK}" ]; then
  PREV_RELEASE="$(readlink -f "${CURRENT_LINK}" 2>/dev/null || true)"
fi
ln -sfn "${RELEASE_DIR}" "${CURRENT_LINK}"
SWITCHED=1
log "已原子切换 current -> ${RELEASE_DIR}"

restart_service
wait_healthy || die "新版本健康检查失败（${HEALTH_URL}）。"

cleanup_old_releases
log "发布完成：${STAMP}-${SHORT_SHA}"
