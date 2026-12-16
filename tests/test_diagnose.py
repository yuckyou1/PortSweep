import json
import os
import socket
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from threading import Event, Thread
from time import time

import pytest

from portsweep import (
    cli,
    diagnose_collect,
    diagnose_rules,
    docker,
    docker_resources,
    inventory,
    management,
    resource_view,
    resources,
)
from portsweep.diagnose_model import CATEGORIES, Capture, Observation, Thresholds
from portsweep.docker_resources import Detail, Record

GIB = 2**30
CREATED = "2025-04-07T08:30:00+00:00"


def endpoint(
    port,
    pid=42,
    *,
    created=100.0,
    address="127.0.0.1",
    status=inventory.OwnerStatus.VERIFIED,
):
    scope = (
        inventory.Scope.WILDCARD if address == "0.0.0.0" else inventory.Scope.LOOPBACK
    )
    process = (
        inventory.ProcessInfo(
            pid,
            created,
            "private-node\x1b[1m\u202e",
            sys.executable,
            "private-username",
            3 * GIB,
        )
        if pid
        else None
    )
    return inventory.Endpoint(
        "tcp",
        socket.AF_INET,
        address,
        port,
        pid,
        scope,
        inventory.Owner(status, process),
    )


def record(
    number,
    state="exited",
    *,
    project="private-project",
    service="frontend",
    health=None,
):
    row = Record(
        f"{number:064x}",
        f"private-container-{number}\x1b",
        "private-registry/frontend:fixture",
        state,
        project,
        service,
        CREATED,
        (
            docker.Mapping(
                "127.0.0.1",
                socket.AF_INET,
                inventory.Scope.LOOPBACK,
                20000 + number,
                3000,
                "tcp",
            ),
        ),
        False,
    )
    if health:
        return replace(
            row,
            detail=Detail(health, 3, CREATED, 1, CREATED, state),
            detail_status="available",
        )
    return row


def category(count, active, size, reclaimable):
    return {
        "count": count,
        "active": active,
        "reported_bytes": size,
        "reclaimable_bytes": reclaimable,
    }


