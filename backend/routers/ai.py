import hashlib
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.config import SAMPLE_DATA_DIR, settings
from backend.database import get_db
from backend.models import (
    User,
    Document,
    Branch,
    Revision,
    CaseContext,
    AIRequest,
    new_id,
)
from backend.security import get_current_user, require_matter_access, compute_blocks_hash

router = APIRouter(prefix="/api", tags=["ai"])


class ContextCreateRequest(BaseModel):
    title: str
    instruction: str
    source_file_id: Optional[str] = None
    source_ref: str = ""


class AIRewriteRequest(BaseModel):
    document_id: str
    branch_id: str
    block_id: str
    selection_text: str
    instruction: str
    context_ids: List[str] = []


class AIDeliverRequest(BaseModel):
    attempt_number: Optional[int] = None
    proposed_text: Optional[str] = None
    simulate_error: Optional[str] = None


class AIFeedbackRequest(BaseModel):
    feedback: str


def _compute_context_hash(db: Session, matter_id: str, context_ids: List[str]) -> str:
    if not context_ids:
        return "none"
    ctxs = (
        db.query(CaseContext)
        .filter(
            CaseContext.matter_id == matter_id,
            CaseContext.id.in_(context_ids),
            CaseContext.is_active == True,  # noqa: E712
        )
        .order_by(CaseContext.id.asc())
        .all()
    )
    payload = [{"id": c.id, "instruction": c.instruction} for c in ctxs]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


