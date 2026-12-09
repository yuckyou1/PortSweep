"""Versioned, redacted JSON and spreadsheet-safe CSV serialization."""

import csv
import json
import os
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

from portsweep.inventory import Scope
from portsweep.output import literal
from portsweep.paths import ordinary_windows_path

SCHEMA_VERSION = 1
FIELDS = (
    "endpoint",
    "protocol",
    "ip_version",
    "port",
    "binding_scope",
    "current",
    "identity_verified",
    "local_address",
    "pid",
    "process_created_at",
    "process_name",
    "rss_bytes",
    "uptime_seconds",
    "classification",
    "reasons",
    "first_observed_at",
    "last_observed_at",
    "last_tcp_activity_at",
    "seconds_since_tcp_activity",
    "eligible_samples",
    "successful_samples",
    "failed_samples",
    "skipped_samples",
    "scheduled_slots",
    "longest_gap_slots",
    "clock_changed",
    "span_seconds",
    "tcp_matching_samples",
    "visible_samples",
    "sessions",
)
META = (
    "record_type",
    "schema_version",
    "source",
    "generated_at",
    "local_identifiers_included",
    "coverage",
    "summary",
    "thresholds",
    "limitations",
)
LIMITATIONS = (
    "Sampled socket rows cannot establish continuous uptime, prove inactivity, or count total connections.",
    "UDP bindings provide no traffic evidence.",
    "Binding scope describes the local bind; external reachability is unverified.",
)


class ExportError(Exception):
    """A safe, actionable export error."""


def timestamp(value):
    if value is None:
        return None
    try:
        return (
            datetime.fromtimestamp(value, UTC)
            .isoformat(timespec="microseconds")
            .replace("+00:00", "Z")
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def record(
    *,
    protocol,
    family,
    port,
    scope,
    current,
    created,
    address,
    pid,
    name,
    include,
    **fields,
):
    return (
        dict.fromkeys(FIELDS)
        | {
            "protocol": protocol if protocol in ("tcp", "udp") else "unknown",
            "ip_version": family,
            "port": port,
            "binding_scope": scope if scope in tuple(Scope) else Scope.UNKNOWN,
            "current": current,
            "identity_verified": created is not None,
            "local_address": address if include else None,
            "pid": pid if include else None,
            "process_created_at": timestamp(created) if include else None,
            "process_name": name if include else None,
        }
        | fields
    )


def document(
    source, generated, include, records, *, coverage, summary, thresholds=None
):
    return {
        "schema_version": SCHEMA_VERSION,
        "source": source,
        "generated_at": timestamp(generated),
        "local_identifiers_included": include,
        "coverage": coverage,
        "summary": summary,
        "thresholds": thresholds,
        "limitations": LIMITATIONS,
        "records": [row | {"endpoint": index} for index, row in enumerate(records, 1)],
    }


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(
            value, ensure_ascii=True, allow_nan=False, separators=(",", ":")
        )
    if isinstance(value, str):
        normalized = unicodedata.normalize("NFKC", value)
        first = next(
            (
                ch
                for ch in normalized
                if not ch.isspace()
                and unicodedata.category(ch) not in {"Cc", "Cf", "Cs"}
            ),
            "",
        )
        text = literal(value)
        leading_control = bool(normalized) and unicodedata.category(normalized[0]) in {
            "Cc",
            "Cf",
            "Cs",
        }
        return "'" + text if first in {"=", "+", "-", "@"} or leading_control else text
    return value


def _serialize(stream, payload, format_name):
    if format_name == "json":
        json.dump(payload, stream, indent=2, ensure_ascii=True, allow_nan=False)
        stream.write("\n")
        return
    writer = csv.DictWriter(stream, fieldnames=(*META, *FIELDS), lineterminator="\n")
    writer.writeheader()
    metadata = {name: payload[name] for name in META[1:]}
    writer.writerow(
        {"record_type": "metadata"}
        | {key: _csv_cell(value) for key, value in metadata.items()}
    )
    repeated = {key: _csv_cell(payload[key]) for key in META[1:5]}
    for row in payload["records"]:
        writer.writerow(
            {"record_type": "endpoint"}
            | repeated
            | {key: _csv_cell(value) for key, value in row.items()}
        )


def write(stream, payload, format_name, output: Path | None):
    try:
        if output is None:
            _serialize(stream, payload, format_name)
            return
        if os.name == "nt" and not ordinary_windows_path(output):
            raise ExportError("Use an ordinary local output file path.")
        # Exclusive creation rejects existing files, including symlinks.
        try:
            fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except (FileNotFoundError, NotADirectoryError) as exc:
            raise ExportError(
                "Could not write report. Choose an existing output directory."
            ) from exc
        except PermissionError as exc:
            raise ExportError(
                "Could not write report. Choose a destination you can write to."
            ) from exc
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as target:
            _serialize(target, payload, format_name)
    except FileExistsError as exc:
        raise ExportError(
            "Report file already exists. Choose a new output path."
        ) from exc
    except (OSError, ValueError) as exc:
        raise ExportError(
            "Could not write report. Check the output destination and data."
        ) from exc
