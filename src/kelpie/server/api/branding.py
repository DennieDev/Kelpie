# SPDX-License-Identifier: AGPL-3.0-or-later
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from kelpie.models import Branding
from kelpie.server.deps import DB, AdminAccess

# Public: the login page shows the name and logo before anyone is signed in.
router = APIRouter(prefix="/api/branding", tags=["branding"])

MAX_LOGO_SIZE = 256 * 1024
LOGO_TYPES = ("image/svg+xml", "image/png", "image/webp")


class BrandingOut(BaseModel):
    # None means Kelpie's own.
    title: str | None
    logo_url: str | None


class BrandingIn(BaseModel):
    title: str | None = Field(default=None, max_length=60)


async def _branding(db: DB) -> Branding:
    branding = await db.get(Branding, 1)
    if branding is None:
        branding = Branding(id=1)
        db.add(branding)
    return branding


def branding_out(branding: Branding | None) -> BrandingOut:
    if branding is None:
        return BrandingOut(title=None, logo_url=None)
    logo_url = None
    if branding.logo is not None:
        logo_url = f"/api/branding/logo?v={int(branding.updated_at.timestamp())}"
    return BrandingOut(title=branding.title, logo_url=logo_url)


def _looks_like(data: bytes, content_type: str) -> bool:
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return False
    return "<svg" in text


@router.get("")
async def get_branding(db: DB) -> BrandingOut:
    return branding_out(await db.get(Branding, 1))


@router.get("/logo")
async def get_logo(db: DB) -> Response:
    branding = await db.get(Branding, 1)
    if branding is None or branding.logo is None or branding.logo_type is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No custom logo.")
    return Response(
        branding.logo,
        media_type=branding.logo_type,
        headers={
            # An SVG opened on its own could run scripts on this origin; the sandbox stops that.
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=86400",
        },
    )


@router.put("")
async def set_branding(body: BrandingIn, db: DB, access: AdminAccess) -> BrandingOut:
    branding = await _branding(db)
    branding.title = (body.title or "").strip() or None
    access.audit(db, "branding.update", details={"title": branding.title})
    await db.commit()
    await db.refresh(branding)
    return branding_out(branding)


@router.put("/logo")
async def set_logo(request: Request, db: DB, access: AdminAccess) -> BrandingOut:
    content_type = request.headers.get("content-type", "").split(";")[0].strip()
    if content_type not in LOGO_TYPES:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Upload the logo as SVG, PNG or WebP."
        )
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_LOGO_SIZE:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, "The logo can be at most 256 KiB."
            )
    if not _looks_like(data, content_type):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"The file isn't a valid {content_type} image."
        )
    branding = await _branding(db)
    branding.logo = data
    branding.logo_type = content_type
    access.audit(db, "branding.logo", details={"type": content_type, "size": len(data)})
    await db.commit()
    await db.refresh(branding)
    return branding_out(branding)


@router.delete("/logo")
async def remove_logo(db: DB, access: AdminAccess) -> BrandingOut:
    branding = await _branding(db)
    branding.logo = None
    branding.logo_type = None
    access.audit(db, "branding.logo", details={"removed": True})
    await db.commit()
    await db.refresh(branding)
    return branding_out(branding)
