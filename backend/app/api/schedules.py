from fastapi import APIRouter, Depends, HTTPException

from app.auth import get_current_user
from app.config import SITES
from app.scheduler import Schedule, set_schedule

router = APIRouter()


@router.put("/schedules/{site}")
async def put_schedule(site: str, spec: Schedule, _: str = Depends(get_current_user)):
    if site not in SITES:
        raise HTTPException(status_code=404, detail=f"Unknown site: {site}")
    set_schedule(site, spec)
    return spec


@router.delete("/schedules/{site}")
async def delete_schedule(site: str, _: str = Depends(get_current_user)):
    if site not in SITES:
        raise HTTPException(status_code=404, detail=f"Unknown site: {site}")
    set_schedule(site, None)
    return {"ok": True}
