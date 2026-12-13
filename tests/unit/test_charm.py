# Copyright 2021 dwellir
# See LICENSE file for licensing details.

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from charms.dwellir_observability.v0.machine_observability import (
    MACHINE_OBSERVABILITY_SCHEMA_VERSION_V1,
    MACHINE_OBSERVABILITY_SCHEMA_VERSION_V2,
    MachineObservabilityPayload,
    SourceTopology,
    build_machine_observability_payload,
)
from requests.exceptions import Timeout

from charm import PolkadotCharm
from core.managers import WorkloadType
from core.service_args import ServiceArgs


def test_actions_yaml_declares_get_session_key_with_owner_action():
    actions_yaml = Path("actions.yaml").read_text()

    assert "get-session-key-with-owner:" in actions_yaml
    assert "address:" in actions_yaml
    assert "required: [ address ]" in actions_yaml


def test_get_session_key_with_owner_action_returns_session_keys_and_proof():
    action_results = {}
    logs = []
    requested_owners = []

    def set_results(*, results: dict) -> None:
        action_results.update(results)

    event = SimpleNamespace(
        params={"address": "owner-address"},
        log=lambda message: logs.append(message),
        set_results=set_results,
        fail=lambda message: (_ for _ in ()).throw(AssertionError(message)),
    )
    session_key = "0x" + "".join(f"{i:02x}" * 32 for i in range(1, 7))
    proof = "0x" + "99" * 64
    wrapper = SimpleNamespace(get_session_key_with_owner=lambda owner: requested_owners.append(owner) or (session_key, proof))
    charm = SimpleNamespace(config={}, rpc_urls=lambda: [])

    with (
        patch("charm.ss58_decode", return_value="aa" * 32),
        patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")),
        patch("charm.PolkadotRpcWrapper", return_value=wrapper),
    ):
        PolkadotCharm._on_get_session_key_with_owner_action(charm, event)

    assert logs == ["Getting new session key with ownership proof through RPC..."]
    assert requested_owners == ["0x" + "aa" * 32]
    assert action_results["session-keys-merged"] == session_key
    assert action_results["proof"] == proof
    assert action_results["session-key-0"] == "0x" + "01" * 32
    assert action_results["session-key-5"] == "0x" + "06" * 32


def test_has_valid_client_config_allows_single_source():
    charm = SimpleNamespace(
        config={
            "binary-url": "",
            "docker-tag": "",
            "snap-name": "polkadot",
        }
    )

    assert PolkadotCharm._has_valid_client_config(charm) is True


def test_has_valid_client_config_rejects_multiple_sources():
    charm = SimpleNamespace(
        config={
            "binary-url": "https://example.invalid/polkadot",
            "docker-tag": "v1.0.0",
            "snap-name": "",
        }
    )

    assert PolkadotCharm._has_valid_client_config(charm) is False


def test_machine_observability_payload_contains_generic_sources():
    payload = build_machine_observability_payload(
        service_name="snap.polkadot.polkadot.service",
        charm_name="polkadot",
    )

    assert isinstance(payload, MachineObservabilityPayload)
    assert payload.schema_version == MACHINE_OBSERVABILITY_SCHEMA_VERSION_V1
    assert payload.charm_name == "polkadot"
    assert payload.systemd_units == ["snap.polkadot.polkadot.service"]
    assert payload.journal_match_expressions == []
    assert payload.metrics_endpoints[0].model_dump(mode="json") == {
        "targets": ["localhost:9615"],
        "path": "/metrics",
        "scheme": "http",
        "interval": "",
        "timeout": "",
        "tls": {},
    }
    assert payload.log_files == []


def test_machine_observability_payload_serializes_to_relation_shape():
    payload = build_machine_observability_payload(
        service_name="snap.polkadot.polkadot.service",
        charm_name="polkadot",
    )

    assert payload.model_dump(mode="json") == {
        "schema_version": 1,
        "charm_name": "polkadot",
        "source_topology": None,
        "systemd_units": ["snap.polkadot.polkadot.service"],
        "journal_match_expressions": [],
        "metrics_endpoints": [
            {
                "targets": ["localhost:9615"],
                "path": "/metrics",
                "scheme": "http",
                "interval": "",
                "timeout": "",
                "tls": {},
            }
        ],
        "log_files": [],
    }


