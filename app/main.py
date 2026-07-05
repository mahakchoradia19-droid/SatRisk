from __future__ import annotations

from pathlib import Path

try:
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
except ModuleNotFoundError as exc:
    raise RuntimeError(
        "FastAPI is not installed yet. Run `pip install -r requirements.txt`, or use "
        "`python3 scripts/demo_server.py` for the no-install demo."
    ) from exc

from app.api.platform_routes import platform_router
from app.api.routes import router
from app.monitoring.scheduler import monitoring_scheduler
from app.portfolio.store import portfolio_store

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="GeoRisk Copilot",
    version="0.1.0",
    description=(
        "API-first platform that converts satellite-like raster signals into flood, built-up, "
        "vegetation, and exposure vectors with asset-risk scores and evidence-backed explanations."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)
app.include_router(platform_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.on_event("startup")
def start_portfolio_monitoring() -> None:
    if any(portfolio.monitoring_enabled for portfolio in portfolio_store.list()):
        monitoring_scheduler.start()


@app.get("/", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
