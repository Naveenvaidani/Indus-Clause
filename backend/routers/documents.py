from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    User,
    Document,
    Branch,
    Revision,
    IdempotencyRecord,
    AnchoredComment,
    EvidenceItem,
    new_id,
)
from backend.security import get_current_user, require_matter_access, compute_blocks_hash
from backend.services.doc_io import export_blocks_to_docx
from backend.services.ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["documents"])


class SaveRevisionRequest(BaseModel):
    blocks: List[Dict[str, Any]]
    change_note: str = "Autosave"
    expected_revision_id: Optional[str] = None
    operation_id: Optional[str] = None


class RestoreRevisionRequest(BaseModel):
    target_revision_id: str
    change_note: Optional[str] = None


class CommentCreateRequest(BaseModel):
    block_id: str
    exact_quote: str
    context_before: str = ""
    context_after: str = ""
    body: str


class CommentUpdateRequest(BaseModel):
    status: str  # open, resolved


class EvidenceCorrectionRequest(BaseModel):
    lawyer_correction: str


def _reanchor_comments(
    db: Session,
    document_id: str,
    branch_id: str,
    new_blocks: List[Dict[str, Any]],
):
    """
    Re-anchor comments when paragraphs move; mark 'unresolved' if deleted.
    """
    comments = (
        db.query(AnchoredComment)
        .filter(
            AnchoredComment.document_id == document_id,
            AnchoredComment.branch_id == branch_id,
        )
        .all()
    )
    block_map = {b["block_id"]: b for b in new_blocks}
    for c in comments:
        if c.block_id in block_map:
            c.location_status = "anchored"
        else:
            # Try matching by exact_quote in any remaining block
            matched = next(
                (b for b in new_blocks if c.exact_quote and c.exact_quote in b.get("text", "")),
                None,
            )
            if matched:
                c.block_id = matched["block_id"]
                c.location_status = "anchored"
            else:
                c.location_status = "unresolved"


