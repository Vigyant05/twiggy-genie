from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import api, auth, mcp_server
from app.db import pool
from app.safety import Refusal

FRONTEND = Path(__file__).parent.parent / "frontend"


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
@app.get("/signin", include_in_schema=False)
@app.get("/profile", include_in_schema=False)
@app.get("/orders", include_in_schema=False)
@app.get("/orders/{order_id}", include_in_schema=False)
@app.get("/restaurant/{restaurant_id}", include_in_schema=False)
async def page():
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")


app.mount("/", mcp_server.http_app)  # serves /mcp. Last, because it catches every other path
