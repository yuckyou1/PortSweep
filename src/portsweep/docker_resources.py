"""Bounded Docker lifecycle evidence and comparisons within one local capture."""

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from portsweep.docker import FIELDS, DockerError, Mapping, _mappings

MAX_CONTAINERS = 5000
MAX_CAPTURE_MAPPINGS = 16384
MAX_LIST_OUTPUT = 8 * 1024 * 1024
INSPECT_BATCH = 32
STATES = ("running", "restarting", "exited", "created", "paused", "dead", "unknown")
IDENTITY = re.compile(r"[0-9a-f]{64}")
DEPLOYMENT_ROLES = {"blue", "green", "canary", "review", "preview", "test", "staging"}
SHARED_INFRASTRUCTURE = {
    "broker",
    "cache",
    "database",
    "db",
    "elasticsearch",
    "kafka",
    "mariadb",
    "mongo",
    "mongodb",
    "mysql",
    "postgres",
    "postgresql",
    "rabbitmq",
    "redis",
}


def projection(fields):
    return (
        "{" + ",".join(f'"{key}":{template}' for key, template in fields.items()) + "}"
    )


def field(expression):
    return "{{json " + expression + "}}"


LIST_FIELDS = {
    **FIELDS,
    "created": ".CreatedAt",
    "replica": '(.Label "com.docker.compose.container-number")',
    "one_off": '(.Label "com.docker.compose.oneoff")',
    "dependencies": '(.Label "com.docker.compose.depends_on")',
}
LIST_FORMAT = projection(
    {
        **{key: field(value) for key, value in LIST_FIELDS.items()},
        "dependencies": '{{if (.Label "com.docker.compose.depends_on")}}"present"{{else}}""{{end}}',
    }
)
DETAIL_FIELDS = {
    "id": field(".Id"),
    "state": field(".State.Status"),
    "created": field(".Created"),
    "started": field(".State.StartedAt"),
    "restarts": field(".RestartCount"),
    "health": '{{with index .State "Health"}}{{json (index . "Status")}}{{else}}null{{end}}',
    "mount_count": field("(len .Mounts)"),
}
DETAIL_FORMAT = projection(DETAIL_FIELDS)


@dataclass(frozen=True, slots=True)
class Detail:
    health: str | None
    restarts: int | None
    started: str | None
    mount_count: int | None
    created: str | None
    state: str


@dataclass(frozen=True, slots=True)
class Record:
    identifier: str
    name: str
    image: str
    state: str
    project: str | None
    service: str | None
    created: str | None
    mappings: tuple[Mapping, ...]
    host_network: bool
    replica: int | None = None
    one_off: bool | None = None
    dependencies_reported: bool | None = None
    detail: Detail | None = None
    detail_status: str = "not_requested"


