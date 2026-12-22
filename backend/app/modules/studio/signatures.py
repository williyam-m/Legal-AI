"""Authenticated typed signatures on shared draft versions."""
import asyncio
import hashlib
import uuid

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from app.core.database import commit
from app.core.deps import DB, ClientUser, CurrentUser
from app.core.errors import bad_request, forbidden, not_found
from app.core.ratelimit import hit
from app.core.security import verify_password
from app.modules.studio import drafting, service, textops
from app.modules.studio.models import DraftSignature

router = APIRouter(tags=["draft signatures"])
CONSENT = "I have reviewed this version and intend to sign it electronically using my typed name."


class Signature(BaseModel):
    version: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=120)
    password: SecretStr = Field(min_length=1, max_length=256)
    consent: bool


async def check_share(db, draft, version, request_signature):
    if version is not None and version != draft.version:
        raise bad_request("The draft changed. Reload it before sharing.")
    if request_signature and (not version or textops.open_blanks(draft.body)):
        raise bad_request("Review the current version and fill every blank before requesting a signature.")
    if await db.scalar(select(DraftSignature.id).where(
            DraftSignature.draft_id == draft.id, DraftSignature.version == draft.version)):
        raise bad_request("This version has already been signed.")
    draft.signature_requested = request_signature


@router.post("/drafts/{draft_id}/sign")
async def sign(draft_id: uuid.UUID, body: Signature, principal: ClientUser, db: DB) -> dict:
    await hit(f"sign:{principal.id}", 5, 300)
    if not body.consent or " ".join(body.name.split()).casefold() != " ".join(principal.user.full_name.split()).casefold():
        raise bad_request("Enter your full account name and confirm your intent to sign.")
    valid = await asyncio.to_thread(verify_password, principal.user.password_hash, body.password.get_secret_value())
    if not valid:
        raise forbidden("Check your account password.")
    draft = await service.get_draft_for(db, principal, draft_id, lock=True)
    if draft.version != body.version or not draft.signature_requested or draft.status != "client_review":
        raise bad_request("This version is no longer waiting for signature. Refresh the draft.")
    if not draft.body.strip() or textops.open_blanks(draft.body):
        raise bad_request("Ask your lawyer to complete the draft first.")
    db.add(DraftSignature(
        draft_id=draft.id, tenant_id=draft.tenant_id, signer_id=principal.id, version=draft.version,
        record={"draft_id": str(draft.id), "name": body.name.strip(), "consent": CONSENT, "title": draft.title, "body": draft.body,
                "sha256": hashlib.sha256(draft.body.encode()).hexdigest(), "shared_at": draft.shared_at.isoformat()},
    ))
    await drafting.respond(db, principal, draft, "approve", f"Signed electronically by {body.name.strip()}")
    await commit(db)
    return await drafting.detail(db, principal, draft)


def visible(principal):
    if principal.is_client:
        return DraftSignature.signer_id == principal.id
    if principal.is_lawyer and principal.tenant_id:
        return DraftSignature.tenant_id == principal.tenant_id
    raise forbidden()


@router.get("/signatures")
async def receipts(principal: CurrentUser, db: DB, offset: int = Query(0, ge=0, le=1000000)):
    rows = (await db.scalars(select(DraftSignature).where(visible(principal)).order_by(
        DraftSignature.created_at.desc(), DraftSignature.id).limit(16).offset(offset))).all()
    return {"items": [{"id": r.id, "version": r.version, "signed_at": r.created_at,
                       "name": (r.record or {}).get("name"), "title": (r.record or {}).get("title")}
                      for r in rows[:15]], "more": len(rows) > 15}


@router.get("/signatures/{receipt_id}/export")
async def export(receipt_id: uuid.UUID, principal: CurrentUser, db: DB, original: bool = False):
    row = await db.scalar(select(DraftSignature).where(DraftSignature.id == receipt_id, visible(principal)))
    if not row or not row.record:
        raise not_found("Signature")
    r = row.record
    if original:
        return JSONResponse({**r, "id": str(row.id), "version": row.version,
                             "signed_at": row.created_at.isoformat()},
                            headers={"Content-Disposition": 'attachment; filename="signature-record.json"',
                                     "Cache-Control": "private, no-store"})
    report = textops.build_report_docx(r["title"], [
        (f"Version {row.version}", r["body"].splitlines()),
        ("Electronic signature record", [r["consent"], f"Typed name · {r['name']}", f"Signed · {row.created_at.isoformat()}",
                                         f"Shared · {r['shared_at']}", "Authentication · Account password",
                                         f"Record · {row.id}", f"Original UTF-8 text SHA-256 · {r['sha256']}"]),
    ])
    return Response(report, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": 'attachment; filename="signed-version.docx"',
                             "Cache-Control": "private, no-store"})
