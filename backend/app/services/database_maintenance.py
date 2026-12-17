"""PostgreSQL / Neon database alignment, sequence synchronization, bloat pruning, and maintenance utilities."""
from __future__ import annotations

from typing import Any, Dict, List

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.database.session import Base


class DatabaseMaintenanceService:
    """Runs safe, non-destructive PostgreSQL maintenance and reports alignment & bloat metrics."""

    @staticmethod
    def run_maintenance(
        db: Session,
        *,
        keep_heartbeats: int = 10,
        vacuum_analyze: bool = True,
    ) -> Dict[str, Any]:
        import app.models  # noqa: F401 — ensure full metadata registration

        engine: Engine = db.get_bind()
        dialect = engine.dialect.name
        insp = inspect(engine)

        db_tables = set(insp.get_table_names())
        orm_tables = set(Base.metadata.tables.keys())
        db_only = sorted(db_tables - orm_tables - {"alembic_version"})
        orm_only = sorted(orm_tables - db_tables)

        # 1. Prune repetitive worker_heartbeats bloat (keep latest N rows)
        hb_before = int(db.execute(text("SELECT count(*) FROM worker_heartbeats")).scalar() or 0)
        pruned_hb = 0
        if hb_before > keep_heartbeats:
            keep_ids = [
                r[0]
                for r in db.execute(
                    text(
                        "SELECT id FROM worker_heartbeats "
                        "ORDER BY last_heartbeat_at DESC, id DESC LIMIT :lim"
                    ),
                    {"lim": keep_heartbeats},
                ).fetchall()
            ]
            if keep_ids:
                res = db.execute(
                    text("DELETE FROM worker_heartbeats WHERE id != ALL(:ids)")
                    if dialect == "postgresql"
                    else text(
                        f"DELETE FROM worker_heartbeats WHERE id NOT IN ({','.join(str(int(x)) for x in keep_ids)})"
                    ),
                    {"ids": keep_ids} if dialect == "postgresql" else {},
                )
                pruned_hb = int(res.rowcount or 0)
        db.commit()

        # 2. Synchronize PostgreSQL SERIAL / identity sequences cleanly to MAX(id)
        synced_sequences = 0
        if dialect == "postgresql":
            for tbl in sorted(orm_tables & db_tables):
                table_obj = Base.metadata.tables.get(tbl)
                if table_obj is None or "id" not in table_obj.c:
                    continue
                seq_name = db.execute(
                    text("SELECT pg_get_serial_sequence(:tbl, 'id')"),
                    {"tbl": tbl},
                ).scalar()
                if seq_name:
                    max_id = db.execute(text(f'SELECT COALESCE(MAX(id), 1) FROM "{tbl}"')).scalar() or 1
                    db.execute(
                        text("SELECT setval(:seq, :val, true)"),
                        {"seq": seq_name, "val": int(max_id)},
                    )
                    synced_sequences += 1
            db.commit()

        # 3. Run VACUUM (ANALYZE) on PostgreSQL outside transaction block
        vacuum_ran = False
        dead_tuples_remaining = 0
        top_tables: List[Dict[str, Any]] = []
        if dialect == "postgresql":
            if vacuum_analyze:
                with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as raw_conn:
                    raw_conn.execute(text("VACUUM (ANALYZE)"))
                vacuum_ran = True

            stats = db.execute(
                text(
                    "SELECT relname, n_live_tup, n_dead_tup, pg_total_relation_size(relid) AS bytes "
                    "FROM pg_stat_user_tables ORDER BY bytes DESC, n_live_tup DESC LIMIT 15"
                )
            ).fetchall()
            dead_sum = db.execute(text("SELECT COALESCE(SUM(n_dead_tup), 0) FROM pg_stat_user_tables")).scalar() or 0
            dead_tuples_remaining = int(dead_sum)
            top_tables = [
                {
                    "table": r[0],
                    "live_rows": int(r[1]),
                    "dead_rows": int(r[2]),
                    "size_kb": round(float(r[3]) / 1024.0, 1),
                }
                for r in stats
            ]

        return {
            "dialect": dialect,
            "aligned": (len(db_only) == 0 and len(orm_only) == 0),
            "orm_table_count": len(orm_tables),
            "db_table_count": len(db_tables - {"alembic_version"}),
            "db_only_tables": db_only,
            "orm_only_tables": orm_only,
            "worker_heartbeats_before": hb_before,
            "worker_heartbeats_pruned": pruned_hb,
            "sequences_synchronized": synced_sequences,
            "vacuum_analyze_executed": vacuum_ran,
            "dead_tuples_remaining": dead_tuples_remaining,
            "top_tables": top_tables,
        }
