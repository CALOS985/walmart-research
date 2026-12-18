"""SQL schema revision 1. All visitor research rows have an explicit owner."""
import os
import time
from pathlib import Path

from sqlalchemy import (JSON, Boolean, Column, Float, ForeignKey, Index, Integer,
                        MetaData, String, Table, Text, UniqueConstraint,
                        create_engine, delete, event, inspect, select)

metadata = MetaData()
revisions = Table("schema_revisions", metadata, Column("version", Integer, primary_key=True))
users = Table("users", metadata,
    Column("id", String(36), primary_key=True), Column("username", String(80), nullable=False, unique=True),
    Column("password_hash", Text, nullable=False), Column("role", String(16), nullable=False),
    Column("enabled", Boolean, nullable=False), Column("created_at", String(32), nullable=False),
    Column("last_login", String(32)), Column("settings", JSON, nullable=False))
account_emails = Table("account_emails", metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("address", String(254), nullable=False, unique=True),
    Column("verified_at", String(32), nullable=False))
email_codes = Table("email_codes", metadata,
    Column("challenge", String(64), primary_key=True), Column("digest", String(64), nullable=False),
    Column("expires", Float, nullable=False, index=True), Column("attempts", Integer, nullable=False))
sessions = Table("sessions", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("csrf", String(80), nullable=False), Column("expires", Float, nullable=False))
voc_models = Table("voc_models", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("provider", String(32), nullable=False), Column("model", String(160), nullable=False),
    Column("sealed_key", Text, nullable=False), Column("revision", String(36), nullable=False))
limits = Table("rate_limits", metadata, Column("key", String(160), primary_key=True),
    Column("count", Integer, nullable=False), Column("expires", Float, nullable=False))
audit = Table("audit_log", metadata, Column("id", Integer, primary_key=True),
    Column("actor_id", String(36)), Column("target_id", String(36)),
    Column("action", String(80), nullable=False), Column("created_at", String(32), nullable=False))
