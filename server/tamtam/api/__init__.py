"""Routes de l'API, toutes sous /api/v1."""
from fastapi import APIRouter

from . import admin, ai, auth, bio, connect, inbox, insights, library, music, post_groups, posts, preparation, projects, releases, series, videos, visuals

router = APIRouter(prefix="/api/v1")
for module in (auth, projects, connect, posts, post_groups, preparation, admin, ai, insights, inbox, bio, releases, library, visuals, videos, music, series):
    router.include_router(module.router)
