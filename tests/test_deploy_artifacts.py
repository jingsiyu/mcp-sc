from __future__ import annotations

from pathlib import Path

from mcp_sc.config import Settings

ROOT = Path(__file__).resolve().parent.parent


def _assert_lf_no_bom(path: Path) -> None:
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), f"{path} 不能包含 UTF-8 BOM"
    assert b"\r\n" not in raw, f"{path} 必须为纯 LF 换行"


def test_shell_service_and_workflow_eol_and_encoding() -> None:
    for rel in (
        "deploy/apply_release.sh",
        "deploy/mcp-sc.service",
        ".github/workflows/ci.yml",
        ".github/workflows/deploy.yml",
    ):
        p = ROOT / rel
        assert p.exists(), f"缺少文件: {rel}"
        _assert_lf_no_bom(p)


def test_workflows_have_required_sections() -> None:
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "\t" not in ci
    assert "workflow_call:" in ci
    assert "pytest -v" in ci

    deploy = (ROOT / ".github/workflows/deploy.yml").read_text(encoding="utf-8")
    assert "\t" not in deploy
    assert "concurrency:" in deploy
    assert "uses: ./.github/workflows/ci.yml" in deploy
    assert "PROD_ENV_B64" in deploy
    assert "PROD_RUN_USER" in deploy
    assert "_build_info.py" in deploy
    assert "StrictHostKeyChecking=yes" in deploy
    assert "apply_release.sh" in deploy

    script = (ROOT / "deploy/apply_release.sh").read_text(encoding="utf-8")
    assert "ensure_build_backend" in script
    assert "setuptools.build_meta" in script
    assert "link_shared_env" in script
    assert "sanitize_and_validate_env" in script
    assert "resolve_run_owner" in script
    assert 'chown -R "${RUN_USER}:${RUN_GROUP}" "$@"' in script
    assert 'chown "$@" "${RUN_USER}:${RUN_GROUP}"' not in script
    assert "--force-reinstall" in script
    assert "--no-cache-dir" in script
    assert "build_sha" in script
    assert 'HEALTH_BODY="${body}"' in script
    assert "json.load(sys.stdin)" not in script


def test_prod_env_example_validates_strict_prod_settings() -> None:
    env_path = ROOT / "deploy/prod.env.example"
    cfg = Settings(_env_file=env_path)  # type: ignore[call-arg]
    assert cfg.scm_env == "prod"
    assert cfg.scm_auth_mode == "passthrough"
    assert cfg.scm_mask_price is True
    assert cfg.scm_mask_phone is True
    assert cfg.mcp_transport == "streamable-http"
    assert cfg.mcp_host == "127.0.0.1"
    assert cfg.mcp_port == 8001
    assert cfg.mcp_stateless_http is True
    assert cfg.mcp_json_response is True
    assert len(cfg.allowed_host_list) >= 1


def test_settings_falls_back_to_parent_shared_env(tmp_path: Path, monkeypatch) -> None:
    for key in (
        "SCM_ENV",
        "SCM_BASE_URL",
        "SCM_AUTH_MODE",
        "SCM_STATIC_TOKEN",
        "MCP_PORT",
    ):
        monkeypatch.delenv(key, raising=False)

    shared_dir = tmp_path / "shared"
    current_dir = tmp_path / "current"
    shared_dir.mkdir()
    current_dir.mkdir()

    (shared_dir / ".env").write_text(
        "SCM_ENV=stage\n"
        "SCM_BASE_URL=https://stage.example.test/prod-api\n"
        "SCM_AUTH_MODE=passthrough\n"
        "MCP_PORT=8001\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(current_dir)
    cfg_shared = Settings()  # type: ignore[call-arg]
    assert cfg_shared.scm_env == "stage"
    assert cfg_shared.scm_base_url == "https://stage.example.test/prod-api"
    assert cfg_shared.mcp_port == 8001

    (current_dir / ".env").write_text(
        "SCM_ENV=dev\n"
        "SCM_BASE_URL=https://local.example.test/prod-api\n"
        "SCM_AUTH_MODE=passthrough\n"
        "MCP_PORT=8002\n",
        encoding="utf-8",
    )
    cfg_local = Settings()  # type: ignore[call-arg]
    assert cfg_local.scm_env == "dev"
    assert cfg_local.scm_base_url == "https://local.example.test/prod-api"
    assert cfg_local.mcp_port == 8002
