"""Static checks on docker-compose.prod.yml (Week 16, Q-CHECK).

The fresh-clone check found that `migrate`, `worker` and `analysis` exited at start-up:
every process loads the same settings, and API_ENV=prod refuses a missing UI_SECRET
(app/core/config.py), but only `api` was given one. These tests read the compose file as
data, so they need no Docker.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.prod.yml"


@pytest.fixture(scope="module")
def services() -> dict:
    data = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))  # resolves the <<: anchors
    return data["services"]


def _prod_app_services(services: dict) -> dict:
    return {
        name: svc
        for name, svc in services.items()
        if isinstance(svc.get("environment"), dict) and svc["environment"].get("API_ENV") == "prod"
    }


def test_the_app_services_run_in_prod_mode(services):
    assert set(_prod_app_services(services)) == {"migrate", "api", "worker", "analysis"}


def test_every_prod_process_gets_a_required_ui_secret(services):
    for name, svc in _prod_app_services(services).items():
        value = svc["environment"].get("UI_SECRET")
        assert value is not None, f"{name} has API_ENV=prod but no UI_SECRET"
        # ${UI_SECRET:?...} makes compose refuse to start without it; no default value allowed
        assert value.startswith("${UI_SECRET:?"), (
            f"{name}: UI_SECRET must be required, got {value!r}"
        )


def test_database_and_redis_publish_no_ports(services):
    for name in ("db", "redis"):
        assert "ports" not in services[name], f"{name} must not be reachable from the host"


def test_app_containers_are_read_only_and_drop_capabilities(services):
    for name in _prod_app_services(services):
        svc = services[name]
        assert svc.get("read_only") is True, name
        assert svc.get("cap_drop") == ["ALL"], name
        assert "no-new-privileges:true" in svc.get("security_opt", []), name
