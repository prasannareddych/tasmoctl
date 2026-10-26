from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn
from contextlib import asynccontextmanager

from app.api.routes import router as api_router
from app.core.config import settings
from app.core.database import init_db
from app.services.scheduler import enforcer


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: initialise database schema
    await init_db()
    # Start background continuous state enforcement
    enforcer.start()
    yield
    # Shutdown: stop scheduler task
    await enforcer.stop()


app = FastAPI(
    title="tasmoctl",
    description="Resilient state-aware power coordinator and scheduler for Tasmota devices",
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Enable CORS for local development and LAN access
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

# Mount static files and assets
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
ASSETS_DIR = STATIC_DIR / "assets"
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def serve_index():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    # Fallback to legacy dashboard.html if present
    legacy_file = Path(__file__).resolve().parent / "dashboard.html"
    if legacy_file.exists():
        return FileResponse(legacy_file)
    return {"message": "tasmoctl running. Visit /docs for OpenAPI documentation."}


def run():
    uvicorn.run(
        "app.main:app",
        host=settings.listen_host,
        port=settings.listen_port,
        log_level=settings.log_level.lower(),
        reload=False,
    )


if __name__ == "__main__":
    run()
