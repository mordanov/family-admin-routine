from contextlib import asynccontextmanager
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import auth, backups, ci, system
from app.config import BACKUPS_DIR


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    yield


app = FastAPI(title="Family Admin Routine", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Centralised auth service middleware — validates RS256 JWT on every request
from auth_client import AuthMiddleware
app.add_middleware(
    AuthMiddleware,
    app_name=os.environ.get("AUTH_APP_NAME", "family-admin-routine"),
    jwks_url=os.environ.get("AUTH_SERVICE_URL", "http://localhost:8000") + "/.well-known/jwks.json",
)

app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(backups.router, prefix="/api", tags=["backups"])
app.include_router(system.router, prefix="/api", tags=["system"])
app.include_router(ci.router, prefix="/api", tags=["ci"])


@app.get("/health")
async def health():
    return {"status": "ok"}