def test_machine_observability_payload_serializes_custom_metrics_port():
    payload = build_machine_observability_payload(
        service_name="snap.polkadot.polkadot.service",
        charm_name="polkadot",
        metrics_port="19615",
    )

    assert payload.metrics_endpoints[0].targets == ["localhost:19615"]


def test_machine_observability_payload_serializes_to_v2_relation_shape():
    payload = build_machine_observability_payload(
        service_name="snap.polkadot.polkadot.service",
        charm_name="polkadot",
        source_topology=SourceTopology(
            model="alloy-sub-e2e-20260419",
            model_uuid="uuid-1",
            application="polkadot",
            unit="polkadot/0",
            charm_name="polkadot",
        ),
    )

    assert payload.model_dump(mode="json") == {
        "schema_version": MACHINE_OBSERVABILITY_SCHEMA_VERSION_V2,
        "charm_name": "polkadot",
        "source_topology": {
            "model": "alloy-sub-e2e-20260419",
            "model_uuid": "uuid-1",
            "application": "polkadot",
            "unit": "polkadot/0",
            "charm_name": "polkadot",
        },
        "systemd_units": ["snap.polkadot.polkadot.service"],
        "journal_match_expressions": [],
        "metrics_endpoints": [
            {
                "targets": ["localhost:9615"],
                "path": "/metrics",
                "scheme": "http",
                "interval": "",
                "timeout": "",
                "tls": {},
            }
        ],
        "log_files": [],
    }


def test_publish_machine_observability_uses_charm_metadata_and_runtime_service_name():
    published = {}

    charm = SimpleNamespace(
        config={
            "service-args": "",
            "snap-name": "",
        },
        _stored=SimpleNamespace(snap_name=None),
        meta=SimpleNamespace(name="polkadot"),
        app=SimpleNamespace(name="polkadot"),
        unit=SimpleNamespace(name="polkadot/0"),
        model=SimpleNamespace(name="alloy-sub-e2e-20260419", uuid="uuid-1"),
        machine_observability_provider=SimpleNamespace(publish=lambda payload: published.update(payload)),
    )
    charm._source_topology = lambda: PolkadotCharm._source_topology(charm)
    charm._build_machine_observability_payload = lambda: PolkadotCharm._build_machine_observability_payload(charm)

    PolkadotCharm._publish_machine_observability(charm)

    assert published["charm_name"] == "polkadot"
    assert published["source_topology"].application == "polkadot"
    assert published["systemd_units"] == ["polkadot.service"]


def test_publish_machine_observability_uses_snap_service_name_when_snap_configured():
    published = {}

    charm = SimpleNamespace(
        config={
            "service-args": "",
            "snap-name": "polkadot",
        },
        _stored=SimpleNamespace(snap_name=None),
        meta=SimpleNamespace(name="polkadot"),
        app=SimpleNamespace(name="polkadot"),
        unit=SimpleNamespace(name="polkadot/0"),
        model=SimpleNamespace(name="alloy-sub-e2e-20260419", uuid="uuid-1"),
        machine_observability_provider=SimpleNamespace(publish=lambda payload: published.update(payload)),
    )
    charm._source_topology = lambda: PolkadotCharm._source_topology(charm)
    charm._build_machine_observability_payload = lambda: PolkadotCharm._build_machine_observability_payload(charm)

    PolkadotCharm._publish_machine_observability(charm)

    assert published["systemd_units"] == ["snap.polkadot.polkadot.service"]


