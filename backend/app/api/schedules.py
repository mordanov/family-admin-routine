from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.config import SITES
from app.scheduler import SiteSettings, set_settings

router = APIRouter()


@router.put("/sites/{site}/settings")
async def put_site_settings(site: str, settings: SiteSettings, _: str = Depends(get_current_user)):
    if site not in SITES:
        raise HTTPException(status_code=404, detail=f"Unknown site: {site}")
    cfg = SITES[site]
    known = {v["name"] for v in cfg["volumes"]}
    unknown = set(settings.volumes or []) - known
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown volumes: {sorted(unknown)}")
    chosen = known if settings.volumes is None else set(settings.volumes)
    if not (settings.db and cfg["db"]) and not chosen:
        raise HTTPException(status_code=422, detail="Select at least one thing to back up")
    set_settings(site, settings)
    return settings
