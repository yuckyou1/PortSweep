"""Render evidence from diagnose without exposing provider identities."""

import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from portsweep import diagnose_collect, diagnose_rules, output
from portsweep.diagnose_model import (
    CATEGORIES,
    MAX_EXPECTED,
    SEVERITY_RANK,
    Thresholds,
    utc,
)

THRESHOLD_OPTIONS = {
    "disk_used_percent": "storage",
    "memory_available_percent": "system",
    "cpu_used_percent": "system",
    "working_set_mib": "system",
    "inactive_containers": "docker",
    "build_cache_gib": "storage",
}
HUMAN_LIMIT = 20


def _inputs(args, parser):
    selected = tuple(
        category
        for category in CATEGORIES
        if not args.category or category in args.category
    )
    overrides = {
        key: getattr(args, key)
        for key in THRESHOLD_OPTIONS
        if getattr(args, key) is not None
    }
    if args.explain:
        if args.explain not in diagnose_rules.CATALOG:
            parser.error("diagnose --explain requires a known rule identifier")
        if any(
            (
                args.category,
                args.diagnosis_mode,
                args.severity,
                args.expect_port,
                args.address,
                args.disk_path,
                overrides,
            )
        ):
            parser.error("diagnose --explain accepts only presentation options")
    if args.expect_port and (
        "network" not in selected or len(args.expect_port) > MAX_EXPECTED
    ):
        parser.error(
            f"diagnose --expect-port requires the network category and accepts up to {MAX_EXPECTED} ports"
        )
    if args.address is not None and not args.expect_port:
        parser.error("diagnose --address requires --expect-port")
    if args.disk_path and ("storage" not in selected or len(args.disk_path) > 8):
        parser.error(
            "diagnose --disk-path requires the storage category and accepts up to eight directories"
        )
    if any(THRESHOLD_OPTIONS[key] not in selected for key in overrides):
        parser.error("diagnose threshold options require their corresponding category")
    if args.diagnosis_mode != "deep" and overrides.keys() & {
        "working_set_mib",
        "build_cache_gib",
    }:
        parser.error("diagnose --working-set-mib and --build-cache-gib require --deep")
    expected = tuple(
        sorted({(port, protocol or "tcp") for port, protocol in args.expect_port or ()})
    )
    return selected, expected, Thresholds(**overrides)


def _action(rule):
    return {"kind": "read_only_inspection", "command": rule.action}


def _rule_fields(rule):
    return {
        "category": rule.category,
        "severity": rule.severity,
        "confidence": rule.confidence,
        "title": rule.title,
        "explanation": rule.explanation,
        "suggested_action": _action(rule),
        "limitations": rule.limitations,
    }


def _explain(console, args):
    rule = diagnose_rules.CATALOG[args.explain]
    if args.json:
        print(
            json.dumps(
                {
                    "schema": "portsweep.diagnose.rule",
                    "schema_version": 1,
                    "rule_id": args.explain,
                    **_rule_fields(rule),
                }
            )
        )
    else:
        console.print(
            f"{args.explain}  {rule.title}  {rule.severity}, {rule.confidence} confidence"
        )
        console.print(rule.explanation)
        for limit in rule.limitations:
            console.print(limit)
        console.print(f"Investigate with {rule.action}")
    return 0


def _payload(capture, mode, categories, thresholds, findings, minimum):
    summary = Counter(finding.rule.severity for finding in findings)
    selected = tuple(
        finding
        for finding in findings
        if minimum is None
        or SEVERITY_RANK[finding.rule.severity] <= SEVERITY_RANK[minimum]
    )
    entries = []
    for finding in selected:
        fields = _rule_fields(finding.rule)
        limitations = tuple(
            dict.fromkeys(
                (
                    *fields["limitations"],
                    *(
                        note
                        for item in finding.evidence
                        for note in capture.sources[item.source].limitations
                    ),
                )
            )
        )
        entries.append(
            {
                **fields,
                "limitations": limitations,
                "rule_id": finding.rule_id,
                "id": finding.identity,
                "affected_resources": finding.resources,
                "evidence": [asdict(item) for item in finding.evidence],
            }
        )
    return {
        "schema": "portsweep.diagnose",
        "schema_version": 1,
        "captured_at": utc(capture.started),
        "completed_at": utc(capture.finished),
        "mode": mode,
        "categories": categories,
        "minimum_severity": minimum,
        "thresholds": asdict(thresholds),
        "platform_capabilities": {
            "platform": sys.platform,
            "verified_local_filesystems": sys.platform in ("win32", "linux"),
            "local_docker_transport": sys.platform in ("win32", "linux"),
            "docker_desktop_default_wsl_disk": sys.platform == "win32",
        },
        "coverage": {
            name: {
                "status": value.status,
                "observed_at": utc(value.observed),
                "limitations": value.limitations,
            }
            for name, value in capture.sources.items()
        },
        "severity_summary": {level: summary[level] for level in SEVERITY_RANK},
        "shown_findings": len(entries),
        "findings": entries,
        "limitations": (
            "observations_are_local_bounded_and_non_atomic",
            "the_report_does_not_determine_management_eligibility",
        ),
    }


def _value(key, item):
    if key.endswith("_bytes") and type(item) is int:
        return output.memory(item)
    if key.endswith("_percent") and type(item) in (float, int):
        return f"{item:g}%"
    if isinstance(item, (list, tuple)):
        return ", ".join(str(value) for value in item)
    return str(item)


def _render(console, payload):
    summary = payload["severity_summary"]
    console.print(
        f"Diagnostics  {payload['mode']}  {summary['warning']} warning  {summary['info']} informational",
        style=output.ACCENT,
    )
    coverage = "  ".join(
        f"{source.replace('_', ' ')} {data['status'].replace('_', ' ')}"
        for source, data in payload["coverage"].items()
        if data["status"] != "skipped"
    )
    if coverage:
        console.print(coverage)
    shown = payload["findings"]
    if not shown:
        console.print(
            "No findings match the selected scope and severity. See collection coverage above."
        )
    for item in shown[:HUMAN_LIMIT]:
        console.print()
        console.print(
            f"{item['severity'].upper()}  {item['title']}  ({item['rule_id']})"
        )
        console.print(f"{item['explanation']} Confidence {item['confidence']}.")
        for evidence in item["evidence"][:1]:
            values = evidence["observations"]
            console.print(
                "  "
                + "  ".join(
                    f"{key.replace('_', ' ')} {_value(key, value)}"
                    for key, value in values.items()
                    if value is not None
                )
            )
        console.print(f"  Investigate with {item['suggested_action']['command']}")
    if len(shown) > HUMAN_LIMIT:
        console.print(
            f"Showing {HUMAN_LIMIT} of {len(shown)} matching findings. Use --json for all findings."
        )


def run(console, stderr, args, parser):
    categories, expected, thresholds = _inputs(args, parser)
    if args.explain:
        return _explain(console, args)
    mode = args.diagnosis_mode or "quick"
    try:
        capture = diagnose_collect.capture(
            mode, categories, tuple(Path(path) for path in args.disk_path or ())
        )
        findings = diagnose_rules.evaluate(
            capture, thresholds, expected=expected, address=args.address
        )
        payload = _payload(
            capture, mode, categories, thresholds, findings, args.severity
        )
        if args.json:
            print(json.dumps(payload, allow_nan=False))
        else:
            _render(console, payload)
    except KeyboardInterrupt:
        stderr.print("Diagnostic collection interrupted.")
        return 130
    if not any(value.usable for value in capture.sources.values()):
        stderr.print("No requested diagnostic source returned usable evidence.")
        return 1
    return 0
