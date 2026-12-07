"""The one gate in front of Postgres: a local target and an `rb_*` table, or nothing.

Only `postgresql://` URLs are read. Every host the driver could reach is checked: the
URL's hosts (several, comma-separated), `?host=` and `?hostaddr=`, and, when the URL
names none, libpq's PGHOST/PGHOSTADDR. A remote host passes only when
RAGBENCH_ALLOW_DB_HOST names it exactly.
"""

import os
import re
from urllib.parse import parse_qs, urlsplit

from ragbench.errors import RagbenchError

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "postgres"})  # postgres: CI service
SCHEMES = ("postgresql", "postgres")
TABLE_NAME = re.compile(r"^rb_[a-z0-9_]*[a-z0-9]$")


class DatabaseTargetRefused(RagbenchError):
    def __init__(self, detail: str) -> None:
        super().__init__("db_target_refused", detail)


def _url_hosts(netloc: str) -> list[str]:
    hosts = []
    for entry in netloc.rpartition("@")[2].split(","):
        if entry.startswith("["):
            hosts.append(entry[1 : entry.index("]")])
        elif entry:
            hosts.append(entry.split(":")[0])
    return hosts


def target_hosts(url: str) -> set[str]:
    parts = urlsplit(url)
    if parts.scheme not in SCHEMES:
        raise DatabaseTargetRefused("DATABASE_URL must be a postgresql:// URL")
    query = parse_qs(parts.query)
    hosts = _url_hosts(parts.netloc) + [
        h for key in ("host", "hostaddr") for value in query.get(key, []) for h in value.split(",")
    ]
    if not hosts:
        hosts = [os.environ.get(v, "") for v in ("PGHOST", "PGHOSTADDR") if os.environ.get(v)]
    return {h for h in hosts if h} or {"localhost"}


def check_database_url(url: str) -> None:
    allowed = LOCAL_HOSTS | {os.environ.get("RAGBENCH_ALLOW_DB_HOST", "")}
    for host in sorted(target_hosts(url)):
        if host not in allowed and not host.startswith("/"):  # "/..." is a local unix socket
            raise DatabaseTargetRefused(
                f"refusing database host {host!r}: only local targets, or set "
                "RAGBENCH_ALLOW_DB_HOST to that exact host"
            )


def check_table_name(name: str) -> None:
    if not TABLE_NAME.match(name):
        raise DatabaseTargetRefused(f"refusing table {name!r}: rag-bench owns rb_* tables only")
