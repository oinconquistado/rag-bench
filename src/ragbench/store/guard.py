"""The one gate in front of Postgres: a local target and an `rb_*` table, or nothing.

A remote host is accepted only when RAGBENCH_ALLOW_DB_HOST names it exactly.
"""

import os
import re
from urllib.parse import parse_qs, urlsplit

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "postgres"})  # postgres: CI service
TABLE_NAME = re.compile(r"^rb_[a-z0-9_]*[a-z0-9]$")


class DatabaseTargetRefused(Exception):
    code = "db_target_refused"


def check_database_url(url: str) -> None:
    parts = urlsplit(url)
    hosts = {parts.hostname or "localhost", *parse_qs(parts.query).get("host", [])}
    allowed = LOCAL_HOSTS | {os.environ.get("RAGBENCH_ALLOW_DB_HOST", "")}
    for host in hosts:
        if host not in allowed and not host.startswith("/"):  # "/..." is a local unix socket
            raise DatabaseTargetRefused(
                f"refusing database host {host!r}: only local targets, or set "
                "RAGBENCH_ALLOW_DB_HOST to that exact host"
            )


def check_table_name(name: str) -> None:
    if not TABLE_NAME.match(name):
        raise DatabaseTargetRefused(f"refusing table {name!r}: rag-bench owns rb_* tables only")
