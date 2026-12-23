import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    String,
    Integer,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    JSON,
    UniqueConstraint,
)
from backend.database import Base


def utcnow():
    return datetime.now(timezone.utc)


def new_id(prefix: str = "") -> str:
    uid = uuid.uuid4().hex[:12]
    return f"{prefix}-{uid}" if prefix else uid


class Firm(Base):
    __tablename__ = "firms"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Client(Base):
    __tablename__ = "clients"
    id = Column(String, primary_key=True)
    firm_id = Column(String, ForeignKey("firms.id"), nullable=False)
    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Matter(Base):
    __tablename__ = "matters"
    id = Column(String, primary_key=True)
    firm_id = Column(String, ForeignKey("firms.id"), nullable=False)
    client_id = Column(String, ForeignKey("clients.id"), nullable=False)
    name = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True)
    firm_id = Column(String, ForeignKey("firms.id"), nullable=False)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    role = Column(String, nullable=False)  # partner, editor, invited_reviewer
    token_version = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class MatterMembership(Base):
    __tablename__ = "matter_memberships"
    id = Column(String, primary_key=True, default=lambda: new_id("MEM"))
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    role = Column(String, nullable=False)  # partner, editor, invited_reviewer
    is_active = Column(Boolean, default=True, nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("user_id", "matter_id", name="uq_user_matter"),)


