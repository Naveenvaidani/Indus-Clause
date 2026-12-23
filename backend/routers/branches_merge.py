from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    User,
    Document,
    Branch,
    Revision,
    MergeRequest,
    ApprovalRecord,
    IdempotencyRecord,
    AuditLog,
    new_id,
)
from backend.security import get_current_user, require_matter_access
from backend.services.merge_engine import find_lca_revision_id, three_way_merge

router = APIRouter(prefix="/api", tags=["branches_merge"])


class CreateBranchRequest(BaseModel):
    name: str
    from_branch_id: Optional[str] = None


class CreateMergeRequest(BaseModel):
    source_branch_id: str
    target_branch_id: str


class ResolveConflictsRequest(BaseModel):
    resolutions: Dict[str, Dict[str, Any]]  # block_id -> {choice: "source"|"target"|"custom", custom_text?, reason: str}


class ReviewStatusRequest(BaseModel):
    status: str  # Draft, In Review, Changes Requested


class ApproveMergeRequest(BaseModel):
    operation_id: Optional[str] = None


class ExecuteMergeRequest(BaseModel):
    operation_id: Optional[str] = None
    simulate_crash: bool = False


@router.post("/documents/{doc_id}/branches")
def create_branch(
    doc_id: str,
    req: CreateBranchRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})

    from_br = None
    if req.from_branch_id:
        from_br = db.query(Branch).filter(Branch.id == req.from_branch_id, Branch.document_id == doc_id).first()
    else:
        from_br = db.query(Branch).filter(Branch.document_id == doc_id, Branch.is_default == True).first()  # noqa: E712

    if not from_br or not from_br.head_revision_id:
        raise HTTPException(status_code=404, detail="Source branch not found")

    br = Branch(
        id=new_id("BR"),
        document_id=doc_id,
        name=req.name,
        head_revision_id=from_br.head_revision_id,
        base_revision_id=from_br.head_revision_id,
        is_default=False,
        created_by=user.id,
    )
    db.add(br)
    db.commit()
    return {
        "id": br.id,
        "name": br.name,
        "head_revision_id": br.head_revision_id,
        "base_revision_id": br.base_revision_id,
    }


def _compute_mr_preview(db: Session, mr: MergeRequest):
    src_br = db.query(Branch).filter(Branch.id == mr.source_branch_id).first()
    tgt_br = db.query(Branch).filter(Branch.id == mr.target_branch_id).first()
    if not src_br or not tgt_br:
        raise HTTPException(status_code=404, detail="Branch not found")

    lca_id = find_lca_revision_id(db, src_br.head_revision_id, tgt_br.head_revision_id)
    if not lca_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot find a clear shared starting version (LCA) in revision history.",
        )

    base_rev = db.query(Revision).filter(Revision.id == lca_id).first()
    src_rev = db.query(Revision).filter(Revision.id == src_br.head_revision_id).first()
    tgt_rev = db.query(Revision).filter(Revision.id == tgt_br.head_revision_id).first()

    combined, conflicts, combined_hash = three_way_merge(
        base_rev.blocks_snapshot if base_rev else [],
        src_rev.blocks_snapshot if src_rev else [],
        tgt_rev.blocks_snapshot if tgt_rev else [],
        mr.resolutions_json or {},
    )
    return {
        "base_revision_id": lca_id,
        "source_revision_id": src_br.head_revision_id,
        "target_revision_id": tgt_br.head_revision_id,
        "base_blocks": base_rev.blocks_snapshot if base_rev else [],
        "source_blocks": src_rev.blocks_snapshot if src_rev else [],
        "target_blocks": tgt_rev.blocks_snapshot if tgt_rev else [],
        "combined_blocks": combined,
        "conflicts": conflicts,
        "combined_text_hash": combined_hash,
    }


