"""Preview host: mounts the standalone cardano-kb-api (at /app/cardano-kb-api) under /api for the preview URL.
The API itself is independent of this file; production runs `uvicorn app.main:app` from the cardano-kb-api repository."""
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")
sys.path.insert(0, os.environ["KB_APP_DIR"])

from fastapi import FastAPI  # noqa: E402

from app.main import app as kb_app  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with kb_app.router.lifespan_context(kb_app):
        yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/api", kb_app)