keywords = Table("keywords", metadata,
    Column("id", Integer, primary_key=True), Column("owner_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("keyword", String(200), nullable=False), Column("normalized", String(800), nullable=False),
    Column("enabled", Boolean, nullable=False), Column("schedule_kind", String(16), nullable=False),
    Column("schedule_value", String(16), nullable=False), Column("schedule_options", JSON(none_as_null=True)),
    Column("next_run_at", String(32)),
    Column("created_at", String(32), nullable=False), UniqueConstraint("owner_id", "normalized"))
runs = Table("runs", metadata,
    Column("id", String(36), primary_key=True), Column("owner_id", ForeignKey("users.id"), nullable=False),
    Column("keyword_id", ForeignKey("keywords.id"), nullable=False),
    Column("status", String(40), nullable=False), Column("collected_at", String(32), nullable=False),
    Column("site_host", String(40), nullable=False), Column("sort", String(20), nullable=False),
    Column("context_zip", String(16), nullable=False), Column("data", JSON, nullable=False))
Index("ix_runs_owner_keyword_time", runs.c.owner_id, runs.c.keyword_id, runs.c.collected_at)
Index("ix_runs_queue", runs.c.status, runs.c.collected_at)
products = Table("products", metadata,
    Column("owner_id", ForeignKey("users.id"), primary_key=True), Column("site_host", String(40), primary_key=True),
    Column("item_id", String(20), primary_key=True), Column("data", JSON, nullable=False))
pages = Table("search_pages", metadata,
    Column("owner_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("run_id", ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True), Column("page", Integer, primary_key=True),
    Column("row_count", Integer, nullable=False), Column("fingerprint", String(128), nullable=False), Column("actual_zip", String(5)))
observations = Table("observations", metadata,
    Column("owner_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("run_id", ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True), Column("item_id", String(20), primary_key=True),
    Column("rank", Integer, nullable=False), Column("organic_rank", Integer), Column("page", Integer, nullable=False),
    Column("position", Integer, nullable=False), Column("sponsored", Boolean, nullable=False),
    Column("price", Float), Column("rating", Float), Column("rating_count", Integer), Column("review_count", Integer),
    Column("order_limit", Integer),
    Column("order_limit_at", String(32)),
    Column("snapshot_meta", JSON),
    Column("metric_source", String(16)), Column("price_source", String(16)))
inventory_archive = Table("inventory_archive", metadata,
    Column("owner_id", ForeignKey("users.id"), nullable=False),
    Column("run_id", ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True),
    Column("item_id", String(20), primary_key=True), Column("observed_at", String(32), primary_key=True),
    Column("order_limit", Integer, nullable=False), Column("zip_code", String(5)), Column("source", String(16)))
occurrences = Table("occurrences", metadata,
    Column("owner_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("run_id", ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True),
    Column("page", Integer, primary_key=True), Column("position", Integer, primary_key=True),
    Column("item_id", String(20), nullable=False), Column("rank", Integer, nullable=False), Column("sponsored", Boolean, nullable=False))
reviews = Table("review_dates", metadata,
    Column("owner_id", ForeignKey("users.id"), primary_key=True), Column("site_host", String(40), primary_key=True),
    Column("item_id", String(20), primary_key=True), Column("review_key", String(1000), primary_key=True),
    Column("date", String(10), nullable=False), Column("collected_at", String(32), nullable=False))
worker_state = Table("worker_state", metadata, Column("id", Integer, primary_key=True),
    Column("heartbeat", Float, nullable=False))


top100_runs = Table("top100_runs", metadata,
    Column("id", String(36), primary_key=True),
    Column("owner_id", ForeignKey("users.id"), nullable=False),
    Column("created_at", String(32), nullable=False),
    Column("status", String(24), nullable=False),
    Column("data", JSON, nullable=False))
Index("ix_top100_runs_owner_time", top100_runs.c.owner_id, top100_runs.c.created_at)

top100_items = Table("top100_items", metadata,
    Column("run_id", ForeignKey("top100_runs.id", ondelete="CASCADE"), primary_key=True),
    Column("item_id", String(20), primary_key=True),
    Column("rank", Integer, nullable=False),
    Column("detail", String(10), nullable=False),
    Column("data", JSON, nullable=False),
    UniqueConstraint("run_id", "rank"))

top100_batches = Table("top100_batches", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("data", JSON, nullable=False))

keyword_batches = Table("keyword_batches", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("data", JSON, nullable=False))

agent_channels = Table("agent_channels", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("data", JSON, nullable=False))

agent_requests = Table("agent_requests", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("lease", String(36), nullable=False),
    Column("token", String(36), nullable=False), Column("expires", Float, nullable=False))

agent_threads = Table("agent_threads", metadata,
    Column("id", String(36), primary_key=True),
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("title", String(80), nullable=False),
    Column("updated_at", String(32), nullable=False), Column("data", JSON, nullable=False))
Index("ix_agent_owner_updated", agent_threads.c.owner_id, agent_threads.c.updated_at)

workspace_entries = Table("workspace_entries", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("section", String(16), primary_key=True), Column("scope", String(80), primary_key=True),
    Column("id", String(36), primary_key=True), Column("name", String(50), nullable=False),
    Column("updated_at", String(32), nullable=False), Column("data", JSON, nullable=False))

watchlists = Table("watchlists", metadata,
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("data", JSON, nullable=False))

top100_presets = Table("top100_presets", metadata,
    Column("id", String(36), primary_key=True),
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(80), nullable=False), Column("url", String(2000), nullable=False),
    Column("created_at", String(32), nullable=False), UniqueConstraint("owner_id", "url"))

voc_jobs = Table("voc_jobs", metadata,
    Column("id", String(36), primary_key=True),
    Column("owner_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", String(32), nullable=False), Column("status", String(20), nullable=False),
    Column("data", JSON, nullable=False))
Index("ix_voc_jobs_owner_created", voc_jobs.c.owner_id, voc_jobs.c.created_at)

voc_reviews = Table("voc_reviews", metadata,
    Column("job_id", ForeignKey("voc_jobs.id", ondelete="CASCADE"), primary_key=True),
    Column("review_id", String(180), primary_key=True),
    Column("ordinal", Integer, nullable=False), Column("data", JSON, nullable=False))


def clear_research_data(c, uid):
    # Child observations, product lists and comment rows are deleted by their parent foreign keys.
    for table in (agent_requests, agent_threads, agent_channels, workspace_entries, keyword_batches, watchlists, top100_batches, top100_presets, top100_runs, voc_jobs, voc_models, runs, keywords, products, reviews):
        c.execute(delete(table).where(table.c.owner_id == uid))


def make_engine(url):
    if url.startswith("sqlite:///"):
        target = url.removeprefix("sqlite:///")
        if target != ":memory:":
            Path(target).resolve().parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, pool_pre_ping=True,
        connect_args={"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {})
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def configure(dbapi, _):
            dbapi.execute("PRAGMA foreign_keys=ON")
            dbapi.execute("PRAGMA journal_mode=WAL")
    return engine


def initialize(engine):
    with engine.begin() as c:
        # Serialize schema setup when Web and Worker start together during an upgrade.
        if c.dialect.name == "postgresql":
            c.exec_driver_sql("SELECT pg_advisory_xact_lock(5023253)")
        if c.dialect.name == "sqlite":
            c.exec_driver_sql("BEGIN IMMEDIATE")
        metadata.create_all(c)
        version = c.execute(select(revisions.c.version)).scalar()
        if version is None:
            c.execute(revisions.insert().values(version=1))
        elif version != 1:
            raise RuntimeError("数据库版本与程序不一致，请先升级程序，禁止自动覆盖。")
        existing = {column["name"] for column in inspect(c).get_columns("observations")}
        conditional = "IF NOT EXISTS " if c.dialect.name == "postgresql" else ""
        if "schedule_options" not in {column["name"] for column in inspect(c).get_columns("keywords")}:
            c.exec_driver_sql(f"ALTER TABLE keywords ADD COLUMN {conditional}schedule_options JSON")
        for name, sql_type in (("order_limit", "INTEGER"), ("order_limit_at", "VARCHAR(32)"), ("snapshot_meta", "JSON")):
            if name not in existing:
                c.exec_driver_sql(f"ALTER TABLE observations ADD COLUMN {conditional}{name} {sql_type}")
        if c.execute(select(worker_state.c.id)).scalar() is None:
            c.execute(worker_state.insert().values(id=1, heartbeat=0))


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/research-server.sqlite3")
