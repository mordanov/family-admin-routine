import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

from app.main import app
from app import storage as storage_module
from auth_client import AuthenticatedUser

TEST_USER1 = "admin1"
TEST_USER2 = "admin2"

FAKE_USER = AuthenticatedUser(
    sub=TEST_USER1,
    grants=["family-admin-routine"],
    payload={"sub": TEST_USER1, "grants": ["family-admin-routine"]},
)


async def _passthrough_middleware(self, scope, receive, send):
    """Replace AuthMiddleware.__call__ to skip JWT validation in tests."""
    if scope["type"] in ("http", "websocket"):
        scope.setdefault("state", {})["user"] = FAKE_USER
    await self.app(scope, receive, send)


@pytest_asyncio.fixture(autouse=True)
async def patch_auth(monkeypatch):
    """Bypass AuthMiddleware for all tests by injecting a fake authenticated user."""
    monkeypatch.setattr("auth_client.middleware.AuthMiddleware.__call__", _passthrough_middleware)


@pytest.fixture(autouse=True)
def _force_local_backup_backend(monkeypatch):
    """Default tests assume the local-FS backup store; enforce it here."""
    monkeypatch.setenv("BACKUP_STORAGE_BACKEND", "local")
    storage_module.reset_store()
    yield
    storage_module.reset_store()


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_headers():
    return {"Authorization": "Bearer test-token"}