def test_build_machine_observability_payload_uses_snap_service_name_when_configured():
    charm = SimpleNamespace(
        config={"service-args": "", "snap-name": "polkadot"},
        _stored=SimpleNamespace(snap_name=None),
        meta=SimpleNamespace(name="polkadot"),
        app=SimpleNamespace(name="polkadot"),
        unit=SimpleNamespace(name="polkadot/0"),
        model=SimpleNamespace(name="alloy-sub-e2e-20260419", uuid="uuid-1"),
    )
    charm._source_topology = lambda: PolkadotCharm._source_topology(charm)

    payload = PolkadotCharm._build_machine_observability_payload(charm)

    assert payload.charm_name == "polkadot"
    assert payload.schema_version == MACHINE_OBSERVABILITY_SCHEMA_VERSION_V2
    assert payload.source_topology is not None
    assert payload.source_topology.application == "polkadot"
    assert payload.source_topology.unit == "polkadot/0"
    assert payload.systemd_units == ["snap.polkadot.polkadot.service"]


def test_build_machine_observability_payload_uses_snap_instance_name_when_configured():
    charm = SimpleNamespace(
        app=SimpleNamespace(name="foo-bar"),
        config={
            "service-args": "--chain polkadot --rpc-port 9933 --prometheus-port 19615",
            "snap-name": "polkadot",
        },
        _stored=SimpleNamespace(snap_name=None),
        meta=SimpleNamespace(name="polkadot"),
        model=SimpleNamespace(name="test-model", uuid="test-uuid"),
        unit=SimpleNamespace(name="foo-bar/0"),
    )
    charm._source_topology = lambda: PolkadotCharm._source_topology(charm)

    payload = PolkadotCharm._build_machine_observability_payload(charm)

    assert payload.systemd_units == ["snap.polkadot_db7329d5a3.polkadot.service"]
    assert payload.source_topology.application == "foo-bar"
    assert payload.metrics_endpoints[0].targets == ["localhost:19615"]


def test_prometheus_port():
    cases = [
        ("--chain polkadot --rpc-port 9933", "9615"),
        ("--chain polkadot --rpc-port 9933 --prometheus-port 19615", "19615"),
        ("--chain=polkadot --rpc-port=9933 --prometheus-port=19616", "19616"),
    ]

    for service_args, expected in cases:
        config = {
            "service-args": service_args,
            "data-dir": "",
            "chain-spec-url": "",
            "local-relaychain-spec-url": "",
            "wasm-runtime-url": "",
            "docker-tag": "",
            "binary-url": "",
            "snap-name": "polkadot",
        }
        assert ServiceArgs(config, {}).prometheus_port == expected


def test_service_args_with_chain_spec_url_does_not_download_chain_spec():
    config = {
        "service-args": "--chain polkadot --rpc-port 9933",
        "data-dir": "",
        "chain-spec-url": "https://example.invalid/chain-spec.json",
        "local-relaychain-spec-url": "",
        "wasm-runtime-url": "",
        "docker-tag": "",
        "binary-url": "",
        "snap-name": "polkadot",
    }

    with patch("core.utils.download_util.download_chain_spec") as download_chain_spec:
        service_args = ServiceArgs(config, {})

    download_chain_spec.assert_not_called()
    assert "--chain /var/snap/polkadot/common/spec/chain-spec.json" in service_args.service_args_string


class _FakeWorkload:
    def __init__(self, running=True):
        self.running = running
        self.restart_calls = 0
        self.start_calls = 0
        self.set_service_args_calls = 0
        self.configure_calls = 0
        self.configure_kwargs = {}
        self.install_calls = 0
        self.uninstall_calls = 0
        self.stop_calls = 0

    def get_type(self):
        return WorkloadType.SNAP

    def is_service_running(self, iterations=1):
        return self.running

    def is_service_started(self, iterations):
        return self.running or self.start_calls > 0

    def service_args_differ_from_disk(self, argument_string):
        return False

    def set_service_args(self, service_args):
        self.set_service_args_calls += 1

    def restart_service(self):
        self.restart_calls += 1

    def start_service(self):
        self.start_calls += 1

    def stop_service(self):
        self.stop_calls += 1

    def configure(self, **kwargs):
        self.configure_calls += 1
        self.configure_kwargs = kwargs

    def install(self):
        self.install_calls += 1

    def uninstall(self):
        self.uninstall_calls += 1

    def get_binary_version(self):
        return "1.0.0"


