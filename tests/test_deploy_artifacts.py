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
    assert "StrictHostKeyChecking=yes" in deploy
    assert "apply_release.sh" in deploy

    script = (ROOT / "deploy/apply_release.sh").read_text(encoding="utf-8")
    assert "ensure_build_backend" in script
    assert "setuptools.build_meta" in script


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
