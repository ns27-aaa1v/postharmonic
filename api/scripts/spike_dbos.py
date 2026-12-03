import os
import time
from contextlib import asynccontextmanager

from dbos import DBOS, SetWorkflowID
from fastapi import FastAPI

LOG = os.environ["SPIKE_LOG"]

DBOS(config={
    "name": "spike",
    "system_database_url": "postgresql+psycopg://postharmonic:postharmonic@localhost:54329/postharmonic",
})


def mark(name: str) -> None:
    with open(LOG, "a") as f:
        f.write(f"{name} {time.time():.1f}\n")


@DBOS.step()
async def step_a() -> None:
    mark("step_a")


@DBOS.step()
async def step_b() -> None:
    mark("step_b")


@DBOS.workflow()
async def wf() -> str:
    await step_a()
    await DBOS.sleep_async(20)
    await step_b()
    return "done"


@asynccontextmanager
async def lifespan(app: FastAPI):
    DBOS.launch()
    yield
    DBOS.destroy()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/start")
async def start():
    with SetWorkflowID("spike-1"):
        h = await DBOS.start_workflow_async(wf)
    return {"id": h.get_workflow_id()}