def rows(raw, keys, maximum):
    """Accept only projected JSON lines with unique keys and a finite row count."""

    def object_pairs(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("duplicate field")
        return value

    try:
        for number, line in enumerate(
            raw.removesuffix("\n").split("\n") if raw else (), 1
        ):
            if number > maximum:
                raise ValueError("row limit")
            row = json.loads(line, object_pairs_hook=object_pairs)
            if not isinstance(row, dict) or set(row) != set(keys):
                raise ValueError("unexpected fields")
            yield row
    except (ValueError, RecursionError) as exc:
        raise DockerError(
            "Docker returned malformed or excessive resource data."
        ) from exc


def integer(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def timestamp(value):
    if not isinstance(value, str) or len(value) > 64:
        return None
    # The list formatter uses Go's numeric timezone followed by a zone name.
    if match := re.fullmatch(
        r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ([+-]\d{4}) [\w+-]+", value
    ):
        value = match[1] + match[2]
    try:
        parsed = datetime.fromisoformat(value)
        return (
            parsed.astimezone(UTC).isoformat()
            if parsed.tzinfo and parsed.year > 1
            else None
        )
    except (ValueError, OverflowError):
        return None


def state(value):
    return value if value in STATES else "unknown"


def _same_creation_second(listed, inspected):
    if listed is None or inspected is None:
        return True
    return datetime.fromisoformat(listed).replace(
        microsecond=0
    ) == datetime.fromisoformat(inspected).replace(microsecond=0)


def listing(query):
    raw = query(
        [
            "container",
            "ls",
            "--all",
            "--last",
            str(MAX_CONTAINERS + 1),
            "--no-trunc",
            "--format",
            LIST_FORMAT,
        ],
        limit=MAX_LIST_OUTPUT,
    )
    seen, records, mappings = set(), [], 0
    for row in rows(raw, LIST_FIELDS, MAX_CONTAINERS + 1):
        if any(
            not isinstance(value, str)
            or len(value) > (131072 if key == "ports" else 1024)
            for key, value in row.items()
        ):
            raise DockerError("Docker returned invalid lifecycle metadata.")
        identifier = row["id"]
        if not IDENTITY.fullmatch(identifier) or identifier in seen:
            raise DockerError(
                "Docker returned an invalid or duplicate container identity."
            )
        seen.add(identifier)
        if len(records) == MAX_CONTAINERS:
            break
        try:
            bindings = _mappings(row["ports"])
        except ValueError as exc:
            raise DockerError(
                "Docker returned invalid published port metadata."
            ) from exc
        mappings += len(bindings)
        if mappings > MAX_CAPTURE_MAPPINGS:
            raise DockerError(
                "Docker published port metadata exceeded the capture limit."
            )
        count = row["replica"]
        one_off = {"true": True, "false": False}.get(row["one_off"].lower())
        records.append(
            Record(
                identifier,
                row["name"],
                row["image"],
                state(row["state"]),
                row["project"] or None,
                row["service"] or None,
                timestamp(row["created"]),
                bindings,
                "host" in row["networks"].split(","),
                int(count) if re.fullmatch(r"[1-9][0-9]{0,5}", count) else None,
                one_off,
                bool(row["dependencies"])
                if row["project"] and row["service"]
                else None,
            )
        )
    return tuple(records), len(seen) > MAX_CONTAINERS


def _inspect(query, items):
    identifiers = {item.identifier for item in items}
    raw = query(
        ["container", "inspect", "--format", DETAIL_FORMAT, *sorted(identifiers)],
        limit=128 * 1024,
        timeout=4.0,
    )
    result = {}
    for row in rows(raw, DETAIL_FIELDS, len(identifiers)):
        identifier = row["id"]
        if (
            not isinstance(identifier, str)
            or identifier not in identifiers
            or identifier in result
        ):
            raise DockerError("Docker returned a mismatched container identity.")
        result[identifier] = Detail(
            row["health"]
            if row["health"] in ("healthy", "unhealthy", "starting", "none")
            else None,
            integer(row["restarts"]),
            timestamp(row["started"]),
            integer(row["mount_count"]),
            timestamp(row["created"]),
            state(row["state"]),
        )
    return result


def details(query, records):
    enriched = []
    for offset in range(0, len(records), INSPECT_BATCH):
        batch = records[offset : offset + INSPECT_BATCH]
        try:
            found = _inspect(query, batch)
        except DockerError:
            enriched.extend(
                replace(row, detail_status="query_unavailable")
                for row in records[offset:]
            )
            break
        for row in batch:
            detail = found.get(row.identifier)
            if detail is None:
                enriched.append(replace(row, detail_status="missing"))
            elif row.state != detail.state or not _same_creation_second(
                row.created, detail.created
            ):
                enriched.append(replace(row, detail_status="changed"))
            else:
                enriched.append(replace(row, detail=detail, detail_status="available"))
    return tuple(enriched)


def selected(records, project=None, status=None):
    return tuple(
        row
        for row in records
        if (project is None or (row.project or "").casefold() == project.casefold())
        and (status is None or row.state == status)
    )


def ordered(records, sort):
    if sort == "created":
        return tuple(
            sorted(
                records,
                key=lambda row: (row.created or "", row.identifier),
                reverse=True,
            )
        )
    return tuple(
        sorted(
            records,
            key=lambda row: (
                (row.state if sort == "status" else row.project or "")
                if sort != "name"
                else "",
                row.name.casefold(),
                row.identifier,
            ),
        )
    )


def project_groups(records):
    groups = defaultdict(Counter)
    for row in records:
        groups[row.project][row.state] += 1
    return groups


@dataclass(frozen=True, slots=True)
class Candidate:
    records: tuple[Record, ...]
    ports: tuple[int, ...]
    role_count: int


def _infrastructure(row):
    image_base = row.image.rsplit("/", 1)[-1].split("@", 1)[0].split(":", 1)[0]
    names = re.split(r"[^a-z0-9]+", f"{row.service} {image_base}".lower())
    return not SHARED_INFRASTRUCTURE.isdisjoint(names)


def duplicates(records):
    groups = defaultdict(list)
    for row in records:
        if (
            row.project
            and row.service
            and row.image
            and row.mappings
            and not row.one_off
            and not row.host_network
            and not _infrastructure(row)
        ):
            targets = tuple(sorted({(m.protocol, m.target_port) for m in row.mappings}))
            groups[row.project, row.service, row.image, targets].append(row)
    candidates = []
    for group in groups.values():
        if len(group) < 2:
            continue
        replicas = {row.replica for row in group}
        if None not in replicas and len(replicas) == len(group):
            continue
        port_sets = {
            tuple(sorted({m.host_port for m in row.mappings})) for row in group
        }
        if len(port_sets) < 2:
            continue
        roles = {
            part
            for row in group
            for part in re.split(r"[^a-z0-9]+", row.name.lower())
            if part in DEPLOYMENT_ROLES
        }
        candidates.append(
            Candidate(
                tuple(group),
                tuple(sorted({port for ports in port_sets for port in ports})),
                len(roles),
            )
        )
    return tuple(
        sorted(
            candidates,
            key=lambda item: (-(len(item.records)), item.records[0].identifier),
        )
    )
