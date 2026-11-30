"""Milestone 5 tests: production security audit, cutover preflight drill, and backup workflow verification."""
from pathlib import Path

from backend.core.config import ROOT_DIR, Settings
from scripts.cutover_preflight import run_preflight


def test_security_audit_blocks_compromised_and_weak_config():
    legacy_secret = "y8t79Y" + "BtdO3lnInztvHnSqGPBBG8PGuSBStYReZ14GPsAASEJeyT6a7zseaqQOQK"
    bad_cfg = Settings(
        _env_file=None,
        APP_ENV="production",
        SECRET_KEY=legacy_secret,
        DEFAULT_OPERATOR_PASS="Akshay@05",
        REQUIRE_AUTH=False,
        MONGODB_MAX_POOL_SIZE=25,
    )
    audit = bad_cfg.security_audit()
    assert audit["ok"] is False
    assert any("SECRET_KEY" in b for b in audit["blockers"])
    assert any("DEFAULT_OPERATOR_PASS" in b for b in audit["blockers"])
    assert any("REQUIRE_AUTH" in b for b in audit["blockers"])
    assert any("MONGODB_MAX_POOL_SIZE" in w for w in audit["warnings"])

    good_cfg = Settings(
        _env_file=None,
        APP_ENV="production",
        SECRET_KEY="A9$vK2mQ!xP8zL4nR7wT1cB6yH3jD5fG0sN",
        DEFAULT_OPERATOR_PASS="StrongVcePass#2026!",
        REQUIRE_AUTH=True,
        MONGODB_MAX_POOL_SIZE=10,
        CORS_ORIGINS=["https://vce-xi.vercel.app"],
    )
    good_audit = good_cfg.security_audit()
    assert good_audit["ok"] is True
    assert good_audit["blockers"] == []
    assert good_audit["warnings"] == []


def test_cutover_preflight_shadow_drill_and_live_gate(temp_db):
    hardened = Settings(
        _env_file=None,
        APP_ENV="production",
        SECRET_KEY="A9$vK2mQ!xP8zL4nR7wT1cB6yH3jD5fG0sN",
        DEFAULT_OPERATOR_PASS="StrongVcePass#2026!",
        REQUIRE_AUTH=True,
        MONGODB_MAX_POOL_SIZE=10,
        CORS_ORIGINS=["https://vce-xi.vercel.app"],
    )

    shadow = run_preflight(
        mode="shadow",
        source_type="sqlite",
        sqlite_path=temp_db,
        target_db="vce_shadow_ci",
        target_settings=hardened,
    )
    assert shadow["ready_for_cutover"] is True, f"Shadow preflight blockers: {shadow['blockers']}"
    assert shadow["checks"]["mongo_ping"]["ok"] is True
    assert shadow["checks"]["validation"]["passed"] is True
    assert shadow["checks"]["backup_drill"]["ok"] is True

    live_missing_uri = run_preflight(
        mode="live",
        source_type="sqlite",
        sqlite_path=temp_db,
        target_settings=hardened,
    )
    assert live_missing_uri["ready_for_cutover"] is False
    assert any("MONGODB_URI" in b for b in live_missing_uri["blockers"])


def test_backup_and_ci_workflows_and_runbook_present():
    backup_yml = (ROOT_DIR / ".github" / "workflows" / "mongo-backup.yml").read_text(encoding="utf-8")
    assert "mongodump" in backup_yml
    assert "--gzip" in backup_yml
    assert "cron:" in backup_yml

    ci_yml = (ROOT_DIR / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pytest -v tests/" in ci_yml
    assert "verify_project.py" in ci_yml

    runbook = Path(ROOT_DIR / "docs" / "migration" / "03-cutover-runbook.md").read_text(encoding="utf-8")
    assert "cutover_preflight.py" in runbook
    assert "Rollback" in runbook
