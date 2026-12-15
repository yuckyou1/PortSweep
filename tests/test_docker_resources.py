import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from portsweep import cli, docker, docker_desktop, docker_metrics, docker_resources

CREATED = "2026-04-07T08:30:00Z"
STARTED = "2026-04-07T09:30:00Z"


def container(number=1, **overrides):
    return {
        "id": f"{number:064x}",
        "name": f"preview-{number}",
        "image": "fixture/frontend:v1",
        "state": "running",
        "ports": f"127.0.0.1:{number + 20000}->80/tcp",
        "networks": "bridge",
        "project": "sample",
        "service": "web",
        "replica": "",
        "one_off": "False",
        "dependencies": "present",
        "created": "2026-04-07 08:30:00 +0000 UTC",
        **overrides,
    }


def inspection(identity, **overrides):
    return {
        "id": identity,
        "state": "running",
        "health": "healthy",
        "created": CREATED,
        "started": STARTED,
        "restarts": 2,
        "mount_count": 1,
        **overrides,
    }


def metric(identity, **overrides):
    return {
        "ID": identity,
        "CPUPerc": "152.3%",
        "MemUsage": "5.5MiB / 2GiB",
        "MemPerc": "0.27%",
        "NetIO": "45kB / 0B",
        "BlockIO": "12MB / 4KiB",
        "PIDs": "12",
        **overrides,
    }


def df(kind, total, active, size, reclaimable):
    return dict(
        zip(
            docker_metrics.STORAGE_FIELDS,
            (kind, total, active, size, reclaimable),
            strict=True,
        )
    )


def lines(items):
    return "\n".join(json.dumps(item) for item in items)


def source(monkeypatch, *, listing=(), storage=(), inspect=inspection, stats=metric):
    calls = []

    def query(args, **limits):
        calls.append((args, limits))
        if args[:2] == ["container", "ls"]:
            return lines(listing)
        if args[:2] == ["container", "inspect"]:
            return lines(inspect(identity) for identity in args[4:])
        if args[:2] == ["container", "stats"]:
            return lines(stats(identity) for identity in args[6:])
        if args[:2] == ["system", "df"]:
            return lines(storage)
        pytest.fail(f"unexpected command {args[:2]}")

    @contextmanager
    def local_query(**kwargs):
        assert kwargs["budget"] in (12.0, 20.0)
        yield query

    monkeypatch.setattr(docker, "local_query", local_query)
    return calls


@pytest.mark.parametrize("count", [544, 1000, 5000, 5001])
def test_large_lifecycle_inventory(count):
    raw = lines(
        container(i, state="exited" if i > 15 else "running", ports="")
        for i in range(1, count + 1)
    )
    records, truncated = docker_resources.listing(lambda *args, **kwargs: raw)
    assert len(records) == min(count, 5000)
    assert truncated == (count > 5000)
    assert len({row.identifier for row in records}) == len(records)
    assert records[0].created == "2026-04-07T08:30:00+00:00"


