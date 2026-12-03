from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from dbos import DBOS
from fastapi import FastAPI
from fastapi.routing import APIRoute
from sqlalchemy import text

from app.compute import router as compute_router
from app.config import get_settings
from app.db import Base, get_engine
from app.joblogs import router as joblogs_router
from app.market import router as market_router
from app.routes import router
from app.web_proxy import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # No migrations today: tables are created on start. create_all never changes an existing
    # column, so a widened one is altered here; widening a varchar in Postgres is idempotent.
    engine = get_engine()
    Base.metadata.create_all(engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE projects ALTER COLUMN origin_hit_id TYPE varchar(64)"))
            # Parallel tracks: a project has one run per track under its main run.
            for stmt in (
                "ALTER TABLE runs DROP CONSTRAINT IF EXISTS runs_project_id_key",
                "ALTER TABLE runs ADD COLUMN IF NOT EXISTS parent_id varchar(32)",
                "ALTER TABLE runs ADD COLUMN IF NOT EXISTS track varchar(8)",
                "ALTER TABLE runs ADD COLUMN IF NOT EXISTS hypothesis_ids json",
                "ALTER TABLE runs ADD COLUMN IF NOT EXISTS findings json",
                "ALTER TABLE runs ADD COLUMN IF NOT EXISTS failure varchar(300)",
                "CREATE INDEX IF NOT EXISTS ix_runs_parent_id ON runs (parent_id)",
                "CREATE INDEX IF NOT EXISTS ix_runs_project_id ON runs (project_id)",
            ):
                conn.execute(text(stmt))
    st = get_settings()
    if not st.dbos_enabled:
        yield
        return
    # Its checkpoints live in the `dbos` schema of the same database. On launch DBOS resumes
    # every pending workflow, which is how a restarted API picks its runs back up. It resumes
    # only workflows of its own application version, which by default is a hash of the code,
    # so a deploy would orphan runs in flight; the version is pinned to the first deploy's hash.
    DBOS(
        config={
            "name": "postharmonic",
            "system_database_url": st.database_url.get_secret_value(),
            "application_version": "596455bd1e2dd8cc73d217aaf38fd4dc",
        }
    )
    DBOS.launch()
    yield
    DBOS.destroy()


def _operation_id(route: APIRoute) -> str:
    # The web client names its functions after operation IDs.
    return route.name


app = FastAPI(title="postharmonic", lifespan=lifespan, generate_unique_id_function=_operation_id)
app.include_router(router)
app.include_router(web_router)
app.include_router(market_router)
app.include_router(compute_router)
app.include_router(joblogs_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
