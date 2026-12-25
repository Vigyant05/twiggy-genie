from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse

from app import api, auth, mcp_server
from app.db import pool
from app.safety import Refusal


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with pool, mcp_server.mcp.session_manager.run():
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


@app.get("/", include_in_schema=False)
async def home():
    return RedirectResponse("/docs")


app.mount("/", mcp_server.http_app)  # serves /mcp. Last, because it catches every other path