@router.get("/matters/{matter_id}/documents")
def list_documents(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    docs = db.query(Document).filter(Document.matter_id == matter_id).all()
    return [
        {
            "id": d.id,
            "matter_id": d.matter_id,
            "folder_id": d.folder_id,
            "source_file_id": d.source_file_id,
            "title": d.title,
            "updated_at": d.updated_at.isoformat() if d.updated_at else None,
        }
        for d in docs
    ]


@router.get("/documents/{doc_id}")
def get_document(
    doc_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db)
    branches = db.query(Branch).filter(Branch.document_id == doc_id).all()
    default_branch = next((b for b in branches if b.is_default), branches[0] if branches else None)
    head_rev = None
    if default_branch and default_branch.head_revision_id:
        head_rev = db.query(Revision).filter(Revision.id == default_branch.head_revision_id).first()
    return {
        "id": doc.id,
        "matter_id": doc.matter_id,
        "title": doc.title,
        "source_file_id": doc.source_file_id,
        "branches": [
            {
                "id": b.id,
                "name": b.name,
                "head_revision_id": b.head_revision_id,
                "base_revision_id": b.base_revision_id,
                "is_default": b.is_default,
            }
            for b in branches
        ],
        "active_branch_id": default_branch.id if default_branch else None,
        "head_revision": {
            "id": head_rev.id,
            "blocks": head_rev.blocks_snapshot,
            "content_hash": head_rev.content_hash,
            "created_at": head_rev.created_at.isoformat() if head_rev.created_at else None,
        } if head_rev else None,
    }


@router.get("/documents/{doc_id}/branches/{branch_id}")
def get_branch(
    doc_id: str,
    branch_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db)
    br = db.query(Branch).filter(Branch.id == branch_id, Branch.document_id == doc_id).first()
    if not br:
        raise HTTPException(status_code=404, detail="Branch not found")
    revs = (
        db.query(Revision)
        .filter(Revision.branch_id == branch_id)
        .order_by(Revision.created_at.desc())
        .all()
    )
    head_rev = next((r for r in revs if r.id == br.head_revision_id), revs[0] if revs else None)
    return {
        "branch": {
            "id": br.id,
            "name": br.name,
            "head_revision_id": br.head_revision_id,
            "base_revision_id": br.base_revision_id,
        },
        "head_revision": {
            "id": head_rev.id,
            "blocks": head_rev.blocks_snapshot,
            "content_hash": head_rev.content_hash,
            "change_note": head_rev.change_note,
            "created_at": head_rev.created_at.isoformat() if head_rev.created_at else None,
        } if head_rev else None,
        "revisions": [
            {
                "id": r.id,
                "author_id": r.author_id,
                "change_note": r.change_note,
                "parent_revision_ids": r.parent_revision_ids,
                "content_hash": r.content_hash,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in revs
        ],
    }


@router.post("/documents/{doc_id}/branches/{branch_id}/save")
async def save_revision(
    doc_id: str,
    branch_id: str,
    req: SaveRevisionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})

    # Idempotency check
    if req.operation_id:
        existing_op = (
            db.query(IdempotencyRecord)
            .filter(IdempotencyRecord.operation_id == req.operation_id)
            .first()
        )
        if existing_op:
            return existing_op.response_json

    br = db.query(Branch).filter(Branch.id == branch_id, Branch.document_id == doc_id).first()
    if not br:
        raise HTTPException(status_code=404, detail="Branch not found")

    if req.expected_revision_id and br.head_revision_id != req.expected_revision_id:
        head_rev = db.query(Revision).filter(Revision.id == br.head_revision_id).first()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Version conflict: document was updated by another user.",
                "current_revision_id": br.head_revision_id,
                "current_blocks": head_rev.blocks_snapshot if head_rev else [],
            },
        )

    new_rev_id = new_id("REV")
    content_hash = compute_blocks_hash(req.blocks)
    parent_ids = [br.head_revision_id] if br.head_revision_id else []

    rev = Revision(
        id=new_rev_id,
        document_id=doc_id,
        branch_id=branch_id,
        author_id=user.id,
        change_note=req.change_note,
        parent_revision_ids=parent_ids,
        blocks_snapshot=req.blocks,
        content_hash=content_hash,
    )
    db.add(rev)
    br.head_revision_id = new_rev_id
    _reanchor_comments(db, doc_id, branch_id, req.blocks)

    resp = {
        "status": "saved",
        "revision_id": new_rev_id,
        "content_hash": content_hash,
        "branch_id": branch_id,
    }
    if req.operation_id:
        db.add(IdempotencyRecord(
            operation_id=req.operation_id,
            user_id=user.id,
            endpoint="save_revision",
            response_json=resp,
        ))
    db.commit()

    await ws_manager.broadcast(doc_id, branch_id, {
        "type": "revision_saved",
        "revision_id": new_rev_id,
        "author_id": user.id,
        "author_name": user.name,
        "blocks": req.blocks,
    })
    return resp


@router.post("/documents/{doc_id}/branches/{branch_id}/restore")
def restore_revision(
    doc_id: str,
    branch_id: str,
    req: RestoreRevisionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})

    br = db.query(Branch).filter(Branch.id == branch_id, Branch.document_id == doc_id).first()
    target_rev = db.query(Revision).filter(Revision.id == req.target_revision_id, Revision.document_id == doc_id).first()
    if not br or not target_rev:
        raise HTTPException(status_code=404, detail="Branch or target revision not found")

    new_rev_id = new_id("REV")
    rev = Revision(
        id=new_rev_id,
        document_id=doc_id,
        branch_id=branch_id,
        author_id=user.id,
        change_note=req.change_note or f"Restored from {target_rev.id}",
        parent_revision_ids=[br.head_revision_id] if br.head_revision_id else [],
        blocks_snapshot=target_rev.blocks_snapshot,
        content_hash=target_rev.content_hash,
    )
    db.add(rev)
    br.head_revision_id = new_rev_id
    _reanchor_comments(db, doc_id, branch_id, target_rev.blocks_snapshot)
    db.commit()
    return {"status": "restored", "revision_id": new_rev_id, "restored_from": target_rev.id}


