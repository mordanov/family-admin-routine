import json
import os

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-admin-routine-secret")
ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 24
REMEMBER_ME_EXPIRE_DAYS = 30

BACKUPS_DIR = os.getenv("BACKUPS_DIR", "/app/backups")

# Two users from environment
USERS = {
    os.getenv("ADMIN_USER1_USERNAME", "admin1"): os.getenv("ADMIN_USER1_PASSWORD", ""),
    os.getenv("ADMIN_USER2_USERNAME", "admin2"): os.getenv("ADMIN_USER2_PASSWORD", ""),
}

# Sites to back up. In production the list comes from backup-targets.json, which web-folders'
# db-password-sync renders from sites.yaml + .env on every `compose up` (no secrets in it).
#   db:      {name, owner} or None   dumps/restores use the admin role below, not per-site passwords
#   volumes: [{name, key}]           key = docker-compose volume key; resolved via the Docker API
TARGETS_FILE = os.getenv("BACKUP_TARGETS_FILE", "/etc/admin-routine/targets/backup-targets.json")
DB_HOST = os.getenv("BACKUP_DB_HOST", "recipes-db")
ADMIN_DB_USER = os.getenv("RECIPES_POSTGRES_USER", "")
ADMIN_DB_PASSWORD = os.getenv("RECIPES_POSTGRES_PASSWORD", "")


def _load_targets(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)["sites"]
    except FileNotFoundError:
        return {}


# Dev/test fallback when no targets file is mounted.
_DEV_SITES: dict = {
    name: {
        "db": {"name": name.replace("-", "_"), "owner": name.replace("-", "_") + "_user"},
        "volumes": [{"name": v, "key": f"{name.replace('-', '_')}_{v}_data"} for v in vols],
    }
    for name, vols in {
        "family-kitchen-recipes": ["uploads", "documents"],
        "poetry-site": ["uploads"],
        "news-site": ["photos"],
        "budget-site": ["uploads"],
        "reminders-app": [],
        "family-archive": ["thumbnails"],
        "servinga-dashboard": ["prometheus_data"],
        "portuguese-expenses": ["uploads"],
    }.items()
}

SITES: dict = _load_targets(TARGETS_FILE) or _DEV_SITES

# GitHub Actions CI panel
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_OWNER = os.getenv("GITHUB_OWNER", "")

# Path to the YAML file listing repos to show in the CI panel.
# Mount it as a read-only volume: ./ci-repos.yaml:/etc/admin-routine/ci-repos.yaml:ro
CI_REPOS_FILE = os.getenv("CI_REPOS_FILE", "/etc/admin-routine/ci-repos.yaml")