def _config_changed_charm(workload, stored):
    config = {
        "binary-url": "",
        "binary-sha256-url": "",
        "binary-archive-member": "",
        "docker-tag": "",
        "service-args": "--chain polkadot --rpc-port 9933",
        "data-dir": "",
        "chain-spec-url": "",
        "local-relaychain-spec-url": "",
        "wasm-runtime-url": "",
        "snap-revision": "123",
        "snap-channel": "latest/stable",
        "snap-hold": False,
        "snap-endure": False,
        "snap-name": "polkadot",
    }
    unit = SimpleNamespace(
        status=None,
        set_workload_version=lambda version: None,
    )
    charm = SimpleNamespace(
        config=config,
        _stored=stored,
        _workload=workload,
        unit=unit,
        rpc_urls=lambda: [],
        _refresh_advertised_ports=lambda metrics_port: None,
        _publish_machine_observability=lambda: None,
        update_status_simple=lambda: PolkadotCharm.update_status_simple(charm),
        _has_valid_client_config=lambda: PolkadotCharm._has_valid_client_config(charm),
        _get_client_type=lambda: "snap",
        _get_workload_version=lambda: workload.get_binary_version(),
    )
    charm._chain_spec_download_context = lambda: PolkadotCharm._chain_spec_download_context(charm)
    charm._download_configured_chain_specs = lambda chain_spec=True, local_relaychain_spec=True: PolkadotCharm._download_configured_chain_specs(
        charm,
        chain_spec=chain_spec,
        local_relaychain_spec=local_relaychain_spec,
    )
    return charm


def _stored_state(initial_start_pending=False):
    return SimpleNamespace(
        binary_url="",
        archive_member="",
        docker_tag="",
        service_args="--chain polkadot --rpc-port 9933",
        data_dir="",
        chain_spec_url="",
        local_relaychain_spec_url="",
        wasm_runtime_url="",
        snap_revision="123",
        snap_channel="latest/stable",
        snap_hold=False,
        snap_endure=False,
        snap_name="polkadot",
        initial_start_pending=initial_start_pending,
    )


def test_config_changed_noops_without_restarting_running_workload_when_config_unchanged():
    workload = _FakeWorkload(running=True)
    charm = _config_changed_charm(workload, _stored_state(initial_start_pending=False))
    event = SimpleNamespace(deferred=False, defer=lambda: setattr(event, "deferred", True))

    PolkadotCharm._on_config_changed(charm, event)

    assert event.deferred is False
    assert workload.set_service_args_calls == 0
    assert workload.restart_calls == 0
    assert workload.start_calls == 0


def test_config_changed_consumes_initial_start_pending_after_starting_workload():
    workload = _FakeWorkload(running=False)
    stored = _stored_state(initial_start_pending=True)
    charm = _config_changed_charm(workload, stored)
    event = SimpleNamespace(deferred=False, defer=lambda: setattr(event, "deferred", True))

    PolkadotCharm._on_config_changed(charm, event)

    assert event.deferred is False
    assert workload.start_calls == 1
    assert stored.initial_start_pending is False


def test_config_changed_downloads_chain_spec_when_url_changes():
    workload = _FakeWorkload(running=True)
    stored = _stored_state(initial_start_pending=False)
    charm = _config_changed_charm(workload, stored)
    charm.config["chain-spec-url"] = "https://example.invalid/chain-spec.json"
    event = SimpleNamespace(deferred=False, defer=lambda: setattr(event, "deferred", True))

    with patch("core.utils.download_util.download_chain_spec") as download_chain_spec:
        PolkadotCharm._on_config_changed(charm, event)

    download_chain_spec.assert_called_once_with(
        "https://example.invalid/chain-spec.json",
        "chain-spec.json",
        Path("/var/snap/polkadot/common/spec"),
        "root",
    )
    assert event.deferred is False
    assert stored.chain_spec_url == "https://example.invalid/chain-spec.json"
    assert workload.set_service_args_calls >= 1


