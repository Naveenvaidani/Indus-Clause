import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.config import settings, STORAGE_DIR
from backend.database import get_db
from backend.models import (
    User,
    Firm,
    Client,
    Matter,
    MatterMembership,
    Invitation,
    Folder,
    SourceFile,
    Document,
    Branch,
    Revision,
    AuditLog,
    new_id,
)
from backend.security import (
    verify_password,
    create_access_token,
    get_current_user,
    require_matter_access,
    encrypt_bytes,
    decrypt_bytes,
    compute_sha256,
    compute_blocks_hash,
)
from backend.services.doc_io import extract_blocks_from_docx, extract_text_from_pdf
from backend.services.ws_manager import ws_manager

router = APIRouter(prefix="/api", tags=["auth_matters"])

ALLOWED_EXTENSIONS = {".docx", ".pdf", ".txt"}


class LoginRequest(BaseModel):
    email: str
    password: str


class RoleUpdateRequest(BaseModel):
    role: str


class InviteCreateRequest(BaseModel):
    email: str
    role: str = "invited_reviewer"
    expires_hours: int = 24


class InviteAcceptRequest(BaseModel):
    token: str


class FolderCreateRequest(BaseModel):
    name: str
    parent_folder_id: Optional[str] = None


class MoveRenameRequest(BaseModel):
    name: Optional[str] = None
    folder_id: Optional[str] = None


@router.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token = create_access_token(user)
    firm = db.query(Firm).filter(Firm.id == user.firm_id).first()
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "role": user.role,
            "firm_id": user.firm_id,
            "firm_name": firm.name if firm else "",
        },
    }


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    firm = db.query(Firm).filter(Firm.id == user.firm_id).first()
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "firm_id": user.firm_id,
        "firm_name": firm.name if firm else "",
    }