def fixture_capture(mode="deep", categories=CATEGORIES):
    """Synthetic observations only. No host processes, network probes or Docker resources."""
    now = time()
    older = now - 1
    listeners = (
        endpoint(18411, 42, address="0.0.0.0"),
        endpoint(18412, 43),
        endpoint(18413, None, status=inventory.OwnerStatus.MISSING_PID),
    )
    ports = inventory.Inventory(
        listeners, older, "Partial", ("synthetic_partial_socket_visibility",)
    )
    raw = [record(i, project=None, service=None) for i in range(1, 545)]
    raw[:7] = [
        record(1, "restarting", project="HISABI", health="unhealthy"),
        record(2, "restarting"),
        record(3, "restarting"),
        record(4, "running", project="HISABI"),
        record(5, "running", project="Lumora"),
        record(6, "running", project="Lumora"),
        record(7, "running", project=None, service="api"),
    ]
    raw[7:15] = [record(i, "running", project=None, service=None) for i in range(8, 16)]
    lifecycle = diagnose_collect.LifecycleCapture(
        tuple(raw),
        details_requested=True,
        detail_attempted=64,
        detail_read=1,
        restart_changes=(
            diagnose_collect.RestartChange(raw[0].identifier, 2, 3, older, now),
        ),
    )
    scope = "private-project-root"
    developer = tuple(
        diagnose_collect.DevelopmentListener(row, "Node.js", scope)
        for row in listeners[:2]
    )
    samples = tuple(
        resources.ProcessSample(row.process, None, None, None) for row in listeners[:2]
    )
    group = resource_view.Group(
        "private-label",
        list(samples),
        resource_view.metrics(samples, memory=True, cpu=False, private=False),
        True,
    )
    host_disk = {
        "total_bytes": 500 * GIB,
        "available_bytes": 40 * GIB,
        "used_bytes": 460 * GIB,
        "used_percent": 92,
    }
    sources = {
        "sockets": Observation(
            "partial", diagnose_collect.SocketCapture(ports), older, ports.notes
        ),
        "development": Observation("available", (developer, 1), older),
        "memory": Observation(
            "available",
            {
                "physical": {
                    "total_bytes": 32 * GIB,
                    "available_bytes": 2 * GIB,
                }
            },
            older,
        ),
        "cpu": Observation(
            "available", {"used_percent": 98.0, "sample_seconds": 0.2}, older
        ),
        "filesystems": Observation(
            "available",
            {"volumes": [resources.Volume("volume-1", "private-path", host_disk)]},
            older,
        ),
        "processes": Observation(
            "available", resources.ProcessCapture(samples, {}), older
        ),
        "working_sets": Observation(
            "available", diagnose_collect.WorkingSets((group,), (group,), 1), older
        ),
        "docker_lifecycle": Observation(
            "partial" if mode == "deep" else "available",
            lifecycle
            if mode == "deep"
            else diagnose_collect.LifecycleCapture(
                tuple(
                    replace(row, detail=None, detail_status="not_requested")
                    for row in raw
                )
            ),
            older,
        ),
        "docker_storage": Observation(
            "available",
            {
                "images": category(165, 59, 133_900_000_000, 52_100_000_000),
                "containers": category(544, 15, 14_000_000_000, 4_000_000_000),
                "volumes": category(169, 92, 1_500_000_000, 0),
                "build_cache": category(455, 0, 54_690_000_000, 54_690_000_000),
            },
            older,
        ),
        "virtual_disk": Observation(
            "available",
            {
                "logical_file_bytes": round(223.93 * GIB),
                "reported_allocated_bytes": None,
                "active_disk_confidence": "unknown",
                "host_filesystem": host_disk,
            },
            older,
        ),
    }
    quick_skipped = {
        "development",
        "processes",
        "working_sets",
        "docker_storage",
        "virtual_disk",
    }
    for name in sources:
        if (
            diagnose_collect.SOURCE_CATEGORIES[name] not in categories
            or mode == "quick"
            and name in quick_skipped
        ):
            sources[name] = Observation(
                "skipped", limitations=("not_requested_in_mode",)
            )
    return Capture(older, now, sources)


def test_historical_fixture_produces_expected_findings_and_never_claims_disposability(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        diagnose_collect,
        "capture",
        lambda mode, categories, paths: fixture_capture(mode, categories),
    )
    assert cli.main(["diagnose", "--deep", "--expect-port", "18411", "--json"]) == 0
    stdout = capsys.readouterr().out
    payload = json.loads(stdout)
    assert payload["schema"] == "portsweep.diagnose" and payload["schema_version"] == 1
    by_rule = {item["rule_id"]: item for item in payload["findings"]}
    assert {
        "network.bind-conflict",
        "network.owner-unresolved",
        "dev.wildcard-listener",
        "dev.duplicate-listener",
        "system.memory-low",
        "system.cpu-sample-high",
        "storage.disk-threshold",
        "project.large-working-set",
        "docker.inactive-accumulation",
        "docker.restarting",
        "docker.restart-increase",
        "docker.unhealthy",
        "docker.preview-overlap",
        "docker.ambiguous-project",
        "docker.image-storage",
        "docker.build-cache-storage",
        "docker.writable-layer-storage",
        "docker.volumes-outside-active-count",
        "docker.virtual-disk-large",
        "docker.virtual-disk-host-capacity",
    } <= by_rule.keys()
    assert (
        by_rule["docker.inactive-accumulation"]["evidence"][0]["observations"][
            "observed_inactive"
        ]
        == 529
    )
    assert (
        by_rule["docker.restarting"]["evidence"][0]["observations"][
            "matching_containers"
        ]
        == 3
    )
    assert (
        by_rule["docker.image-storage"]["evidence"][0]["observations"]["reported_bytes"]
        == 133_900_000_000
    )
    assert (
        by_rule["docker.virtual-disk-large"]["evidence"][0]["observations"][
            "active_disk_confidence"
        ]
        == "unknown"
    )
    assert (
        by_rule["docker.virtual-disk-large"]["evidence"][0]["observations"][
            "allocated_bytes"
        ]
        is None
    )
    assert all(
        item["suggested_action"]["kind"] == "read_only_inspection"
        for item in payload["findings"]
    )
    assert all(
        item["id"].startswith("finding-") and item["evidence"][0]["source"]
        for item in payload["findings"]
    )
    assert all(
        secret not in stdout
        for secret in ("private-", "HISABI", "Lumora", "127.0.0.1", "0.0.0.0")
    )
    assert all(
        command.split()[1] not in {"kill", "cleanup", "free", "prune", "stop", "rm"}
        for command in (
            item["suggested_action"]["command"] for item in payload["findings"]
        )
    )
    assert "docker.restart-loop" not in by_rule


