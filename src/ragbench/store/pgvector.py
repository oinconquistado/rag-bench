"""pgvector store: one `rb_*` table per IndexConfig, HNSW index, cosine distance; and the
published report (`rb_site`).

Every connection goes through `check_database_url` first (ragbench.store.guard).
"""

from collections.abc import Mapping, Sequence

import numpy as np
import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql
from psycopg.rows import TupleRow

from ragbench.chunking import Chunk
from ragbench.config import IndexConfig
from ragbench.errors import RagbenchError
from ragbench.store.base import IndexMissing, ScoredChunk
from ragbench.store.guard import check_database_url, check_table_name
from ragbench.store.site import SITE_TABLE

CONNECT_TIMEOUT_SECONDS = 5
HNSW_EF_SEARCH = 400  # >= the largest table we search, so HNSW returns the exact top-k


def _connect(url: str) -> psycopg.Connection[TupleRow]:
    check_database_url(url)
    try:
        conn = psycopg.connect(url, autocommit=True, connect_timeout=CONNECT_TIMEOUT_SECONDS)
    except psycopg.OperationalError:
        raise RagbenchError("db_unreachable", "is `docker compose up -d` running?") from None
    return conn


class PgSiteStore:
    def __init__(self, url: str) -> None:
        self._conn = _connect(url)
        self._table = sql.Identifier(SITE_TABLE)
        self._conn.execute(
            sql.SQL(
                "CREATE TABLE IF NOT EXISTS {} (path text PRIMARY KEY, body bytea NOT NULL)"
            ).format(self._table)
        )

    def replace(self, files: Mapping[str, bytes]) -> None:
        with self._conn.transaction(), self._conn.cursor() as cur:
            cur.execute(sql.SQL("DELETE FROM {}").format(self._table))
            cur.executemany(
                sql.SQL("INSERT INTO {} (path, body) VALUES (%s, %s)").format(self._table),
                sorted(files.items()),
            )

    def get(self, path: str) -> bytes | None:
        row = self._conn.execute(
            sql.SQL("SELECT body FROM {} WHERE path = %s").format(self._table), (path,)
        ).fetchone()
        return bytes(row[0]) if row else None


class PgVectorStore:
    def __init__(self, url: str) -> None:
        self._conn = _connect(url)
        self._conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(self._conn)
        self._conn.execute(sql.SQL("SET hnsw.ef_search = {}").format(HNSW_EF_SEARCH))

    def add(
        self, index: IndexConfig, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]
    ) -> int:
        if not chunks:
            return 0
        table = self._table(index)
        self._ensure(index.table_name, dim=len(vectors[0]))
        before = self._count(table)
        rows = [
            (c.chunk_id, c.doc_id, c.start, c.end, c.text, np.asarray(v, dtype=np.float32))
            for c, v in zip(chunks, vectors, strict=True)
        ]
        with self._conn.cursor() as cur:
            cur.executemany(
                sql.SQL(
                    "INSERT INTO {} (id, doc_id, start_offset, end_offset, text, embedding)"
                    " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING"
                ).format(table),
                rows,
            )
        return self._count(table) - before

    def search(self, index: IndexConfig, vector: Sequence[float], top_k: int) -> list[ScoredChunk]:
        query = np.asarray(vector, dtype=np.float32)
        try:
            rows = self._conn.execute(
                sql.SQL(
                    "SELECT id, doc_id, start_offset, end_offset, text,"
                    " embedding <=> %s AS distance FROM {} ORDER BY embedding <=> %s LIMIT %s"
                ).format(self._table(index)),
                (query, query, top_k),
            ).fetchall()
        except psycopg.errors.UndefinedTable:
            raise IndexMissing(index.table_name) from None
        scored = [ScoredChunk(Chunk(r[1], r[2], r[3], r[4]), 1.0 - float(r[5])) for r in rows]
        scored.sort(key=lambda s: (-s.score, s.chunk.chunk_id))
        return scored

    def chunk_ids(self, index: IndexConfig) -> set[str]:
        exists = self._conn.execute("SELECT to_regclass(%s)", (index.table_name,)).fetchone()
        if not exists or exists[0] is None:
            return set()
        rows = self._conn.execute(sql.SQL("SELECT id FROM {}").format(self._table(index)))
        return {str(r[0]) for r in rows}

    def drop(self, index: IndexConfig) -> None:
        self._conn.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(self._table(index)))

    def close(self) -> None:
        self._conn.close()

    def _table(self, index: IndexConfig) -> sql.Identifier:
        check_table_name(index.table_name)
        return sql.Identifier(index.table_name)

    def _ensure(self, name: str, dim: int) -> None:
        table = sql.Identifier(name)
        self._conn.execute(
            sql.SQL(
                "CREATE TABLE IF NOT EXISTS {} (id text PRIMARY KEY, doc_id text NOT NULL,"
                " start_offset integer NOT NULL, end_offset integer NOT NULL,"
                " text text NOT NULL, embedding vector({}) NOT NULL)"
            ).format(table, dim)
        )
        self._conn.execute(
            sql.SQL(
                "CREATE INDEX IF NOT EXISTS {} ON {} USING hnsw (embedding vector_cosine_ops)"
            ).format(sql.Identifier(f"{name}_hnsw"), table)
        )

    def _count(self, table: sql.Identifier) -> int:
        row = self._conn.execute(sql.SQL("SELECT count(*) FROM {}").format(table)).fetchone()
        return int(row[0]) if row else 0
