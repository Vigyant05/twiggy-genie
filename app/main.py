from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import auth
from app.db import pool


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with pool:
        yield


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.include_router(auth.router)


@app.get("/api/health")
async def health():
    async with pool.connection() as conn:
        row = await (await conn.execute("select count(*) as dishes from dishes")).fetchone()
    return {"ok": True, **row}