def test_findings_order_and_dedup_stable_with_filter(monkeypatch, capsys):
    capture = fixture_capture()
    first = diagnose_rules.evaluate(capture, Thresholds(), expected=((18411, "tcp"),))
    second = diagnose_rules.evaluate(
        capture, Thresholds(), expected=((18411, "tcp"), (18411, "tcp"))
    )
    assert first == second
    assert len({(item.rule_id, item.resources) for item in first}) == len(first)
    assert second[0].rule.severity == "warning"
    monkeypatch.setattr(diagnose_collect, "capture", lambda *a: capture)
    assert cli.main(["diagnose", "--deep", "--severity", "warning", "--json"]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["severity_summary"]["info"] > 0
    assert all(item["severity"] == "warning" for item in output["findings"])


def test_conflict_contract_uses_explicit_scope_and_does_not_flag_unrequested_shared_ports():
    now = time()
    v4 = endpoint(3000, 42, address="0.0.0.0")
    shared = endpoint(3000, 43, address="0.0.0.0")
    capture = fixture_capture("quick", ("network",))
    args = capture.sources
    args["sockets"] = Observation(
        "available",
        diagnose_collect.normalize_sockets(
            inventory.Inventory((v4, shared), now, "Available")
        ),
        now,
    )
    assert not any(
        item.rule_id.startswith("network.bind-")
        for item in diagnose_rules.evaluate(capture, Thresholds())
    )
    findings = diagnose_rules.evaluate(capture, Thresholds(), expected=((3000, "tcp"),))
    decision = next(
        item for item in findings if item.rule_id == "network.bind-ambiguous"
    )
    assert decision.evidence[0].observations["verified_instances"] == 2


def test_native_passive_expectation_against_owned_loopback_listener(
    monkeypatch, capsys
):
    original = inventory.collect
    inventory_read = None

    def collect_port(**kwargs):
        nonlocal inventory_read
        inventory_read = original(ports=frozenset({port}), **kwargs)
        return inventory_read

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        monkeypatch.setattr(inventory, "collect", collect_port)
        status = cli.main(
            [
                "diagnose",
                "--category",
                "network",
                "--expect-port",
                str(port),
                "--address",
                "127.0.0.1",
                "--json",
            ]
        )
        result = capsys.readouterr()
        raw = result.out
        report = json.loads(raw)
        rules = {item["rule_id"] for item in report["findings"]}
        assert inventory_read is not None
        if sys.platform == "darwin" and inventory_read.coverage == "Denied":
            assert status == 1
            assert report["coverage"]["sockets"]["status"] == "unavailable"
            assert "network.expectation-unassessed" in rules
            assert "network.bind-conflict" not in rules
        else:
            assert status == 0, result.err
            assert "network.bind-conflict" in rules
        assert "127.0.0.1" not in raw
        assert listener.fileno() != -1


def test_contradictory_and_reused_process_data_cannot_create_developer_owner():
    one = endpoint(10001, 42, created=10)
    two = endpoint(10002, 42, created=20)
    duplicate = replace(one, owner=inventory.Owner(inventory.OwnerStatus.DENIED))
    invalid = replace(one, port=70000)
    state = diagnose_collect.normalize_sockets(
        inventory.Inventory((one, two, duplicate, invalid), 100, "Available")
    )
    assert state.identity_issues == 2 and state.discarded == 2
    assert state.inventory.coverage == "Partial"
    assert all(
        row.process is None and row.owner.status == inventory.OwnerStatus.CHANGED
        for row in state.inventory.endpoints
    )


def test_restart_observations_require_comparable_creation_counter_and_time():
    now = time()
    one = record(1, health="healthy")
    more = replace(one, detail=replace(one.detail, restarts=5))
    replaced = replace(more, identifier="b" * 64)
    inconsistent = replace(
        more, detail=replace(more.detail, created="2025-06-07T08:30:00+00:00")
    )
    created_after = replace(
        one, detail=replace(one.detail, created="9999-01-01T00:00:00Z")
    )
    assert diagnose_collect.restart_changes((one,), (more,), now - 1, now)[0].after == 5
    assert not diagnose_collect.restart_changes((one,), (replaced,), now - 1, now)
    assert not diagnose_collect.restart_changes((one,), (inconsistent,), now - 1, now)
    assert not diagnose_collect.restart_changes((more,), (one,), now - 1, now)
    assert not diagnose_collect.restart_changes((one,), (more,), now + 1, now)
    assert not diagnose_collect.restart_changes((one, one), (more,), now - 1, now)
    assert not diagnose_collect.restart_changes(
        (created_after,), (created_after,), now - 1, now
    )


def test_stale_future_and_malformed_values_never_raise_resource_warning():
    frozen = fixture_capture("quick")
    sources = frozen.sources
    past = sources["memory"].observed
    sources["memory"] = replace(sources["memory"], observed=past - 40).current(
        frozen.finished
    )
    sources["cpu"] = replace(sources["cpu"], observed=frozen.finished + 100).current(
        frozen.finished
    )
    sources["filesystems"] = Observation("unsupported")
    found = {item.rule_id for item in diagnose_rules.evaluate(frozen, Thresholds())}
    assert "coverage.source-limited" in found
    assert (
        not {"system.memory-low", "system.cpu-sample-high", "storage.disk-threshold"}
        & found
    )
    assert sources["memory"].status == "stale" and sources["memory"].data is None
    assert sources["cpu"].status == "unavailable"
    sources["memory"] = Observation(
        "available",
        {"physical": {"total_bytes": 10, "available_bytes": float("nan")}},
        past,
    )
    sources["cpu"] = Observation(
        "available", {"used_percent": 95, "sample_seconds": None}, past
    )
    assert not {"system.memory-low", "system.cpu-sample-high"} & {
        item.rule_id for item in diagnose_rules.evaluate(frozen, Thresholds())
    }


def test_source_deadline_and_failure_preserve_other_collector_result():
    stopped = Event()

    def delayed(budget):
        budget.stop.wait(2)
        stopped.set()
        return Observation("available", "late", time())

    def fails(_budget):
        raise PermissionError("private daemon path")

    results = diagnose_collect._parallel(
        {
            "delayed": (0.05, delayed),
            "ready": (1, lambda b: Observation("available", "retained", time())),
            "denied": (1, fails),
        }
    )
    assert stopped.is_set()
    assert results["delayed"].status == "timed_out" and results["delayed"].data is None
    assert results["ready"].data == "retained"
    assert results["denied"].limitations == ("collector_query_failed",)


def test_dependent_enrichment_starts_while_unrelated_collector_waits():
    completed = Event()

    def storage(_):
        return Observation("available" if completed.wait(2) else "timed_out")

    def enrich(_, inputs):
        assert inputs["processes"].data == 42
        completed.set()
        return Observation("available", "enriched")

    result = diagnose_collect._parallel(
        {
            "storage": (3, storage),
            "processes": (3, lambda _: Observation("available", 42)),
        },
        followup=("enrichment", {"processes"}, 2, enrich),
    )
    assert result["storage"].status == "available"
    assert result["enrichment"].data == "enriched"


def test_remote_or_unavailable_docker_does_not_hide_other_sources(monkeypatch):
    monkeypatch.setenv("DOCKER_HOST", "tcp://remote.invalid:2375")
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setattr(docker, "_trusted_executable", lambda fs: Path(sys.executable))
    monkeypatch.setattr(
        docker, "_run", lambda *args, **kwargs: pytest.fail("unverified Docker launch")
    )
    monkeypatch.setattr(
        resources,
        "host_memory",
        lambda budget: resources.Section(
            "available",
            {"physical": {"total_bytes": 32 * GIB, "available_bytes": GIB}},
        ),
    )
    current = diagnose_collect.capture("quick", ("docker", "system"), ())
    assert current.sources["docker_lifecycle"].status == "unavailable"
    assert current.sources["docker_storage"].status == "skipped"
    names = {item.rule_id for item in diagnose_rules.evaluate(current, Thresholds())}
    assert {"docker.engine-unavailable", "system.memory-low"} <= names


def test_quick_is_read_only_and_never_calls_deep_collectors(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("quick used an expensive or destructive action")

    calls = []
    monkeypatch.setattr(management, "execute", forbidden)
    monkeypatch.setattr(management, "prepare", forbidden)
    monkeypatch.setattr(resources, "processes", forbidden)
    monkeypatch.setattr(docker_resources, "details", forbidden)
    monkeypatch.setattr(diagnose_collect, "_docker_storage", forbidden)
    monkeypatch.setattr(diagnose_collect, "_desktop", forbidden)

    @contextmanager
    def fake_query(**kwargs):
        def query(args, **limits):
            assert args[:2] == ["container", "ls"]
            calls.append(args[:2])
            return ""

        yield query

    monkeypatch.setattr(docker, "local_query", fake_query)
    assert cli.main(["diagnose", "--quick", "--category", "docker", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert not data["findings"] and calls == [["container", "ls"]]
    assert data["coverage"]["docker_storage"]["status"] == "skipped"


def test_category_filters_and_explain_do_not_collect_unselected_sources(
    monkeypatch, capsys
):
    def forbidden(*args, **kwargs):
        pytest.fail("unrelated collection")

    monkeypatch.setattr(docker, "local_query", forbidden)
    monkeypatch.setattr(inventory, "collect", forbidden)
    monkeypatch.setattr(
        resources,
        "host_memory",
        lambda budget: resources.Section(
            "available",
            {"physical": {"total_bytes": 100, "available_bytes": 9}},
        ),
    )
    assert (
        cli.main(
            [
                "diagnose",
                "--category",
                "system",
                "--memory-available-percent",
                "8",
                "--json",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert (
        payload["coverage"]["docker_lifecycle"]["status"]
        == payload["coverage"]["sockets"]["status"]
        == "skipped"
    )
    assert payload["thresholds"]["memory_available_percent"] == 8
    assert "system.memory-low" not in {item["rule_id"] for item in payload["findings"]}
    monkeypatch.setattr(diagnose_collect, "capture", forbidden)
    assert cli.main(["diagnose", "--explain", "docker.restarting", "--json"]) == 0
    explained = json.loads(capsys.readouterr().out)
    assert explained["schema"] == "portsweep.diagnose.rule"
    assert explained["rule_id"] == "docker.restarting"


@pytest.mark.parametrize(
    "args",
    [
        ("--quick", "--deep"),
        ("--disk-used-percent", "101"),
        ("--memory-available-percent", "nan"),
        ("--inactive-containers", "0"),
        ("--working-set-mib", "100"),
        ("--build-cache-gib", "1"),
        ("--category", "docker", "--expect-port", "3000"),
        ("--expect-port", "70000"),
        ("--address", "127.0.0.1"),
        ("--explain", "finding-2"),
        ("--explain", "system.memory-low", "--deep"),
        ("--category", "network", "--disk-path", "."),
    ],
)
def test_invalid_arguments(args):
    with pytest.raises(SystemExit) as error:
        cli.main(["diagnose", *args])
    assert error.value.code == 2


def test_unavailable_exit_and_keyboard_interrupt(monkeypatch, capsys):
    capture = fixture_capture("quick", ("docker",))
    capture.sources["docker_lifecycle"] = Observation("unavailable")
    monkeypatch.setattr(diagnose_collect, "capture", lambda *args: capture)
    assert cli.main(["diagnose", "--category", "docker", "--json"]) == 1
    result = capsys.readouterr()
    assert (
        json.loads(result.out)["findings"][0]["rule_id"] == "docker.engine-unavailable"
    )
    assert "No requested diagnostic source" in result.err

    def cancel(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(diagnose_collect, "capture", cancel)
    assert cli.main(["diagnose", "--json"]) == 130
    result = capsys.readouterr()
    assert not result.out and "interrupted" in result.err


def test_cross_thread_docker_cancellation_reaps_disposable_child(monkeypatch):
    actual = subprocess.Popen
    children = []
    should_cancel = Event()
    launched = Event()

    def start(*args, **kwargs):
        child = actual(*args, **kwargs)
        children.append(child)
        launched.set()
        return child

    monkeypatch.setattr(docker.subprocess, "Popen", start)

    def cancel():
        if launched.wait(2):
            should_cancel.set()

    worker = Thread(target=cancel, daemon=True)
    worker.start()
    with pytest.raises(docker.DockerError, match="cancelled"):
        docker._run(
            Path(sys._base_executable),
            ["-I", "-c", "import time; time.sleep(20)"],
            dict(os.environ),
            stop=should_cancel,
        )
    worker.join(2)
    assert len(children) == 1 and children[0].poll() is not None


def test_deep_docker_uses_read_only_commands_and_compares_matching_epoch(
    monkeypatch, capsys
):
    calls = []
    identifier = f"{1:064x}"

    @contextmanager
    def fake_query(*, budget, stop):
        def query(args, **limits):
            command = args[:2]
            calls.append(command)
            if command == ["container", "ls"]:
                row = dict.fromkeys(docker_resources.LIST_FIELDS, "")
                row.update(
                    id=identifier,
                    name="private-service",
                    state="restarting",
                    image="private-image",
                    created="2025-04-07 08:30:00 +0000 UTC",
                )
                return json.dumps(row)
            assert command == ["container", "inspect"] and args[-1] == identifier
            if len(calls) == 3:
                # Keep the synthetic observations distinct on coarse Windows clocks.
                Event().wait(0.03)
            return json.dumps(
                {
                    "id": identifier,
                    "state": "restarting",
                    "created": CREATED,
                    "started": CREATED,
                    "restarts": len(calls),
                    "health": "unhealthy",
                    "mount_count": 1,
                }
            )

        yield query

    monkeypatch.setattr(docker, "local_query", fake_query)
    assert cli.main(["diagnose", "--deep", "--category", "docker", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert calls == [
        ["container", "ls"],
        ["container", "inspect"],
        ["container", "inspect"],
    ]
    rules = {item["rule_id"]: item for item in payload["findings"]}
    assert (
        rules["docker.restart-increase"]["evidence"][0]["observations"][
            "observed_increase"
        ]
        == 1
    )
    assert rules["docker.unhealthy"]["severity"] == "warning"
    assert "private-service" not in json.dumps(payload)


def test_existing_routes_never_import_diagnostics(monkeypatch):
    script = """
import sys
from portsweep import cli, docker, inventory
docker.list_containers = lambda: ()
inventory.psutil.net_connections = lambda **kwargs: []
for args in (["scan"], ["docker", "--json"], ["system", "--memory"]):
    assert cli.main(args) == 0
assert not any(name.startswith("portsweep.diagnose_") for name in sys.modules)
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=20)