def test_historical_544_fixture_audit_and_batch_size(monkeypatch, capsys):
    data = [
        container(
            i,
            ports="",
            state=("restarting" if i in (2, 3) else "running") if i <= 15 else "exited",
            project="HISABI" if i % 2 else "Lumora",
        )
        for i in range(1, 545)
    ]
    calls = source(
        monkeypatch,
        listing=data,
        inspect=lambda key: inspection(
            key, state=data[int(key, 16) - 1]["state"], health="unhealthy"
        ),
    )
    assert cli.main(["docker", "audit", "--limit", "100", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "portsweep.docker.audit"
    assert payload["schema_version"] == 1
    assert payload["coverage"] == {
        "status": "available",
        "list_truncated": False,
        "containers_observed": 544,
    }
    assert payload["data"]["states"]["exited"] == 529
    assert payload["data"]["states"]["restarting"] == 2
    assert payload["data"]["displayed"] == 100
    assert set(row["restart_count"] for row in payload["data"]["containers"]) == {2}
    assert set(row["health"] for row in payload["data"]["containers"]) == {"unhealthy"}
    assert [len(args[4:]) for args, _ in calls[1:]] == [32, 32, 32, 4]


@pytest.mark.parametrize(
    "change", ["duplicate", "object", "field", "id", "ports", "oversized"]
)
def test_malformed_lifecycle_listing(change):
    row = container()
    raw = {
        "duplicate": lines((row, row)),
        "object": "[]",
        "field": lines((row | {"extra": "sensitive"},)),
        "id": lines((row | {"id": "--format"},)),
        "ports": lines((row | {"ports": "network.invalid:20000->80/tcp"},)),
        "oversized": lines((row | {"name": "x" * 1025},)),
    }[change]
    with pytest.raises(docker.DockerError):
        docker_resources.listing(lambda *a, **kw: raw)


def test_lifecycle_json_line_split_preserves_untrusted_unicode_control():
    raw = json.dumps(container(name="test\u0085label"), ensure_ascii=False) + "\n"
    records, _ = docker_resources.listing(lambda *a, **kw: raw)
    assert records[0].name == "test\u0085label"


def test_audit_redacts_local_values_and_sanitizes_terminal(monkeypatch, capsys):
    row = container(
        name="private\x1b[31m\u202e[bold]",
        image="private-registry/frontend",
        project="private-project",
        service="private-service",
        dependencies="private-dependencies",
        ports="192.0.2.11:3306->3306/tcp",
    )
    source(monkeypatch, listing=[row])
    assert cli.main(["docker", "audit", "--json"]) == 0
    rendered = capsys.readouterr().out
    assert all(
        secret not in rendered
        for secret in ("private", "192.0.2.11", row["id"], "[bold]")
    )
    item = json.loads(rendered)["data"]["containers"][0]
    assert item["published_bindings"] == [
        {
            "protocol": "tcp",
            "binding_scope": "Specific interface",
            "host_port": 3306,
            "target_port": 3306,
        }
    ]
    assert item["compose_dependencies_reported"]
    monkeypatch.setenv("COLUMNS", "30")
    assert cli.main(["docker", "audit", "--no-color"]) == 0
    terminal = capsys.readouterr().out
    assert "\x1b" not in terminal and "\u202e" not in terminal
    assert "\\x1b" in terminal and "[bold]" in terminal.replace("\n", "")


def test_changed_or_replaced_detail_never_enriches_audit(monkeypatch, capsys):
    source(
        monkeypatch,
        listing=[container()],
        inspect=lambda key: inspection(key, state="exited"),
    )
    assert cli.main(["docker", "audit", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["coverage"]["status"] == "partial"
    assert result["data"]["containers"][0]["detail_status"] == "changed"
    assert result["data"]["containers"][0]["restart_count"] is None
    source(monkeypatch, listing=[container()], inspect=lambda key: inspection("a" * 64))
    assert cli.main(["docker", "audit", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["data"]["containers"][0]["detail_status"] == "query_unavailable"


def test_historical_storage_fixture_keeps_reported_categories_separate(
    monkeypatch, capsys
):
    calls = source(
        monkeypatch,
        storage=[
            df("Images", "165", "59", "133.9GB", "62.4GB (46%)"),
            df("Containers", 544, 15, "4.5GiB", "2GiB (45%)"),
            df("Local Volumes", 169, 92, "2.1GB", "1.2GB (57%)"),
            df("Build Cache", 455, 0, "54.69GB", "54.69GB (100%)"),
        ],
    )
    assert cli.main(["docker", "storage", "--json"]) == 0
    assert [item[0][:2] for item in calls] == [["system", "df"]]
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["categories"]["images"]["reported_bytes"] == 133_900_000_000
    assert data["categories"]["containers"]["reported_bytes"] == 4_831_838_208
    assert data["categories"]["volumes"]["count"] == 169
    assert data["categories"]["build_cache"]["reclaimable_bytes"] == 54_690_000_000
    assert (
        data["host_physical_total_bytes"] is None and data["unique_image_bytes"] is None
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1KB", 1000),
        ("1kB", 1000),
        ("1KiB", 1024),
        (" 1.25 GiB ", 1342177280),
        ("0B", 0),
        ("0", None),
        ("1,2GB", None),
        ("-1GB", None),
        ("1.1gib", None),
        ("999999999999999999EiB", None),
    ],
)
def test_byte_unit_handling(value, expected):
    assert docker_metrics.bytes_reported(value) == expected


def test_missing_and_duplicated_storage_categories():
    raw = lines([df("Images", "1", "--", "0B", "N/A")])
    groups = docker_metrics.storage(lambda *args, **kwargs: raw)
    assert groups["volumes"] is None and groups["images"]["active"] is None
    assert groups["images"]["reported_bytes"] == 0
    with pytest.raises(docker.DockerError, match="duplicate"):
        docker_metrics.storage(lambda *args, **kwargs: raw + "\n" + raw)


def test_large_daemon_storage_categories_are_constant_size():
    images = [1_000_000 + index for index in range(5000)]
    volumes = [8192 * (index % 16) for index in range(10000)]
    raw = lines(
        [
            df("Images", len(images), 800, f"{sum(images)}B", "0B (0%)"),
            df("Local Volumes", len(volumes), 1200, f"{sum(volumes)}B", "1GiB (99%)"),
        ]
    )
    assert len(raw) < 512
    data = docker_metrics.storage(lambda *args, **kwargs: raw)
    assert data["images"]["reported_bytes"] == sum(images)
    assert data["volumes"]["count"] == 10000


def test_audit_normalizes_docker_listing_second_before_inspecting(monkeypatch, capsys):
    source(
        monkeypatch,
        listing=[container()],
        inspect=lambda key: inspection(
            key, created="2026-04-07T08:30:00.123456789Z", health=None
        ),
    )
    assert cli.main(["docker", "audit", "--json"]) == 0
    observed = json.loads(capsys.readouterr().out)["data"]["containers"][0]
    assert observed["detail_status"] == "available"
    assert observed["created_at"] == "2026-04-07T08:30:00.123456+00:00"
    assert observed["health"] is None


@pytest.mark.skipif(
    sys.platform != "win32", reason="native Win32 virtual disk metadata handles"
)
def test_virtual_disk_only_observes_documented_name_and_refuses_links(
    monkeypatch, tmp_path
):
    target = tmp_path / docker_desktop.DEFAULT_DISK
    target.parent.mkdir(parents=True)
    backup = target.with_name("docker_data-old-backup.vhdx")
    backup.write_bytes(b"synthetic history")
    monkeypatch.setattr(docker_desktop.Path, "home", lambda: tmp_path)
    assert docker_desktop.virtual_disk()["reason"] == "default_disk_not_observed"
    target.write_bytes(b"demo")
    data = docker_desktop.virtual_disk()
    assert data["active_disk_confidence"] == "unknown"
    assert data["logical_file_bytes"] == 4
    assert (
        data["reported_allocated_bytes"] is None
        or data["reported_allocated_bytes"] >= 0
    )
    target.unlink()
    try:
        os.link(backup, target)
    except OSError:
        pytest.skip("environment does not permit test hard links")
    assert docker_desktop.virtual_disk()["status"] == "unavailable"


def test_virtual_disk_refuses_unverified_ancestor(monkeypatch):
    class Linked:
        def directory(self, path):
            raise docker_desktop.UnsafePath("synthetic junction")

    monkeypatch.setattr(docker_desktop, "LocalFilesystem", Linked)
    assert docker_desktop._observe(None) == {
        "status": "unavailable",
        "reason": "disk_path_or_metadata_unavailable",
    }


def test_stats_batches_selected_running_instances_and_preserves_units(
    monkeypatch, capsys
):
    calls = source(
        monkeypatch, listing=[container(1), container(2), container(3, state="exited")]
    )
    assert cli.main(["docker", "stats", "--json", "--sort", "cpu"]) == 0
    outcome = json.loads(capsys.readouterr().out)
    assert [call[0][:2] for call in calls] == [
        ["container", "ls"],
        ["container", "inspect"],
        ["container", "stats"],
        ["container", "inspect"],
    ]
    assert calls[2][0][2:4] == ["--no-stream", "--no-trunc"]
    assert outcome["data"]["running_observed"] == outcome["data"]["sampled"] == 2
    result = outcome["data"]["containers"][0]["metrics"]
    assert result["cpu_percent"] == 152.3 and result["process_threads"] == 12
    assert (
        result["network_received_bytes"] == 45_000 and result["network_sent_bytes"] == 0
    )
    assert (
        result["memory_bytes"] == 5_767_168
        and result["memory_limit_bytes"] == 2_147_483_648
    )


def test_stats_discards_changed_container_epoch(monkeypatch, capsys):
    calls = []

    def inspect(key):
        calls.append(key)
        return inspection(key, restarts=len(calls))

    source(monkeypatch, listing=[container()], inspect=inspect)
    assert cli.main(["docker", "stats", "--json"]) == 1
    outcome = json.loads(capsys.readouterr().out)
    assert (
        outcome["data"]["sampled"] == 0
        and outcome["data"]["containers"][0]["metrics"] is None
    )


def test_stats_rejects_mismatched_id_and_distinguishes_zero(monkeypatch, capsys):
    source(monkeypatch, listing=[container()], stats=lambda key: metric("a" * 64))
    assert cli.main(["docker", "stats", "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["data"]["sampled"] == 0
    source(
        monkeypatch,
        listing=[container()],
        stats=lambda key: metric(key, MemUsage="0B", PIDs="--", CPUPerc="0.00%"),
    )
    assert cli.main(["docker", "stats", "--json"]) == 0
    item = json.loads(capsys.readouterr().out)["data"]["containers"][0]
    assert item["status"] == "partial"
    assert item["metrics"]["cpu_percent"] == item["metrics"]["memory_bytes"] == 0
    assert (
        item["metrics"]["process_threads"] is None
        and item["metrics"]["memory_limit_bytes"] is None
    )


def test_conservative_duplicate_clusters_and_project_filter(monkeypatch, capsys):
    data = [
        container(1, project="HISABI", name="hisabi-blue"),
        container(2, project="HISABI", name="hisabi-green"),
        container(3, project="Lumora"),
        container(4, project="Lumora"),
        container(5, project="replicas", replica="1"),
        container(6, project="replicas", replica="2"),
        container(7, project="one-off"),
        container(8, project="one-off", one_off="True"),
        container(9, project=""),
        container(10, project=""),
        container(11, project="shared", image="postgres:17"),
        container(12, project="shared", image="postgres:17"),
    ]
    calls = source(monkeypatch, listing=data)
    assert cli.main(["docker", "duplicates", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["data"]["candidate_groups"] == 2
    assert all(
        item["confidence"] == "low" and len(item["host_ports"]) == 2
        for item in out["data"]["findings"]
    )
    assert all(
        label not in json.dumps(out) for label in ("HISABI", "Lumora", "postgres")
    )
    assert len(calls) == 1
    assert cli.main(["docker", "duplicates", "--project", "luMORA", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data"]["candidate_groups"] == 1


@pytest.mark.parametrize(
    "args",
    [
        ("--port", "80", "audit"),
        ("--json", "audit"),
        ("audit", "--port", "80"),
        ("stats", "--limit", "17"),
        ("storage", "--project", "fixture"),
        ("aud",),
    ],
)
def test_new_and_legacy_settings_do_not_mix(args):
    with pytest.raises(SystemExit) as error:
        cli.main(["docker", *args])
    assert error.value.code == 2


def test_unavailable_daemon_and_separate_desktop_capability(monkeypatch, capsys):
    monkeypatch.setattr(
        docker,
        "local_query",
        lambda **kwargs: (_ for _ in ()).throw(docker.DockerError("Denied.")),
    )
    monkeypatch.setattr(
        docker_desktop,
        "virtual_disk",
        lambda: {
            "status": "partial",
            "logical_file_bytes": round(223.93 * 2**30),
            "reported_allocated_bytes": None,
            "host_filesystem": None,
            "active_disk_confidence": "unknown",
        },
    )
    assert cli.main(["docker", "storage", "--virtual-disk", "--json"]) == 0
    captured = capsys.readouterr()
    output = json.loads(captured.out)
    assert output["coverage"]["status"] == "partial"
    assert not output["docker_available"]
    assert output["data"]["virtual_disk"]["active_disk_confidence"] == "unknown"
    assert "Denied." in captured.err


def test_docker_resource_cancellation_returns_130(monkeypatch, capsys):
    @contextmanager
    def interrupt(**kwargs):
        raise KeyboardInterrupt
        yield

    monkeypatch.setattr(docker, "local_query", interrupt)
    assert cli.main(["docker", "audit", "--json"]) == 130
    captured = capsys.readouterr()
    assert not captured.out and "interrupted" in captured.err


def test_cancel_before_reader_starts_reaps_owned_query_child(monkeypatch):
    actual = subprocess.Popen
    created = []

    def popen(*args, **kwargs):
        child = actual(*args, **kwargs)
        created.append(child)
        return child

    def interrupt(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(docker.subprocess, "Popen", popen)
    monkeypatch.setattr(docker.threading.Thread, "start", interrupt)
    with pytest.raises(KeyboardInterrupt):
        docker._run(
            Path(sys._base_executable),
            ["-I", "-c", "import time; time.sleep(20)"],
            dict(os.environ),
        )
    assert len(created) == 1 and created[0].poll() is not None


def test_legacy_and_host_routes_do_not_load_new_collectors():
    script = """
import sys
from portsweep import cli, docker, inventory
docker.list_containers = lambda: ()
inventory.psutil.net_connections = lambda **kwargs: []
for args in (["scan"], ["docker", "--json"], ["system", "--memory"]):
    assert cli.main(args) == 0
assert not any(name in sys.modules for name in ("portsweep.docker_resources", "portsweep.docker_metrics",
                                                 "portsweep.docker_desktop", "portsweep.docker_resource_cli"))
"""
    subprocess.run([sys.executable, "-c", script], check=True, timeout=20)
