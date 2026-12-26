from contextlib import asynccontextmanager
from pathlib import Path

import psycopg
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import agent, api, auth, group, mcp_server, voice
from app.db import pool
from app.safety import Refusal
from app.security import Shield

FRONTEND = Path(__file__).parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with pool, mcp_server.mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy", lifespan=lifespan)
app.add_middleware(Shield)
app.include_router(auth.router)
app.include_router(api.router)
app.include_router(agent.router)
app.include_router(voice.router)
app.include_router(group.router)


@app.exception_handler(Refusal)
async def refused(request, error: Refusal):
    return JSONResponse({"code": error.code, "message": error.message}, error.status)


@app.exception_handler(psycopg.DataError)
async def unusable(request, error: psycopg.DataError):
    # Such as a null character, which JSON allows and Postgres does not.
    return JSONResponse({"code": "BAD_INPUT", "message": "That contains something Twiggy cannot read"}, 422)


@app.get("/api/health")
async def health():
    async with pool.connection() as conn:
        row = await (await conn.execute("select count(*) as dishes from dishes")).fetchone()
    return {"ok": True, **row}


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/genie", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/signin", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/profile", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/orders", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/orders/{order_id}", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/group/{group_id}", methods=["GET", "HEAD"], include_in_schema=False)
@app.api_route("/restaurant/{restaurant_id}", methods=["GET", "HEAD"], include_in_schema=False)
async def page():
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


app.mount("/", mcp_server.http_app)  # serves /mcp. Last, because it catches every other path