@router.get("/matters/{matter_id}/contexts")
def list_contexts(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    ctxs = (
        db.query(CaseContext)
        .filter(CaseContext.matter_id == matter_id, CaseContext.is_active == True)  # noqa: E712
        .all()
    )
    return [
        {
            "id": c.id,
            "title": c.title,
            "instruction": c.instruction,
            "source_file_id": c.source_file_id,
            "source_ref": c.source_ref,
        }
        for c in ctxs
    ]


@router.post("/matters/{matter_id}/contexts")
def create_context(
    matter_id: str,
    req: ContextCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db, allowed_roles={"partner", "editor"})
    ctx = CaseContext(
        id=new_id("CTX"),
        matter_id=matter_id,
        title=req.title,
        instruction=req.instruction,
        source_file_id=req.source_file_id,
        source_ref=req.source_ref,
        created_by=user.id,
        is_active=True,
    )
    db.add(ctx)
    db.commit()
    return {"id": ctx.id, "title": ctx.title, "instruction": ctx.instruction}


@router.delete("/contexts/{ctx_id}")
def delete_context(
    ctx_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ctx = db.query(CaseContext).filter(CaseContext.id == ctx_id).first()
    if not ctx:
        raise HTTPException(status_code=404, detail="Context not found")
    require_matter_access(ctx.matter_id, user, db, allowed_roles={"partner", "editor"})
    ctx.is_active = False
    db.commit()
    return {"status": "deleted", "id": ctx_id}


@router.get("/matters/{matter_id}/ai/requests")
def list_ai_requests(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    reqs = (
        db.query(AIRequest)
        .filter(AIRequest.matter_id == matter_id)
        .order_by(AIRequest.created_at.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "document_id": r.document_id,
            "branch_id": r.branch_id,
            "input_revision_id": r.input_revision_id,
            "block_id": r.block_id,
            "selection_text": r.selection_text,
            "instruction": r.instruction,
            "attempt_number": r.attempt_number,
            "status": r.status,
            "proposed_text": r.proposed_text,
            "error_message": r.error_message,
            "feedback": r.feedback,
            "applied_revision_id": r.applied_revision_id,
        }
        for r in reqs
    ]


@router.post("/ai/rewrite")
def queue_ai_rewrite(
    req: AIRewriteRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == req.document_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})
    br = db.query(Branch).filter(Branch.id == req.branch_id, Branch.document_id == doc.id).first()
    if not br or not br.head_revision_id:
        raise HTTPException(status_code=404, detail="Branch not found")

    ctx_hash = _compute_context_hash(db, doc.matter_id, req.context_ids)
    ai_req = AIRequest(
        id=new_id("AI"),
        matter_id=doc.matter_id,
        document_id=doc.id,
        branch_id=br.id,
        user_id=user.id,
        input_revision_id=br.head_revision_id,
        block_id=req.block_id,
        selection_text=req.selection_text,
        instruction=req.instruction,
        context_ids_json=req.context_ids,
        context_snapshot_hash=ctx_hash,
        attempt_number=1,
        status="queued",
    )
    db.add(ai_req)
    db.commit()
    return {
        "id": ai_req.id,
        "status": ai_req.status,
        "attempt_number": ai_req.attempt_number,
        "input_revision_id": ai_req.input_revision_id,
    }


@router.post("/ai/requests/{req_id}/deliver")
def deliver_ai_reply(
    req_id: str,
    req: AIDeliverRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_req = db.query(AIRequest).filter(AIRequest.id == req_id).first()
    if not ai_req:
        raise HTTPException(status_code=404, detail="AI request not found")
    require_matter_access(ai_req.matter_id, user, db)

    if ai_req.status == "cancelled":
        raise HTTPException(status_code=409, detail="Request was cancelled; late reply rejected.")

    if req.attempt_number is not None and req.attempt_number != ai_req.attempt_number:
        raise HTTPException(
            status_code=409,
            detail=f"Stale attempt {req.attempt_number}; current attempt is {ai_req.attempt_number}.",
        )

    if req.simulate_error:
        ai_req.status = "failed"
        ai_req.error_message = req.simulate_error
        db.commit()
        return {"id": ai_req.id, "status": ai_req.status, "error_message": ai_req.error_message}

    # Load prepared demo reply (or call local Ollama if AI_MODE=ollama)
    proposed = req.proposed_text
    if not proposed and settings.ai_mode == "ollama":
        try:
            import httpx
            prompt = (
                f"Rewrite the following legal clause clearly and concisely.\n"
                f"Instruction: {ai_req.instruction}\n"
                f"Clause: {ai_req.selection_text}\n"
                f"Return only the rewritten clause text."
            )
            r = httpx.post(
                f"{settings.ollama_url}/api/generate",
                json={"model": settings.ollama_model, "prompt": prompt, "stream": False},
                timeout=15.0,
            )
            if r.status_code == 200:
                proposed = (r.json().get("response") or "").strip()
        except Exception:
            proposed = None

    if not proposed:
        ai_cases = json.loads((SAMPLE_DATA_DIR / "ai_cases.json").read_text(encoding="utf-8"))
        example = ai_cases.get("example", {})
        if "3,000,000" in ai_req.selection_text:
            proposed = example.get("proposed_text")
        else:
            base = ai_req.selection_text.strip().rstrip(".")
            proposed = f"{base}, subject to the terms and conditions mutually agreed by the Parties."

    ai_req.proposed_text = proposed
    ai_req.status = "waiting_for_review"
    db.commit()
    return {
        "id": ai_req.id,
        "status": ai_req.status,
        "proposed_text": ai_req.proposed_text,
        "attempt_number": ai_req.attempt_number,
    }


@router.post("/ai/requests/{req_id}/cancel")
def cancel_ai_request(
    req_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_req = db.query(AIRequest).filter(AIRequest.id == req_id).first()
    if not ai_req:
        raise HTTPException(status_code=404, detail="AI request not found")
    require_matter_access(ai_req.matter_id, user, db)
    ai_req.status = "cancelled"
    db.commit()
    return {"id": ai_req.id, "status": ai_req.status}


@router.post("/ai/requests/{req_id}/retry")
def retry_ai_request(
    req_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_req = db.query(AIRequest).filter(AIRequest.id == req_id).first()
    if not ai_req:
        raise HTTPException(status_code=404, detail="AI request not found")
    require_matter_access(ai_req.matter_id, user, db, allowed_roles={"partner", "editor"})
    ai_req.attempt_number += 1
    ai_req.status = "queued"
    ai_req.error_message = None
    ai_req.proposed_text = None
    db.commit()
    return {"id": ai_req.id, "status": ai_req.status, "attempt_number": ai_req.attempt_number}


@router.post("/ai/requests/{req_id}/accept")
def accept_ai_reply(
    req_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_req = db.query(AIRequest).filter(AIRequest.id == req_id).first()
    if not ai_req:
        raise HTTPException(status_code=404, detail="AI request not found")

    # Fresh permission check
    require_matter_access(ai_req.matter_id, user, db, allowed_roles={"partner", "editor"})

    if ai_req.status == "cancelled":
        raise HTTPException(status_code=409, detail="Cannot apply a cancelled AI request.")

    # Duplicate acceptance idempotency
    if ai_req.status == "completed" and ai_req.applied_revision_id:
        return {
            "status": "completed",
            "applied_revision_id": ai_req.applied_revision_id,
            "idempotent": True,
        }

    if ai_req.status != "waiting_for_review" or not ai_req.proposed_text:
        raise HTTPException(status_code=400, detail="AI request is not ready for acceptance.")

    # Check if branch changed since input_revision_id
    br = db.query(Branch).filter(Branch.id == ai_req.branch_id).first()
    if not br or br.head_revision_id != ai_req.input_revision_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document changed after AI request started. Cannot overwrite newer text.",
        )

    # Check if case context changed/removed
    current_ctx_hash = _compute_context_hash(db, ai_req.matter_id, ai_req.context_ids_json or [])
    if current_ctx_hash != ai_req.context_snapshot_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Case context changed or was removed while AI request was pending.",
        )

    head_rev = db.query(Revision).filter(Revision.id == br.head_revision_id).first()
    new_blocks = []
    for blk in (head_rev.blocks_snapshot if head_rev else []):
        b_copy = dict(blk)
        if b_copy["block_id"] == ai_req.block_id:
            b_copy["text"] = ai_req.proposed_text
            b_copy["runs"] = [{"text": ai_req.proposed_text, "bold": False, "italic": False}]
        new_blocks.append(b_copy)

    new_rev_id = new_id("REV")
    rev = Revision(
        id=new_rev_id,
        document_id=ai_req.document_id,
        branch_id=ai_req.branch_id,
        author_id=user.id,
        change_note=f"Accepted AI rewrite ({ai_req.id})",
        parent_revision_ids=[br.head_revision_id],
        blocks_snapshot=new_blocks,
        content_hash=compute_blocks_hash(new_blocks),
    )
    db.add(rev)
    br.head_revision_id = new_rev_id
    ai_req.status = "completed"
    ai_req.applied_revision_id = new_rev_id
    db.commit()
    return {"status": "completed", "applied_revision_id": new_rev_id}


@router.post("/ai/requests/{req_id}/reject")
def reject_ai_reply(
    req_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_req = db.query(AIRequest).filter(AIRequest.id == req_id).first()
    if not ai_req:
        raise HTTPException(status_code=404, detail="AI request not found")
    require_matter_access(ai_req.matter_id, user, db)
    ai_req.status = "cancelled"
    db.commit()
    return {"status": "rejected", "id": ai_req.id}


@router.post("/ai/requests/{req_id}/feedback")
def submit_ai_feedback(
    req_id: str,
    req: AIFeedbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_req = db.query(AIRequest).filter(AIRequest.id == req_id).first()
    if not ai_req:
        raise HTTPException(status_code=404, detail="AI request not found")
    require_matter_access(ai_req.matter_id, user, db)
    ai_req.feedback = req.feedback
    db.commit()
    return {"status": "ok", "id": ai_req.id, "feedback": ai_req.feedback}