@router.get("/documents/{doc_id}/branches/{branch_id}/export-docx")
def export_docx(
    doc_id: str,
    branch_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db)
    br = db.query(Branch).filter(Branch.id == branch_id, Branch.document_id == doc_id).first()
    if not br or not br.head_revision_id:
        raise HTTPException(status_code=404, detail="Branch not found")
    rev = db.query(Revision).filter(Revision.id == br.head_revision_id).first()
    docx_bytes = export_blocks_to_docx(rev.blocks_snapshot if rev else [], title=doc.title)
    filename = f"{doc.title.replace(' ', '_')}_{br.name}.docx"
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/documents/{doc_id}/branches/{branch_id}/comments")
def list_comments(
    doc_id: str,
    branch_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db)
    comments = (
        db.query(AnchoredComment)
        .filter(AnchoredComment.document_id == doc_id, AnchoredComment.branch_id == branch_id)
        .order_by(AnchoredComment.created_at.asc())
        .all()
    )
    return [
        {
            "id": c.id,
            "block_id": c.block_id,
            "exact_quote": c.exact_quote,
            "context_before": c.context_before,
            "context_after": c.context_after,
            "body": c.body,
            "author_id": c.author_id,
            "status": c.status,
            "location_status": c.location_status,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in comments
    ]


@router.post("/documents/{doc_id}/branches/{branch_id}/comments")
def create_comment(
    doc_id: str,
    branch_id: str,
    req: CommentCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor", "invited_reviewer"})
    br = db.query(Branch).filter(Branch.id == branch_id, Branch.document_id == doc_id).first()
    if not br or not br.head_revision_id:
        raise HTTPException(status_code=404, detail="Branch not found")
    cmt = AnchoredComment(
        id=new_id("CMT"),
        document_id=doc_id,
        branch_id=branch_id,
        revision_id=br.head_revision_id,
        block_id=req.block_id,
        exact_quote=req.exact_quote,
        context_before=req.context_before,
        context_after=req.context_after,
        body=req.body,
        author_id=user.id,
        status="open",
        location_status="anchored",
    )
    db.add(cmt)
    db.commit()
    return {"id": cmt.id, "status": cmt.status, "location_status": cmt.location_status}


@router.patch("/comments/{comment_id}")
def update_comment(
    comment_id: str,
    req: CommentUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cmt = db.query(AnchoredComment).filter(AnchoredComment.id == comment_id).first()
    if not cmt:
        raise HTTPException(status_code=404, detail="Comment not found")
    doc = db.query(Document).filter(Document.id == cmt.document_id).first()
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor", "invited_reviewer"})
    if req.status not in {"open", "resolved"}:
        raise HTTPException(status_code=400, detail="Invalid comment status")
    cmt.status = req.status
    db.commit()
    return {"id": cmt.id, "status": cmt.status}


@router.get("/matters/{matter_id}/evidence")
def list_evidence(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    items = db.query(EvidenceItem).filter(EvidenceItem.matter_id == matter_id).all()
    return [
        {
            "id": e.id,
            "field_key": e.field_key,
            "field_label": e.field_label,
            "source_values": e.source_values_json,
            "review_status": e.review_status,
            "lawyer_correction": e.lawyer_correction,
            "lawyer_correction_by": e.lawyer_correction_by,
            "lawyer_correction_at": e.lawyer_correction_at.isoformat() if e.lawyer_correction_at else None,
            "is_partner_approved": e.is_partner_approved,
        }
        for e in items
    ]


@router.post("/evidence/{evidence_id}/correction")
def submit_evidence_correction(
    evidence_id: str,
    req: EvidenceCorrectionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(EvidenceItem).filter(EvidenceItem.id == evidence_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Evidence item not found")
    require_matter_access(ev.matter_id, user, db, allowed_roles={"partner", "editor"})
    ev.lawyer_correction = req.lawyer_correction
    ev.lawyer_correction_by = user.id
    ev.lawyer_correction_at = datetime.now(timezone.utc)
    ev.is_partner_approved = False  # Correction is NOT partner approval
    db.commit()
    return {
        "id": ev.id,
        "lawyer_correction": ev.lawyer_correction,
        "is_partner_approved": ev.is_partner_approved,
    }
