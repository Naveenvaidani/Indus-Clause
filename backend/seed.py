import argparse
import json
import shutil
from pathlib import Path
from backend.config import SAMPLE_DATA_DIR, STORAGE_DIR, BASE_DIR
from backend.database import Base, engine, SessionLocal
from backend.models import (
    Firm,
    Client,
    Matter,
    User,
    MatterMembership,
    Folder,
    SourceFile,
    Document,
    Branch,
    Revision,
    EvidenceItem,
    CaseContext,
    new_id,
)
from backend.security import hash_password, encrypt_bytes, compute_sha256, compute_blocks_hash
from backend.services.doc_io import extract_blocks_from_docx, extract_text_from_pdf


DEFAULT_PASSWORD = "Pramaan2027!"


def reset_and_seed():
    # Drop and recreate all tables
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    # Clear encrypted storage
    if STORAGE_DIR.exists():
        shutil.rmtree(STORAGE_DIR)
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    try:
        seed_data = json.loads((SAMPLE_DATA_DIR / "seed_data.json").read_text(encoding="utf-8"))
        manifest = json.loads((SAMPLE_DATA_DIR / "source_manifest.json").read_text(encoding="utf-8"))

        for f in seed_data["firms"]:
            db.add(Firm(id=f["id"], name=f["name"]))
        db.flush()

        for c in seed_data["clients"]:
            db.add(Client(id=c["id"], firm_id=c["firm_id"], name=c["name"]))
        db.flush()

        for m in seed_data["matters"]:
            db.add(Matter(id=m["id"], firm_id=m["firm_id"], client_id=m["client_id"], name=m["name"]))
        db.flush()

        pw_hash = hash_password(DEFAULT_PASSWORD)
        for u in seed_data["users"]:
            db.add(User(
                id=u["id"],
                firm_id=u["firm_id"],
                name=u["name"],
                email=u["email"],
                password_hash=pw_hash,
                role=u["role"],
                token_version=1,
            ))
        db.flush()

        for mm in seed_data["matter_memberships"]:
            db.add(MatterMembership(
                user_id=mm["user_id"],
                matter_id=mm["matter_id"],
                role=mm["role"],
                is_active=True,
            ))

        db.flush()

        # Create root folders for each matter
        matter_folders = {}
        for m in seed_data["matters"]:
            fld = Folder(
                id=new_id("FLD"),
                matter_id=m["id"],
                parent_folder_id=None,
                name="Case Documents",
                created_by="A-PARTNER" if m["firm_id"] == "FIRM-A" else "B-MEMBER",
            )
            db.add(fld)
            matter_folders[m["id"]] = fld.id

        db.flush()

        # Import source files (skip 07_acquisition_agreement_v2.docx on initial seed)
        imported_sources = {}
        for entry in manifest["logical_source_revisions"]:
            file_info = entry["files"][0]
            rel_path = file_info["path"]
            filename = Path(rel_path).name
            if filename == "07_acquisition_agreement_v2.docx":
                continue

            full_path = SAMPLE_DATA_DIR / rel_path
            raw_bytes = full_path.read_bytes()
            sha = compute_sha256(raw_bytes)
            enc_bytes = encrypt_bytes(raw_bytes)

            src_id = new_id("SRC")
            enc_path = STORAGE_DIR / f"{src_id}.enc"
            enc_path.write_bytes(enc_bytes)

            is_docx = filename.lower().endswith(".docx")
            mime = (
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if is_docx
                else "application/pdf"
            )
            matter_id = entry["matter_id"]
            uploader = "A-PARTNER" if entry["firm_id"] == "FIRM-A" else "B-MEMBER"

            if is_docx:
                blocks = extract_blocks_from_docx(raw_bytes)
                extracted_text = "\n".join(b["text"] for b in blocks)
            else:
                blocks = []
                extracted_text = extract_text_from_pdf(raw_bytes)

            src = SourceFile(
                id=src_id,
                matter_id=matter_id,
                folder_id=matter_folders[matter_id],
                logical_source_id=entry["source_id"],
                source_revision=entry["source_revision"],
                replaces_source_id=None,
                filename=filename,
                mime_type=mime,
                size_bytes=len(raw_bytes),
                sha256=sha,
                encrypted_path=str(enc_path),
                extracted_text=extracted_text,
                uploaded_by=uploader,
            )
            db.add(src)
            db.flush()
            imported_sources[filename] = src

            # Create editable Document for DOCX files
            if is_docx:
                doc_id = new_id("DOC")
                br_id = new_id("BR")
                rev_id = new_id("REV")
                doc = Document(
                    id=doc_id,
                    matter_id=matter_id,
                    folder_id=matter_folders[matter_id],
                    source_file_id=src_id,
                    title=filename.replace(".docx", "").replace("_", " "),
                    created_by=uploader,
                )
                db.add(doc)
                db.flush()
                br = Branch(
                    id=br_id,
                    document_id=doc_id,
                    name="main",
                    head_revision_id=rev_id,
                    base_revision_id=rev_id,
                    is_default=True,
                    created_by=uploader,
                )
                db.add(br)
                rev = Revision(
                    id=rev_id,
                    document_id=doc_id,
                    branch_id=br_id,
                    author_id=uploader,
                    change_note="Initial import from " + filename,
                    parent_revision_ids=[],
                    blocks_snapshot=blocks,
                    content_hash=compute_blocks_hash(blocks),
                )
                db.add(rev)

        db.flush()

        # Seed Evidence Review Table for Sahyadri (A-ACQ-001)
        src_v1 = imported_sources.get("01_acquisition_agreement_v1.docx")
        src_terms = imported_sources.get("02_commercial_terms.pdf")
        if src_v1 and src_terms:
            evidence_rows = [
                EvidenceItem(
                    matter_id="A-ACQ-001",
                    field_key="effective_date",
                    field_label="Effective date",
                    source_values_json=[
                        {
                            "source_file_id": src_v1.id,
                            "source_name": "01_acquisition_agreement_v1.docx",
                            "clause": "Clause 1",
                            "value": "15 June 2027",
                            "status": "Active",
                        },
                        {
                            "source_file_id": src_terms.id,
                            "source_name": "02_commercial_terms.pdf",
                            "clause": "Proposed effective date",
                            "value": "1 July 2027 (proposed)",
                            "status": "Active",
                        },
                    ],
                    review_status="Different values — needs review",
                ),
                EvidenceItem(
                    matter_id="A-ACQ-001",
                    field_key="liability_cap",
                    field_label="Liability cap",
                    source_values_json=[
                        {
                            "source_file_id": src_v1.id,
                            "source_name": "01_acquisition_agreement_v1.docx",
                            "clause": "Clause 2",
                            "value": "INR 3,000,000",
                            "status": "Active",
                        },
                        {
                            "source_file_id": src_terms.id,
                            "source_name": "02_commercial_terms.pdf",
                            "clause": "Proposed liability cap",
                            "value": "INR 5,000,000 (proposed)",
                            "status": "Active",
                        },
                    ],
                    review_status="Different values — needs review",
                ),
                EvidenceItem(
                    matter_id="A-ACQ-001",
                    field_key="notice_period",
                    field_label="Notice period",
                    source_values_json=[
                        {
                            "source_file_id": src_v1.id,
                            "source_name": "01_acquisition_agreement_v1.docx",
                            "clause": "Not included",
                            "value": "No notice clause in v1",
                            "status": "Active",
                        },
                        {
                            "source_file_id": src_terms.id,
                            "source_name": "02_commercial_terms.pdf",
                            "clause": "Notice period",
                            "value": "No notice period agreed",
                            "status": "Active",
                        },
                    ],
                    review_status="Unknown — do not show 0 days",
                ),
            ]
            for ev in evidence_rows:
                db.add(ev)

        # Seed Case Context for Sahyadri (A-ACQ-001)
        if src_v1:
            db.add(CaseContext(
                id="CTX-SAHYADRI-1",
                matter_id="A-ACQ-001",
                title="Client Liability Cap Instruction",
                instruction="Keep seller liability cap clear and unambiguous; do not alter monetary figures without partner approval.",
                source_file_id=src_v1.id,
                source_ref="01_acquisition_agreement_v1.docx (Clause 2)",
                created_by="A-PARTNER",
                is_active=True,
            ))

        db.commit()
        print("Database seeded successfully.")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed or reset Pramaan database")
    parser.add_argument("--reset", action="store_true", help="Drop and recreate database")
    args = parser.parse_args()
    reset_and_seed()
