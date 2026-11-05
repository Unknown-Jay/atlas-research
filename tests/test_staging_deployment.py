"""Static deploy-contract and security regression tests; Docker is tested in CI."""
from pathlib import Path
import os
import tempfile

import pytest

from scripts.staging_preflight import read_env, validate
from scripts.init_staging_env import initialize

ROOT = Path(__file__).resolve().parents[1]


def sample_env():
    return {"ATLAS_STAGING_IMAGE": "atlas-research:staging-local",
            "ATLAS_STAGING_PORT": "18080",
            "POSTGRES_PASSWORD": "separate-stage-password-01234567890",
            "ATLAS_API_TOKEN": "separate-stage-token-01234567890",
            "ATLAS_MONITORING_ENABLED": "0", "ATLAS_ALLOW_BILLABLE_LOOKUPS": "0"}


def test_preflight_accepts_isolated_local_env():
    assert validate(sample_env(), "local") == 18080


def test_remote_requires_digest_pinned_ghcr_image():
    env = sample_env()
    with pytest.raises(ValueError, match="sha256"):
        validate(env, "remote")
    assert validate(env, "remote", "ghcr.io/unknown-jay/atlas-research@sha256:" + "a"*64) == 18080
    with pytest.raises(ValueError, match="sha256"):
        validate(env, "remote", "ghcr.io/unknown-jay/atlas-research:latest")


@pytest.mark.parametrize("field", ["POSTGRES_PASSWORD", "ATLAS_API_TOKEN"])
def test_preflight_rejects_example_secrets_and_reuse(field):
    env = sample_env()
    env[field] = "replace_with_a_unique_password_1234"
    with pytest.raises(ValueError, match="Replace"):
        validate(env, "local")
    env = sample_env()
    with pytest.raises(ValueError, match="differ"):
        validate(env, "local", dev_env={field: env[field]})


@pytest.mark.parametrize("key,value", [("ATLAS_MONITORING_ENABLED","1"),
                                      ("ATLAS_ALLOW_BILLABLE_LOOKUPS","1"),
                                      ("ATLAS_HUNTER_API_KEY","live-key"),
                                      ("ATLAS_STAGING_PORT","80000")])
def test_preflight_rejects_unsafe_staging_configuration(key, value):
    env = sample_env()
    env[key] = value
    with pytest.raises(ValueError):
        validate(env, "local")


def test_preflight_rejects_world_readable_secret_file():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ".env.staging"
        path.write_text("ATLAS_API_TOKEN=test\n")
        if os.name == "posix":
            path.chmod(0o644)
            with pytest.raises(ValueError, match="chmod 600"):
                read_env(path)
        path.chmod(0o600)
        assert read_env(path) == {"ATLAS_API_TOKEN": "test"}


def test_staging_stack_is_isolated_and_not_public():
    compose = (ROOT / "deploy/compose.staging.yaml").read_text()
    assert '"127.0.0.1:${ATLAS_STAGING_PORT:-18080}:8000"' in compose
    assert "staging_postgres_data" in compose
    assert "ATLAS_REQUIRE_TOKEN: \"1\"" in compose
    assert compose.count('ATLAS_MONITORING_ENABLED: "0"') == 3
    assert 'ATLAS_ALLOW_BILLABLE_LOOKUPS: "0"' in compose
    assert "    ports:" in compose.split("  web:")[1]
    assert "    ports:" not in compose.split("  db:")[1].split("  web:")[0]
    assert "    build:" not in compose  # remote does not depend on local sources
    assert "    build:" in (ROOT / "deploy/compose.staging.local.yaml").read_text()


def test_secret_files_not_included_in_repo_or_docker_context():
    ignore = (ROOT / ".gitignore").read_text()
    dockerignore = (ROOT / ".dockerignore").read_text()
    for secret_file in (".env.staging", ".atlas-staging-image.env"):
        assert secret_file in ignore and secret_file in dockerignore


def test_workflows_are_explicitly_manual_for_remote_access():
    for filename in ("staging-deploy.yml", "staging-publish.yml"):
        contents = (ROOT / ".github/workflows" / filename).read_text()
        assert "workflow_dispatch:" in contents
        assert "github.ref == 'refs/heads/main'" in contents
        assert "on:\n  push:" not in contents
    remote = (ROOT / "scripts/staging_remote_deploy.sh").read_text()
    assert "pg_dump" in remote and "pg_restore --list" in remote
    assert "--no-build" in remote
    assert "--volumes" not in remote


def test_initializer_creates_private_independent_credentials_and_never_overwrites():
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / ".env.staging"
        initialize(path)
        content = read_env(path)
        assert validate(content, "local") == 18080
        assert content["POSTGRES_PASSWORD"] != content["ATLAS_API_TOKEN"]
        if os.name == "posix":
            assert path.stat().st_mode & 0o077 == 0
        before = path.read_bytes()
        with pytest.raises(FileExistsError):
            initialize(path)
        assert path.read_bytes() == before
