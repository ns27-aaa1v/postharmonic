from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from dbos import DBOS
from fastapi import FastAPI
from fastapi.routing import APIRoute

from app.compute import router as compute_router
from app.config import get_settings
from app.db import Base, get_engine
from app.market import router as market_router
from app.routes import router
from app.web_proxy import router as web_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # No migrations today: tables are created on start.
    Base.metadata.create_all(get_engine())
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


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
