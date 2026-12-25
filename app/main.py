from fastapi import FastAPI

app = FastAPI(title="Twiggy")


@app.get("/api/health")
async def health():
    return {"ok": True}
