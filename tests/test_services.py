import socket

import pytest

from portsweep.inventory import Endpoint, Owner, OwnerStatus, ProcessInfo, Scope
from portsweep.services import identify_service


@pytest.mark.parametrize(
    ("name", "path", "port", "label"),
    [
        ("postgres", None, 5432, "PostgreSQL"),
        ("mysqld.exe", None, 3306, "MySQL-compatible server"),
        ("mysqld", r"C:\Server\mariadbd.exe", 3306, "MariaDB"),
        ("redis-server", None, 16379, "Redis"),
        ("mongod", None, 27017, "MongoDB"),
        ("node", None, 3000, "Node.js application"),
        ("python3.12", None, 8000, "Possible Python development server"),
        ("python", None, 49000, "Python application"),
        ("docker-proxy", None, 2375, "Docker port proxy"),
        ("javaw.exe", None, 9200, "Java application"),
        ("nginx", None, 443, "Nginx"),
        ("apache2", None, 8080, "Apache HTTP Server"),
        ("sshd", None, 22, "SSH server"),
        ("elasticsearch-service-x64.exe", None, 9200, "Elasticsearch"),
        ("other", None, 5432, None),
        ("postgres-fake", None, 5432, None),
    ],
)
def test_service_uses_process_evidence(name, path, port, label):
    process = ProcessInfo(7, 100, name, path, None, None)
    row = Endpoint(
        "tcp",
        socket.AF_INET,
        "127.0.0.1",
        port,
        7,
        Scope.LOOPBACK,
        Owner(OwnerStatus.VERIFIED, process),
    )
    service = identify_service(row)
    assert (service.label if service else None) == label
    if service:
        assert "Executable" in service.evidence if path else name in service.evidence


def test_port_convention_is_only_supporting_tcp_evidence():
    process = ProcessInfo(7, 100, "postgres", None, None, None)
    owner = Owner(OwnerStatus.VERIFIED, process)
    assert (
        "conventional TCP port 5432"
        in identify_service(
            Endpoint("tcp", socket.AF_INET, "0.0.0.0", 5432, 7, Scope.WILDCARD, owner)
        ).evidence
    )
    assert (
        "port 5432"
        not in identify_service(
            Endpoint("udp", socket.AF_INET, "0.0.0.0", 5432, 7, Scope.WILDCARD, owner)
        ).evidence
    )
