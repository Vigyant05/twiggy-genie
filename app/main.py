from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app import api, auth
from app.db import pool
from app.safety import Refusal


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with pool:
        yield


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(api.router)


@app.exception_handler(Refusal)
async def refused(request, error: Refusal):
    return JSONResponse({"code": error.code, "message": error.message}, error.status)


@app.get("/api/health")
async def health():
    async with pool.connection() as conn:
        row = await (await conn.execute("select count(*) as dishes from dishes")).fetchone()
    return {"ok": True, **row}