class Invitation(Base):
    __tablename__ = "invitations"
    id = Column(String, primary_key=True, default=lambda: new_id("INV"))
    token = Column(String, unique=True, nullable=False, index=True)
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False)
    email = Column(String, nullable=False)
    role = Column(String, nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    used_by = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Folder(Base):
    __tablename__ = "folders"
    id = Column(String, primary_key=True, default=lambda: new_id("FLD"))
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    parent_folder_id = Column(String, ForeignKey("folders.id"), nullable=True)
    name = Column(String, nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class SourceFile(Base):
    __tablename__ = "source_files"
    id = Column(String, primary_key=True, default=lambda: new_id("SRC"))
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    folder_id = Column(String, ForeignKey("folders.id"), nullable=True)
    logical_source_id = Column(String, nullable=True, index=True)
    source_revision = Column(Integer, default=1, nullable=False)
    replaces_source_id = Column(String, nullable=True)
    filename = Column(String, nullable=False)
    mime_type = Column(String, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False)
    encrypted_path = Column(String, nullable=False)
    extracted_text = Column(Text, default="", nullable=False)
    uploaded_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Document(Base):
    __tablename__ = "documents"
    id = Column(String, primary_key=True, default=lambda: new_id("DOC"))
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    folder_id = Column(String, ForeignKey("folders.id"), nullable=True)
    source_file_id = Column(String, ForeignKey("source_files.id"), nullable=True)
    title = Column(String, nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Branch(Base):
    __tablename__ = "branches"
    id = Column(String, primary_key=True, default=lambda: new_id("BR"))
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    head_revision_id = Column(String, nullable=True)
    base_revision_id = Column(String, nullable=True)
    is_default = Column(Boolean, default=False, nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class Revision(Base):
    __tablename__ = "revisions"
    id = Column(String, primary_key=True, default=lambda: new_id("REV"))
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    branch_id = Column(String, ForeignKey("branches.id"), nullable=False, index=True)
    author_id = Column(String, ForeignKey("users.id"), nullable=False)
    change_note = Column(String, default="", nullable=False)
    parent_revision_ids = Column(JSON, default=list, nullable=False)
    blocks_snapshot = Column(JSON, default=list, nullable=False)
    content_hash = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    operation_id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False)
    endpoint = Column(String, nullable=False)
    response_json = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class AnchoredComment(Base):
    __tablename__ = "anchored_comments"
    id = Column(String, primary_key=True, default=lambda: new_id("CMT"))
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    branch_id = Column(String, ForeignKey("branches.id"), nullable=False, index=True)
    revision_id = Column(String, ForeignKey("revisions.id"), nullable=False)
    block_id = Column(String, nullable=False)
    exact_quote = Column(Text, nullable=False)
    context_before = Column(Text, default="", nullable=False)
    context_after = Column(Text, default="", nullable=False)
    body = Column(Text, nullable=False)
    author_id = Column(String, ForeignKey("users.id"), nullable=False)
    status = Column(String, default="open", nullable=False)  # open, resolved
    location_status = Column(String, default="anchored", nullable=False)  # anchored, unresolved
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class EvidenceItem(Base):
    __tablename__ = "evidence_items"
    id = Column(String, primary_key=True, default=lambda: new_id("EVD"))
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    field_key = Column(String, nullable=False)
    field_label = Column(String, nullable=False)
    source_values_json = Column(JSON, default=list, nullable=False)
    review_status = Column(String, nullable=False)
    lawyer_correction = Column(String, nullable=True)
    lawyer_correction_by = Column(String, ForeignKey("users.id"), nullable=True)
    lawyer_correction_at = Column(DateTime(timezone=True), nullable=True)
    is_partner_approved = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class MergeRequest(Base):
    __tablename__ = "merge_requests"
    id = Column(String, primary_key=True, default=lambda: new_id("MR"))
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)
    source_branch_id = Column(String, ForeignKey("branches.id"), nullable=False)
    target_branch_id = Column(String, ForeignKey("branches.id"), nullable=False)
    base_revision_id = Column(String, nullable=True)
    source_revision_id = Column(String, nullable=True)
    target_revision_id = Column(String, nullable=True)
    status = Column(String, default="Draft", nullable=False)  # Draft, In Review, Changes Requested, Approved, Merged
    resolutions_json = Column(JSON, default=dict, nullable=False)
    combined_blocks_json = Column(JSON, default=list, nullable=False)
    combined_text_hash = Column(String, nullable=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ApprovalRecord(Base):
    __tablename__ = "approval_records"
    id = Column(String, primary_key=True, default=lambda: new_id("APR"))
    merge_request_id = Column(String, ForeignKey("merge_requests.id"), nullable=False, index=True)
    approver_id = Column(String, ForeignKey("users.id"), nullable=False)
    source_revision_id = Column(String, nullable=False)
    target_revision_id = Column(String, nullable=False)
    combined_text_hash = Column(String, nullable=False)
    status = Column(String, default="valid", nullable=False)  # valid, invalidated
    invalidation_reason = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)


class CaseContext(Base):
    __tablename__ = "case_contexts"
    id = Column(String, primary_key=True, default=lambda: new_id("CTX"))
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    instruction = Column(Text, nullable=False)
    source_file_id = Column(String, ForeignKey("source_files.id"), nullable=True)
    source_ref = Column(String, default="", nullable=False)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AIRequest(Base):
    __tablename__ = "ai_requests"
    id = Column(String, primary_key=True, default=lambda: new_id("AI"))
    matter_id = Column(String, ForeignKey("matters.id"), nullable=False, index=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False)
    branch_id = Column(String, ForeignKey("branches.id"), nullable=False)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    input_revision_id = Column(String, ForeignKey("revisions.id"), nullable=False)
    block_id = Column(String, nullable=False)
    selection_text = Column(Text, nullable=False)
    instruction = Column(Text, nullable=False)
    context_ids_json = Column(JSON, default=list, nullable=False)
    context_snapshot_hash = Column(String, nullable=False)
    attempt_number = Column(Integer, default=1, nullable=False)
    status = Column(String, default="queued", nullable=False)
    proposed_text = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    feedback = Column(Text, nullable=True)
    applied_revision_id = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(String, primary_key=True, default=lambda: new_id("AUD"))
    matter_id = Column(String, nullable=True, index=True)
    user_id = Column(String, nullable=True)
    action = Column(String, nullable=False)
    target_type = Column(String, nullable=False)
    target_id = Column(String, nullable=False)
    details_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)
