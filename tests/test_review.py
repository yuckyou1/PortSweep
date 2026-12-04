import socket
from dataclasses import replace

import pytest
from test_monitor import FakeClock, endpoint

from portsweep import review, storage
from portsweep.inventory import Inventory, Owner, OwnerStatus, Scope
from portsweep.monitor import Finish, Sample

NOW = FakeClock.wall
POLICY = review.Policy(min_samples=3, min_span=4, min_coverage=90, max_age=40)


def save(db, row, signals, *, start=NOW - 10, trailing=0):
    run = storage.start_session(db, start, 2, "all")
    for slot, signal in enumerate(signals):
        if signal == "skip":
            continue
        stamp = start + slot * 2
        visible = signal not in ("failed", "missing")
        snap = Inventory(
            (row,) if visible else (),
            stamp,
            "Failed" if signal == "failed" else "Available",
            activity={row: signal}
            if visible and signal != "clock"
            else {row: 0}
            if visible
            else {},
        )
        storage.write_sample(
            db, run, Sample(slot, stamp, slot * 2, 0.1, 0, signal == "clock", snap)
        )
    storage.finish_session(
        db,
        run,
        Finish(start + len(signals) * 2, len(signals) * 2, trailing, "completed"),
    )


def inventory(*rows, activity=None, coverage="Available"):
    return Inventory(
        rows,
        NOW,
        coverage,
        activity=dict.fromkeys(rows, 0) if activity is None else activity,
    )


@pytest.fixture
def db(tmp_path):
    with storage.open_history(
        tmp_path / "review.sqlite3", write=True, create=True
    ) as connection:
        yield connection


@pytest.mark.parametrize(
    "signals,classification",
    [
        ([0, 0, 0], review.CANDIDATE),
        ([0, 0], review.INSUFFICIENT),
        ([0, "failed", 0, 0], review.INSUFFICIENT),
        ([0, "skip", 0, 0], review.INSUFFICIENT),
        ([0, "missing", 0, 0], review.INSUFFICIENT),
        ([0, None, 0, 0], review.INSUFFICIENT),
        ([0, "clock", 0, 0], review.INSUFFICIENT),
        ([0, 1, 0, 0], review.ACTIVE),
    ],
)
def test_classification_uses_single_session_evidence(db, signals, classification):
    row = endpoint()
    save(db, row, signals)
    (item,) = review.findings(db, inventory(row), NOW - 100, POLICY)
    assert item.classification == classification
    assert item.reasons and item.first is not None and item.last is not None
    if classification == review.CANDIDATE:
        assert item.window.eligible == 3 and item.window.span == 4


def test_gap_and_coverage_threshold_boundaries(db):
    row = endpoint()
    save(db, row, [0, "failed", 0, 0])
    for coverage, gap, result in (
        (75, 1, review.CANDIDATE),
        (76, 1, review.INSUFFICIENT),
        (75, 0, review.INSUFFICIENT),
    ):
        (item,) = review.findings(
            db,
            inventory(row),
            NOW - 100,
            replace(POLICY, min_coverage=coverage, max_gap=gap),
        )
        assert item.classification == result
        assert item.window.failed == 1 and item.window.max_gap == 1


def test_recent_match_before_window_is_not_claimed_inactive(db):
    row = endpoint()
    save(db, row, [1], start=NOW - 44)
    save(db, row, [0, 0, 0])
    (item,) = review.findings(db, inventory(row), NOW - 100, POLICY)
    assert item.classification == review.ACTIVE and item.last_hit == NOW - 44


def test_disconnected_sessions_and_stale_samples_are_not_combined(db):
    row = endpoint()
    save(db, row, [0, 0, 0], start=NOW - 95)
    (item,) = review.findings(db, inventory(row), NOW - 100, POLICY)
    assert item.classification == review.INSUFFICIENT
    assert "within" in " ".join(item.reasons)
    save(db, row, [0, 0], start=NOW - 5)
    (item,) = review.findings(db, inventory(row), NOW - 100, POLICY)
    assert item.window.eligible == 2 and item.classification == review.INSUFFICIENT


def test_current_positive_partial_udp_and_ambiguous_states(db):
    row = endpoint()
    save(db, row, [0, 0, 0])
    udp = endpoint(protocol="udp")
    for inv, code in (
        (inventory(row, activity={row: 2}), review.ACTIVE),
        (inventory(row, activity={row: None}), review.AMBIGUOUS),
        (inventory(row, coverage="Partial"), review.INSUFFICIENT),
    ):
        (item,) = review.findings(db, inv, NOW - 100, POLICY)
        assert item.classification == code
    (udp_item,) = review.findings(None, inventory(udp), NOW - 100, POLICY)
    assert udp_item.classification == review.UDP


def test_restart_and_address_change_do_not_inherit_evidence(db, monkeypatch):
    old = endpoint()
    save(db, old, [0, 0, 0])
    monkeypatch.setattr(review.psutil, "pids", lambda: [old.pid])
    restarted = endpoint(old.process.created + 1)
    current, prior = review.findings(db, inventory(restarted), NOW - 100, POLICY)
    assert current.classification == review.INSUFFICIENT and current.first is None
    assert prior.classification == review.ABSENT
    changed = endpoint(address="127.0.0.1", scope=Scope.LOOPBACK)
    current, prior = review.findings(db, inventory(changed), NOW - 100, POLICY)
    assert current.first is None and prior.classification == review.NOT_VISIBLE


def test_shared_port_and_unverified_overlap(db):
    row = endpoint()
    other = endpoint(pid=44)
    save(db, row, [0, 0, 0])
    candidates = review.findings(
        db, inventory(row, other, activity={row: 0, other: 1}), NOW - 100, POLICY
    )
    assert [item.classification for item in candidates] == [
        review.CANDIDATE,
        review.ACTIVE,
    ]
    unresolved = replace(other, owner=Owner(OwnerStatus.DENIED))
    candidates = review.findings(db, inventory(row, unresolved), NOW - 100, POLICY)
    assert [item.classification for item in candidates] == [
        review.AMBIGUOUS,
        review.AMBIGUOUS,
    ]


def test_port_filter_cannot_hide_activity_on_sibling_tcp_listener(db):
    row = endpoint()
    other = endpoint(port=5353)
    save(db, row, [0, 0, 0])
    rows = review.findings(
        db, inventory(row, other, activity={row: 0, other: 1}), NOW - 100, POLICY
    )
    (item,) = review.select(rows, port=row.port)
    assert item.classification == review.INSUFFICIENT
    assert "Another visible TCP listener" in item.reasons[0]


def test_sort_and_filter():
    first = review.Finding(
        "tcp", 4, "0.0.0.0", 1234, Scope.WILDCARD, rss=2, uptime=8, last_hit=123
    )
    second = review.Finding(
        "tcp", 4, "127.0.0.1", 4321, Scope.LOOPBACK, rss=5, uptime=1, last_hit=456
    )
    assert review.select((first, second), order="memory") == [second, first]
    assert review.select((first, second), order="last-activity") == [second, first]
    assert review.select((second, first), order="uptime") == [first, second]
    assert review.select((second, first), non_loopback=True) == [first]


def test_review_matches_legacy_dotted_ipv6_identity(db):
    legacy = replace(endpoint(), family=socket.AF_INET6, address="::ffff:127.0.0.1")
    save(db, legacy, [0, 0, 0])
    current = replace(legacy, address="::ffff:7f00:1")
    (finding,) = review.findings(db, inventory(current), NOW - 100, POLICY)
    assert finding.classification == review.CANDIDATE
