from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.routing import APIRoute

from app.db import Base, get_engine
from app.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    # No migrations today: tables are created on start.
    Base.metadata.create_all(get_engine())
    yield


def _operation_id(route: APIRoute) -> str:
    # The web client names its functions after operation IDs.
    return route.name


app = FastAPI(title="postharmonic", lifespan=lifespan, generate_unique_id_function=_operation_id)
app.include_router(router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