@router.get("/matters")
def list_matters(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    memberships = (
        db.query(MatterMembership)
        .filter(
            MatterMembership.user_id == user.id,
            MatterMembership.is_active == True,  # noqa: E712
        )
        .all()
    )
    matter_ids = [m.matter_id for m in memberships]
    role_map = {m.matter_id: m.role for m in memberships}
    matters = (
        db.query(Matter)
        .filter(Matter.id.in_(matter_ids), Matter.firm_id == user.firm_id)
        .all()
    )
    result = []
    for mt in matters:
        client = db.query(Client).filter(Client.id == mt.client_id).first()
        result.append({
            "id": mt.id,
            "name": mt.name,
            "firm_id": mt.firm_id,
            "client_id": mt.client_id,
            "client_name": client.name if client else "",
            "my_role": role_map.get(mt.id),
        })
    return result


@router.get("/matters/{matter_id}/members")
def list_members(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    rows = (
        db.query(MatterMembership, User)
        .join(User, MatterMembership.user_id == User.id)
        .filter(MatterMembership.matter_id == matter_id)
        .all()
    )
    return [
        {
            "user_id": u.id,
            "name": u.name,
            "email": u.email,
            "role": m.role,
            "is_active": m.is_active,
            "revoked_at": m.revoked_at.isoformat() if m.revoked_at else None,
        }
        for m, u in rows
    ]


@router.post("/matters/{matter_id}/members/{target_user_id}/role")
def update_member_role(
    matter_id: str,
    target_user_id: str,
    req: RoleUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db, allowed_roles={"partner"})
    if req.role not in {"partner", "editor", "invited_reviewer"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    mem = (
        db.query(MatterMembership)
        .filter(MatterMembership.matter_id == matter_id, MatterMembership.user_id == target_user_id)
        .first()
    )
    if not mem:
        raise HTTPException(status_code=404, detail="Member not found")
    mem.role = req.role
    db.add(AuditLog(
        matter_id=matter_id,
        user_id=user.id,
        action="member_role_updated",
        target_type="user",
        target_id=target_user_id,
        details_json={"new_role": req.role},
    ))
    db.commit()
    return {"status": "ok", "user_id": target_user_id, "role": req.role}


@router.delete("/matters/{matter_id}/members/{target_user_id}")
async def revoke_member_access(
    matter_id: str,
    target_user_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db, allowed_roles={"partner"})
    mem = (
        db.query(MatterMembership)
        .filter(MatterMembership.matter_id == matter_id, MatterMembership.user_id == target_user_id)
        .first()
    )
    if not mem:
        raise HTTPException(status_code=404, detail="Member not found")
    mem.is_active = False
    mem.revoked_at = datetime.now(timezone.utc)
    db.add(AuditLog(
        matter_id=matter_id,
        user_id=user.id,
        action="member_access_revoked",
        target_type="user",
        target_id=target_user_id,
        details_json={},
    ))
    db.commit()

    # Immediately disconnect any active WebSockets for this user in this matter
    await ws_manager.disconnect_user_from_matter(target_user_id, matter_id)
    return {"status": "revoked", "user_id": target_user_id}


@router.post("/matters/{matter_id}/invitations")
def create_invitation(
    matter_id: str,
    req: InviteCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db, allowed_roles={"partner"})
    if req.role not in {"partner", "editor", "invited_reviewer"}:
        raise HTTPException(status_code=400, detail="Invalid role")
    token = secrets.token_urlsafe(24)
    inv = Invitation(
        token=token,
        matter_id=matter_id,
        email=req.email,
        role=req.role,
        created_by=user.id,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=req.expires_hours),
    )
    db.add(inv)
    db.commit()
    return {
        "id": inv.id,
        "token": inv.token,
        "matter_id": inv.matter_id,
        "email": inv.email,
        "role": inv.role,
        "expires_at": inv.expires_at.isoformat(),
    }


@router.post("/invitations/accept")
def accept_invitation(
    req: InviteAcceptRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.query(Invitation).filter(Invitation.token == req.token).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Invitation not found")
    if inv.used_at is not None:
        raise HTTPException(status_code=400, detail="Invitation already used")
    now = datetime.now(timezone.utc)
    exp = inv.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now > exp:
        raise HTTPException(status_code=400, detail="Invitation expired")

    matter = db.query(Matter).filter(Matter.id == inv.matter_id).first()
    if not matter or matter.firm_id != user.firm_id:
        raise HTTPException(status_code=403, detail="Cross-firm invitation not permitted")

    inv.used_at = now
    inv.used_by = user.id

    mem = (
        db.query(MatterMembership)
        .filter(MatterMembership.matter_id == inv.matter_id, MatterMembership.user_id == user.id)
        .first()
    )
    if mem:
        mem.is_active = True
        mem.revoked_at = None
        mem.role = inv.role
    else:
        db.add(MatterMembership(
            user_id=user.id,
            matter_id=inv.matter_id,
            role=inv.role,
            is_active=True,
        ))
    db.commit()
    return {"status": "accepted", "matter_id": inv.matter_id, "role": inv.role}


@router.get("/matters/{matter_id}/folders")
def list_folders(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    folders = db.query(Folder).filter(Folder.matter_id == matter_id).all()
    return [
        {
            "id": f.id,
            "matter_id": f.matter_id,
            "parent_folder_id": f.parent_folder_id,
            "name": f.name,
        }
        for f in folders
    ]


@router.post("/matters/{matter_id}/folders")
def create_folder(
    matter_id: str,
    req: FolderCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db, allowed_roles={"partner", "editor"})
    fld = Folder(
        id=new_id("FLD"),
        matter_id=matter_id,
        parent_folder_id=req.parent_folder_id,
        name=req.name,
        created_by=user.id,
    )
    db.add(fld)
    db.commit()
    return {"id": fld.id, "matter_id": fld.matter_id, "parent_folder_id": fld.parent_folder_id, "name": fld.name}


@router.get("/matters/{matter_id}/search")
def search_matter(
    matter_id: str,
    q: str = "",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    query_str = q.strip().lower()
    if not query_str:
        return {"sources": [], "documents": []}

    sources = db.query(SourceFile).filter(SourceFile.matter_id == matter_id).all()
    matched_sources = [
        {
            "id": s.id,
            "filename": s.filename,
            "mime_type": s.mime_type,
            "source_revision": s.source_revision,
        }
        for s in sources
        if query_str in s.filename.lower() or query_str in (s.extracted_text or "").lower()
    ]

    docs = db.query(Document).filter(Document.matter_id == matter_id).all()
    matched_docs = [
        {"id": d.id, "title": d.title, "source_file_id": d.source_file_id}
        for d in docs
        if query_str in d.title.lower()
    ]
    return {"sources": matched_sources, "documents": matched_docs}


@router.get("/matters/{matter_id}/sources")
def list_sources(
    matter_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db)
    sources = db.query(SourceFile).filter(SourceFile.matter_id == matter_id).all()
    return [
        {
            "id": s.id,
            "matter_id": s.matter_id,
            "folder_id": s.folder_id,
            "logical_source_id": s.logical_source_id,
            "source_revision": s.source_revision,
            "replaces_source_id": s.replaces_source_id,
            "filename": s.filename,
            "mime_type": s.mime_type,
            "size_bytes": s.size_bytes,
            "sha256": s.sha256,
            "created_at": s.created_at.isoformat() if s.created_at else None,
        }
        for s in sources
    ]


@router.post("/matters/{matter_id}/sources/upload")
async def upload_source(
    matter_id: str,
    file: UploadFile = File(...),
    folder_id: Optional[str] = Form(None),
    logical_source_id: Optional[str] = Form(None),
    replaces_source_id: Optional[str] = Form(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_matter_access(matter_id, user, db, allowed_roles={"partner", "editor"})
    filename = file.filename or "upload.bin"
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    raw_bytes = await file.read()
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=400, detail="File exceeds maximum allowed size")

    sha = compute_sha256(raw_bytes)
    src_id = new_id("SRC")
    enc_path = STORAGE_DIR / f"{src_id}.enc"
    enc_path.write_bytes(encrypt_bytes(raw_bytes))

    if ext == ".docx":
        blocks = extract_blocks_from_docx(raw_bytes)
        extracted_text = "\n".join(b["text"] for b in blocks)
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif ext == ".pdf":
        blocks = []
        extracted_text = extract_text_from_pdf(raw_bytes)
        mime = "application/pdf"
    else:
        extracted_text = raw_bytes.decode("utf-8", errors="replace")
        blocks = [{"block_id": new_id("blk"), "type": "paragraph", "level": 0, "text": extracted_text}]
        mime = "text/plain"

    rev_num = 1
    if replaces_source_id:
        old_src = db.query(SourceFile).filter(SourceFile.id == replaces_source_id, SourceFile.matter_id == matter_id).first()
        if old_src:
            rev_num = old_src.source_revision + 1
            logical_source_id = logical_source_id or old_src.logical_source_id

    src = SourceFile(
        id=src_id,
        matter_id=matter_id,
        folder_id=folder_id,
        logical_source_id=logical_source_id,
        source_revision=rev_num,
        replaces_source_id=replaces_source_id,
        filename=filename,
        mime_type=mime,
        size_bytes=len(raw_bytes),
        sha256=sha,
        encrypted_path=str(enc_path),
        extracted_text=extracted_text,
        uploaded_by=user.id,
    )
    db.add(src)

    doc_id = None
    if ext == ".docx":
        doc_id = new_id("DOC")
        br_id = new_id("BR")
        rev_id = new_id("REV")
        db.add(Document(
            id=doc_id,
            matter_id=matter_id,
            folder_id=folder_id,
            source_file_id=src_id,
            title=filename.replace(".docx", "").replace("_", " "),
            created_by=user.id,
        ))
        db.add(Branch(
            id=br_id,
            document_id=doc_id,
            name="main",
            head_revision_id=rev_id,
            base_revision_id=rev_id,
            is_default=True,
            created_by=user.id,
        ))
        db.add(Revision(
            id=rev_id,
            document_id=doc_id,
            branch_id=br_id,
            author_id=user.id,
            change_note="Uploaded " + filename,
            parent_revision_ids=[],
            blocks_snapshot=blocks,
            content_hash=compute_blocks_hash(blocks),
        ))

    db.commit()
    return {
        "id": src.id,
        "filename": src.filename,
        "source_revision": src.source_revision,
        "replaces_source_id": src.replaces_source_id,
        "document_id": doc_id,
    }


@router.get("/sources/{source_id}/preview")
def preview_source(
    source_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    src = db.query(SourceFile).filter(SourceFile.id == source_id).first()
    if not src:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(src.matter_id, user, db)
    return {
        "id": src.id,
        "filename": src.filename,
        "mime_type": src.mime_type,
        "source_revision": src.source_revision,
        "extracted_text": src.extracted_text,
    }


@router.get("/sources/{source_id}/download")
def download_source(
    source_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    src = db.query(SourceFile).filter(SourceFile.id == source_id).first()
    if not src:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(src.matter_id, user, db)
    from pathlib import Path
    enc_bytes = Path(src.encrypted_path).read_bytes()
    raw_bytes = decrypt_bytes(enc_bytes)
    return Response(
        content=raw_bytes,
        media_type=src.mime_type,
        headers={"Content-Disposition": f'inline; filename="{src.filename}"'},
    )


@router.post("/sources/{source_id}/move")
def move_or_rename_source(
    source_id: str,
    req: MoveRenameRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    src = db.query(SourceFile).filter(SourceFile.id == source_id).first()
    if not src:
        raise HTTPException(status_code=403, detail="Access denied")
    require_matter_access(src.matter_id, user, db, allowed_roles={"partner", "editor"})
    if req.name is not None:
        src.filename = req.name
    if req.folder_id is not None:
        src.folder_id = req.folder_id
    db.commit()
    return {"id": src.id, "filename": src.filename, "folder_id": src.folder_id}
