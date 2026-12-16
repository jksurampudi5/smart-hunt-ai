from contextlib import asynccontextmanager
from fastapi import FastAPI

from .config import settings
from .database import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)


@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "app": settings.app_name,
        "db_path": str(settings.db_path),
    }