@router.post("/documents/{doc_id}/merge-requests")
def create_merge_request(
    doc_id: str,
    req: CreateMergeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})

    mr = MergeRequest(
        id=new_id("MR"),
        document_id=doc_id,
        source_branch_id=req.source_branch_id,
        target_branch_id=req.target_branch_id,
        status="Draft",
        resolutions_json={},
        created_by=user.id,
    )
    preview = _compute_mr_preview(db, mr)
    mr.base_revision_id = preview["base_revision_id"]
    mr.source_revision_id = preview["source_revision_id"]
    mr.target_revision_id = preview["target_revision_id"]
    mr.combined_blocks_json = preview["combined_blocks"]
    mr.combined_text_hash = preview["combined_text_hash"]
    db.add(mr)
    db.commit()
    return {"merge_request_id": mr.id, "status": mr.status, **preview}


@router.get("/merge-requests/{mr_id}")
def get_merge_request(
    mr_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mr = db.query(MergeRequest).filter(MergeRequest.id == mr_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="Merge request not found")
    doc = db.query(Document).filter(Document.id == mr.document_id).first()
    require_matter_access(doc.matter_id, user, db)

    preview = _compute_mr_preview(db, mr)
    approvals = (
        db.query(ApprovalRecord)
        .filter(ApprovalRecord.merge_request_id == mr.id)
        .order_by(ApprovalRecord.created_at.desc())
        .all()
    )
    # Check if latest valid approval is now stale
    stale_warning = None
    latest_valid = next((a for a in approvals if a.status == "valid"), None)
    if latest_valid:
        if (
            latest_valid.source_revision_id != preview["source_revision_id"]
            or latest_valid.target_revision_id != preview["target_revision_id"]
            or latest_valid.combined_text_hash != preview["combined_text_hash"]
        ):
            stale_warning = "Branch or combined text changed after approval. Fresh preview and approval required."

    return {
        "id": mr.id,
        "document_id": mr.document_id,
        "source_branch_id": mr.source_branch_id,
        "target_branch_id": mr.target_branch_id,
        "status": mr.status,
        "stale_warning": stale_warning,
        "approvals": [
            {
                "id": a.id,
                "approver_id": a.approver_id,
                "status": a.status,
                "invalidation_reason": a.invalidation_reason,
                "source_revision_id": a.source_revision_id,
                "target_revision_id": a.target_revision_id,
                "combined_text_hash": a.combined_text_hash,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in approvals
        ],
        **preview,
    }


@router.post("/merge-requests/{mr_id}/resolve")
def resolve_conflicts(
    mr_id: str,
    req: ResolveConflictsRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mr = db.query(MergeRequest).filter(MergeRequest.id == mr_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="Merge request not found")
    doc = db.query(Document).filter(Document.id == mr.document_id).first()
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})

    mr.resolutions_json = req.resolutions
    preview = _compute_mr_preview(db, mr)
    mr.combined_blocks_json = preview["combined_blocks"]
    mr.combined_text_hash = preview["combined_text_hash"]
    mr.source_revision_id = preview["source_revision_id"]
    mr.target_revision_id = preview["target_revision_id"]
    db.commit()
    return {"status": "resolved", **preview}


@router.post("/merge-requests/{mr_id}/status")
def update_review_status(
    mr_id: str,
    req: ReviewStatusRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mr = db.query(MergeRequest).filter(MergeRequest.id == mr_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="Merge request not found")
    doc = db.query(Document).filter(Document.id == mr.document_id).first()
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner", "editor"})
    if req.status not in {"Draft", "In Review", "Changes Requested"}:
        raise HTTPException(status_code=400, detail="Invalid review status")
    mr.status = req.status
    db.commit()
    return {"id": mr.id, "status": mr.status}


@router.post("/merge-requests/{mr_id}/approve")
def approve_merge_request(
    mr_id: str,
    req: ApproveMergeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mr = db.query(MergeRequest).filter(MergeRequest.id == mr_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="Merge request not found")
    doc = db.query(Document).filter(Document.id == mr.document_id).first()
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner"})

    if req.operation_id:
        existing = db.query(IdempotencyRecord).filter(IdempotencyRecord.operation_id == req.operation_id).first()
        if existing:
            return existing.response_json

    preview = _compute_mr_preview(db, mr)
    unresolved = [c for c in preview["conflicts"] if not c["resolved"]]
    if unresolved:
        raise HTTPException(status_code=400, detail="All conflicts must be resolved before approval.")

    apr = ApprovalRecord(
        id=new_id("APR"),
        merge_request_id=mr.id,
        approver_id=user.id,
        source_revision_id=preview["source_revision_id"],
        target_revision_id=preview["target_revision_id"],
        combined_text_hash=preview["combined_text_hash"],
        status="valid",
    )
    db.add(apr)
    mr.status = "Approved"
    mr.source_revision_id = preview["source_revision_id"]
    mr.target_revision_id = preview["target_revision_id"]
    mr.combined_blocks_json = preview["combined_blocks"]
    mr.combined_text_hash = preview["combined_text_hash"]

    resp = {
        "status": "Approved",
        "approval_id": apr.id,
        "source_revision_id": apr.source_revision_id,
        "target_revision_id": apr.target_revision_id,
        "combined_text_hash": apr.combined_text_hash,
    }
    if req.operation_id:
        db.add(IdempotencyRecord(
            operation_id=req.operation_id,
            user_id=user.id,
            endpoint="approve_merge",
            response_json=resp,
        ))
    db.commit()
    return resp


@router.post("/merge-requests/{mr_id}/merge")
def execute_merge(
    mr_id: str,
    req: ExecuteMergeRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mr = db.query(MergeRequest).filter(MergeRequest.id == mr_id).first()
    if not mr:
        raise HTTPException(status_code=404, detail="Merge request not found")
    doc = db.query(Document).filter(Document.id == mr.document_id).first()
    require_matter_access(doc.matter_id, user, db, allowed_roles={"partner"})

    if req.operation_id:
        existing = db.query(IdempotencyRecord).filter(IdempotencyRecord.operation_id == req.operation_id).first()
        if existing:
            return existing.response_json

    preview = _compute_mr_preview(db, mr)
    latest_valid = (
        db.query(ApprovalRecord)
        .filter(ApprovalRecord.merge_request_id == mr.id, ApprovalRecord.status == "valid")
        .order_by(ApprovalRecord.created_at.desc())
        .first()
    )
    if not latest_valid:
        raise HTTPException(status_code=400, detail="Partner approval required before merging.")

    # Exact-snapshot approval lock check
    if (
        latest_valid.source_revision_id != preview["source_revision_id"]
        or latest_valid.target_revision_id != preview["target_revision_id"]
        or latest_valid.combined_text_hash != preview["combined_text_hash"]
    ):
        latest_valid.status = "invalidated"
        latest_valid.invalidation_reason = "Branch head or combined text changed after approval."
        mr.status = "In Review"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Approval invalidated: branch or combined text changed after approval. Fresh preview and approval required.",
        )

    # Atomic single-transaction merge commit
    try:
        tgt_br = db.query(Branch).filter(Branch.id == mr.target_branch_id).first()
        merged_rev_id = new_id("REV")
        merged_rev = Revision(
            id=merged_rev_id,
            document_id=mr.document_id,
            branch_id=mr.target_branch_id,
            author_id=user.id,
            change_note=f"Merged {mr.source_branch_id} into {mr.target_branch_id}",
            parent_revision_ids=[preview["target_revision_id"], preview["source_revision_id"]],
            blocks_snapshot=preview["combined_blocks"],
            content_hash=preview["combined_text_hash"],
        )
        db.add(merged_rev)
        tgt_br.head_revision_id = merged_rev_id
        mr.status = "Merged"

        db.add(AuditLog(
            matter_id=doc.matter_id,
            user_id=user.id,
            action="merge_committed",
            target_type="merge_request",
            target_id=mr.id,
            details_json={"merged_revision_id": merged_rev_id},
        ))

        if req.simulate_crash:
            raise RuntimeError("Simulated crash during atomic merge commit")

        resp = {
            "status": "Merged",
            "merged_revision_id": merged_rev_id,
            "target_branch_id": mr.target_branch_id,
        }
        if req.operation_id:
            db.add(IdempotencyRecord(
                operation_id=req.operation_id,
                user_id=user.id,
                endpoint="execute_merge",
                response_json=resp,
            ))
        db.commit()
        return resp
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Merge rolled back atomically: {exc}")