def test_config_changed_downloads_chain_spec_for_url_and_target_changes():
    workload = _FakeWorkload(running=False)
    stored = _stored_state(initial_start_pending=False)
    stored.snap_name = "polkadot-parachain"
    charm = _config_changed_charm(workload, stored)
    charm.config["chain-spec-url"] = "https://example.invalid/chain-spec.json"
    event = SimpleNamespace(deferred=False, defer=lambda: setattr(event, "deferred", True))

    with patch("core.utils.download_util.download_chain_spec") as download_chain_spec:
        PolkadotCharm._on_config_changed(charm, event)

    assert download_chain_spec.call_count == 2
    download_chain_spec.assert_any_call("https://example.invalid/chain-spec.json", "chain-spec.json", Path("/var/snap/polkadot/common/spec"), "root")
    assert event.deferred is False


def test_archive_member_change_reinstalls_and_restarts_running_binary():
    workload = _FakeWorkload(running=True)
    workload.get_type = lambda: WorkloadType.BINARY
    stored = _stored_state()
    stored.binary_url = "https://example.invalid/release.tar.gz"
    charm = _config_changed_charm(workload, stored)
    charm.charm_dir = Path(".")
    charm.config.update({"binary-url": stored.binary_url, "binary-archive-member": "humanode-peer", "snap-name": ""})
    event = SimpleNamespace(deferred=False, defer=lambda: setattr(event, "deferred", True))

    PolkadotCharm._on_config_changed(charm, event)

    assert not event.deferred
    assert stored.archive_member == "humanode-peer"
    assert workload.configure_kwargs["archive_member"] == "humanode-peer"
    assert workload.install_calls == 1
    assert workload.restart_calls == 1

    PolkadotCharm._on_config_changed(charm, event)
    assert workload.install_calls == 1
    assert workload.restart_calls == 1


def _key_action_event(params):
    results, errors = {}, []
    return SimpleNamespace(params=params, log=lambda message: None, set_results=lambda **kwargs: results.update(kwargs["results"]), fail=errors.append), results, errors


def test_find_validator_reports_authority_and_missing_auxiliary_key():
    event, results, errors = _key_action_event({})
    charm = SimpleNamespace(config={}, rpc_urls=lambda: [])
    current = {"validator": "address", "authority_key": "0x01", "key_type": "aura", "session_key": "0x0102", "missing_keys": ["offchain_worker"]}
    with patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")), patch("charm.PolkadotRpcWrapper") as wrapper:
        wrapper.return_value.is_validating_this_era.return_value = current
        PolkadotCharm._on_find_validator_address_action(charm, event)
    assert not errors
    assert results["validator-address"] == "address"
    assert results["queued-missing-keys"] == ["offchain_worker"]
    assert "production is not checked" in results["message"]


@pytest.mark.parametrize("missing", [[], ["offchain_worker"], ["aura", "offchain_worker"]])
def test_legacy_next_era_action_reports_registration_and_readiness(missing):
    event, results, errors = _key_action_event({"address": "address"})
    charm = SimpleNamespace(config={}, rpc_urls=lambda: [])
    with patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")), patch("charm.PolkadotRpcWrapper") as wrapper:
        wrapper.return_value.is_validating_next_era.return_value = {"session_key": "0x01", "missing_keys": missing}
        PolkadotCharm._on_is_validating_next_era_action(charm, event)
    assert not errors
    assert results["registered"]
    assert results["all-keys-present"] == (not missing)
    assert results["missing-keys"] == missing
    assert "does not establish future election" in results["message"]


@pytest.mark.parametrize(
    "handler,params",
    [
        ("_on_find_validator_address_action", {}),
        ("_on_is_validating_next_era_action", {"address": "address"}),
        ("_on_has_session_key_action", {"key": "0x01"}),
        ("_on_insert_key_action", {"mnemonic": "secret", "address": "0x01", "key-type": "ofcw"}),
        ("_on_get_session_key_action", {}),
        ("_on_get_session_key_with_owner_action", {"address": "0x01"}),
    ],
)
def test_key_actions_fail_on_rpc_errors(handler, params):
    event, results, errors = _key_action_event(params)
    charm = SimpleNamespace(config={}, rpc_urls=lambda: [])
    with patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")), patch("charm.PolkadotRpcWrapper", side_effect=Timeout("RPC timed out")):
        getattr(PolkadotCharm, handler)(charm, event)
    assert not results
    assert errors == ["Node RPC operation failed: RPC timed out"]


@pytest.mark.parametrize(
    "outcome,expected",
    [
        (False, "Validating: No"),
        ({"missing_keys": ["offchain_worker"]}, "Validating: Yes, queued keys missing: offchain_worker"),
        ({"readiness_unknown": True}, "Validating: Yes, queued key readiness: Unknown"),
    ],
)
def test_status_distinguishes_authority_membership_and_queued_readiness(outcome, expected):
    with patch("charm.PolkadotRpcWrapper") as wrapper:
        wrapper.return_value.is_validating_this_era.return_value = outcome
        assert PolkadotCharm._validator_status_message("9933") == expected


def test_status_check_error_is_unknown_instead_of_no():
    with patch("charm.PolkadotRpcWrapper") as wrapper:
        wrapper.return_value.is_validating_this_era.side_effect = ValueError("unsupported runtime")
        assert PolkadotCharm._validator_status_message("9933") == "Validating: Unknown"


def test_start_validating_reports_rpc_failure_without_success_results():
    event, results, errors = _key_action_event({})
    secret = SimpleNamespace(get_content=lambda **kwargs: {"mnemonic": "test mnemonic"})
    charm = SimpleNamespace(config={"mnemonic-secret-id": "secret:test"}, rpc_urls=lambda: [], model=SimpleNamespace(get_secret=lambda **kwargs: secret))
    with patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")), patch("charm.PolkadotRpcWrapper") as wrapper:
        wrapper.return_value.set_session_key_on_chain.side_effect = Timeout("RPC timed out")
        PolkadotCharm._on_start_validating_action(charm, event)
    assert not results
    assert errors == ["Node RPC operation failed: RPC timed out"]


def test_start_validating_rejects_empty_mnemonic_before_calling_node():
    event, results, errors = _key_action_event({})
    secret = SimpleNamespace(get_content=lambda **kwargs: {})
    charm = SimpleNamespace(config={"mnemonic-secret-id": "secret:test"}, rpc_urls=lambda: [], model=SimpleNamespace(get_secret=lambda **kwargs: secret))
    with patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")), patch("charm.PolkadotRpcWrapper") as wrapper:
        PolkadotCharm._on_start_validating_action(charm, event)
        wrapper.assert_not_called()
    assert not results
    assert "nonempty 'mnemonic'" in errors[0]


@pytest.mark.parametrize("error", [Timeout("read timed out"), ValueError("system_health failed: boom")])
def test_update_status_survives_rpc_failure(error):
    charm = SimpleNamespace(
        _workload=SimpleNamespace(is_service_running=lambda: True),
        config={},
        rpc_urls=lambda: [],
        unit=SimpleNamespace(status=None),
    )
    with (
        patch("charm.time.sleep"),
        patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933", is_validator=False)),
        patch("charm.PolkadotRpcWrapper") as wrapper,
    ):
        wrapper.return_value.is_syncing.side_effect = error
        PolkadotCharm.update_status(charm, connection_attempts=2)

    assert charm.unit.status.message == "Service running but not responding to HTTP"


def test_get_node_info_reports_unresponsive_client():
    out = {}
    event = SimpleNamespace(set_results=lambda results: out.update(results))
    charm = MagicMock()
    with patch("charm.ServiceArgs", return_value=SimpleNamespace(rpc_port="9933")), patch("charm.PolkadotRpcWrapper") as wrapper:
        wrapper.return_value.get_block_height.side_effect = ValueError("chain_getHeader failed: boom")
        PolkadotCharm._on_get_node_info_action(charm, event)

    assert out["on-chain-info"] == "Unable to get a response from the client over HTTP"
