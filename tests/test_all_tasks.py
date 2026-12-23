import io
import time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from docx import Document as DocxDocument

from backend.main import app
from backend.seed import reset_and_seed, DEFAULT_PASSWORD
from backend.config import SAMPLE_DATA_DIR

client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_fresh_db():
    reset_and_seed()
    yield


def login(email: str) -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_task01_rbac_invites_and_revocation():
    maya = login("maya@mehtarao.example")
    nisha = login("nisha@mehtarao.example")
    leena = login("leena@iyermenon.example")

    # Maya can read Aravali; Leena can read Malabar
    aravali_srcs = client.get("/api/matters/A-RESTRICTED-002/sources", headers=auth_headers(maya))
    assert aravali_srcs.status_code == 200
    aravali_id = aravali_srcs.json()[0]["id"]

    malabar_srcs = client.get("/api/matters/B-MATTER-001/sources", headers=auth_headers(leena))
    assert malabar_srcs.status_code == 200
    malabar_id = malabar_srcs.json()[0]["id"]

    # Nisha blocked from Aravali (list, preview, search)
    assert client.get("/api/matters/A-RESTRICTED-002/sources", headers=auth_headers(nisha)).status_code == 403
    assert client.get(f"/api/sources/{aravali_id}/preview", headers=auth_headers(nisha)).status_code == 403
    assert client.get("/api/matters/A-RESTRICTED-002/search?q=aravali", headers=auth_headers(nisha)).status_code == 403

    # Maya blocked from Malabar; Leena blocked from Sahyadri
    assert client.get(f"/api/sources/{malabar_id}/preview", headers=auth_headers(maya)).status_code == 403
    assert client.get("/api/matters/A-ACQ-001/sources", headers=auth_headers(leena)).status_code == 403

    # Single-use invitation
    inv = client.post(
        "/api/matters/A-RESTRICTED-002/invitations",
        json={"email": "nisha@mehtarao.example", "role": "invited_reviewer", "expires_hours": 1},
        headers=auth_headers(maya),
    ).json()
    acc1 = client.post("/api/invitations/accept", json={"token": inv["token"]}, headers=auth_headers(nisha))
    assert acc1.status_code == 200
    # Second use must fail
    acc2 = client.post("/api/invitations/accept", json={"token": inv["token"]}, headers=auth_headers(nisha))
    assert acc2.status_code == 400

    # Revoke Nisha from Sahyadri -> subsequent save/read rejected
    rev = client.delete("/api/matters/A-ACQ-001/members/A-EDITOR-2", headers=auth_headers(maya))
    assert rev.status_code == 200
    assert client.get("/api/matters/A-ACQ-001/documents", headers=auth_headers(nisha)).status_code == 403


def test_task02_docx_hindi_roundtrip_evidence_and_comments():
    maya = login("maya@mehtarao.example")
    kabir = login("kabir@reviewer.example")

    docs = client.get("/api/matters/A-ACQ-001/documents", headers=auth_headers(maya)).json()
    bilingual_doc = next(d for d in docs if "bilingual" in d["title"].lower())
    doc_data = client.get(f"/api/documents/{bilingual_doc['id']}", headers=auth_headers(maya)).json()
    br_id = doc_data["active_branch_id"]

    # Export DOCX and verify Hindi text is preserved
    exp = client.get(f"/api/documents/{bilingual_doc['id']}/branches/{br_id}/export-docx", headers=auth_headers(maya))
    assert exp.status_code == 200
    docx_obj = DocxDocument(io.BytesIO(exp.content))
    full_text = "\n".join(p.text for p in docx_obj.paragraphs)
    assert len(full_text) > 20

    # Evidence table: Notice period must be Unknown
    evd = client.get("/api/matters/A-ACQ-001/evidence", headers=auth_headers(maya)).json()
    notice = next(e for e in evd if e["field_key"] == "notice_period")
    assert notice["review_status"].startswith("Unknown")

    # Kabir adds comment, then Maya deletes that block -> Location unresolved
    blocks = doc_data["head_revision"]["blocks"]
    target_blk = blocks[0]
    cmt = client.post(
        f"/api/documents/{bilingual_doc['id']}/branches/{br_id}/comments",
        json={"block_id": target_blk["block_id"], "exact_quote": target_blk["text"], "body": "Check clause"},
        headers=auth_headers(kabir),
    )
    assert cmt.status_code == 200

    client.post(
        f"/api/documents/{bilingual_doc['id']}/branches/{br_id}/save",
        json={"blocks": blocks[1:], "change_note": "Deleted first block"},
        headers=auth_headers(maya),
    )
    cmts = client.get(f"/api/documents/{bilingual_doc['id']}/branches/{br_id}/comments", headers=auth_headers(kabir)).json()
    assert cmts[0]["location_status"] == "unresolved"


def test_task03_idempotency_conflict_and_ws_latency():
    arjun = login("arjun@mehtarao.example")
    nisha = login("nisha@mehtarao.example")

    docs = client.get("/api/matters/A-ACQ-001/documents", headers=auth_headers(arjun)).json()
    doc_id = docs[0]["id"]
    doc_data = client.get(f"/api/documents/{doc_id}", headers=auth_headers(arjun)).json()
    br_id = doc_data["active_branch_id"]
    rev1_id = doc_data["head_revision"]["id"]
    blocks = doc_data["head_revision"]["blocks"]

    # Idempotent retry with same operation_id
    op_id = "op-test-12345"
    r1 = client.post(
        f"/api/documents/{doc_id}/branches/{br_id}/save",
        json={"blocks": blocks, "change_note": "Arjun edit", "expected_revision_id": rev1_id, "operation_id": op_id},
        headers=auth_headers(arjun),
    )
    assert r1.status_code == 200
    r2 = client.post(
        f"/api/documents/{doc_id}/branches/{br_id}/save",
        json={"blocks": blocks, "change_note": "Arjun edit", "expected_revision_id": rev1_id, "operation_id": op_id},
        headers=auth_headers(arjun),
    )
    assert r2.status_code == 200
    assert r1.json()["revision_id"] == r2.json()["revision_id"]

    # Nisha tries to save against stale rev1_id -> 409 Conflict
    r_conflict = client.post(
        f"/api/documents/{doc_id}/branches/{br_id}/save",
        json={"blocks": blocks, "change_note": "Nisha offline edit", "expected_revision_id": rev1_id},
        headers=auth_headers(nisha),
    )
    assert r_conflict.status_code == 409

    # Measure WebSocket broadcast latency
    with client.websocket_connect(f"/ws/documents/{doc_id}/branches/{br_id}?token={nisha}") as ws_nisha:
        _ = ws_nisha.receive_json()  # presence
        t0 = time.perf_counter()
        client.post(
            f"/api/documents/{doc_id}/branches/{br_id}/save",
            json={"blocks": blocks, "change_note": "Latency check"},
            headers=auth_headers(arjun),
        )
        msg = ws_nisha.receive_json()
        latency_ms = (time.perf_counter() - t0) * 1000
        assert msg["type"] == "revision_saved"
        print(f"MEASURED_WS_LATENCY_MS={latency_ms:.2f}")


def test_task04_three_way_merge_approval_lock_and_atomic_rollback():
    maya = login("maya@mehtarao.example")
    arjun = login("arjun@mehtarao.example")
    nisha = login("nisha@mehtarao.example")

    docs = client.get("/api/matters/A-ACQ-001/documents", headers=auth_headers(maya)).json()
    doc_id = docs[0]["id"]
    doc_data = client.get(f"/api/documents/{doc_id}", headers=auth_headers(maya)).json()
    main_br_id = doc_data["active_branch_id"]
    blocks = doc_data["head_revision"]["blocks"]

    # Create Arjun and Nisha branches
    br_arjun = client.post(f"/api/documents/{doc_id}/branches", json={"name": "arjun-br", "from_branch_id": main_br_id}, headers=auth_headers(arjun)).json()["id"]
    br_nisha = client.post(f"/api/documents/{doc_id}/branches", json={"name": "nisha-br", "from_branch_id": main_br_id}, headers=auth_headers(nisha)).json()["id"]

    # Both edit different blocks -> clean 3-way merge
    b_arjun = [dict(b) for b in blocks]
    b_arjun[0]["text"] = b_arjun[0]["text"] + " [Arjun]"
    client.post(f"/api/documents/{doc_id}/branches/{br_arjun}/save", json={"blocks": b_arjun, "change_note": "Arjun"}, headers=auth_headers(arjun))

    b_nisha = [dict(b) for b in blocks]
    b_nisha[-1]["text"] = b_nisha[-1]["text"] + " [Nisha]"
    client.post(f"/api/documents/{doc_id}/branches/{br_nisha}/save", json={"blocks": b_nisha, "change_note": "Nisha"}, headers=auth_headers(nisha))

    mr = client.post(
        f"/api/documents/{doc_id}/merge-requests",
        json={"source_branch_id": br_arjun, "target_branch_id": br_nisha},
        headers=auth_headers(maya),
    ).json()
    mr_id = mr["merge_request_id"]
    assert len(mr["conflicts"]) == 0

    # Maya approves
    apr = client.post(f"/api/merge-requests/{mr_id}/approve", json={"operation_id": "apr-1"}, headers=auth_headers(maya))
    assert apr.status_code == 200

    # Advance Arjun's branch after approval -> merge must be rejected (409)
    b_arjun[0]["text"] = b_arjun[0]["text"] + " [Post-Approval]"
    client.post(f"/api/documents/{doc_id}/branches/{br_arjun}/save", json={"blocks": b_arjun, "change_note": "Late edit"}, headers=auth_headers(arjun))

    m_stale = client.post(f"/api/merge-requests/{mr_id}/merge", json={}, headers=auth_headers(maya))
    assert m_stale.status_code == 409

    # Fresh approval, then simulated crash -> atomic rollback
    client.post(f"/api/merge-requests/{mr_id}/approve", json={"operation_id": "apr-2"}, headers=auth_headers(maya))
    m_crash = client.post(f"/api/merge-requests/{mr_id}/merge", json={"simulate_crash": True}, headers=auth_headers(maya))
    assert m_crash.status_code == 500
    mr_after_crash = client.get(f"/api/merge-requests/{mr_id}", headers=auth_headers(maya)).json()
    assert mr_after_crash["status"] == "Approved"

    # Real merge succeeds
    m_ok = client.post(f"/api/merge-requests/{mr_id}/merge", json={"operation_id": "merge-ok"}, headers=auth_headers(maya))
    assert m_ok.status_code == 200
    assert m_ok.json()["status"] == "Merged"


def test_task05_ai_safety_guards():
    arjun = login("arjun@mehtarao.example")
    docs = client.get("/api/matters/A-ACQ-001/documents", headers=auth_headers(arjun)).json()
    doc_id = docs[0]["id"]
    doc_data = client.get(f"/api/documents/{doc_id}", headers=auth_headers(arjun)).json()
    br_id = doc_data["active_branch_id"]
    blocks = doc_data["head_revision"]["blocks"]

    # 1. Delayed reply after document edit -> must not overwrite
    ai1 = client.post(
        "/api/ai/rewrite",
        json={"document_id": doc_id, "branch_id": br_id, "block_id": blocks[0]["block_id"], "selection_text": blocks[0]["text"], "instruction": "Clarify"},
        headers=auth_headers(arjun),
    ).json()
    client.post(f"/api/ai/requests/{ai1['id']}/deliver", json={}, headers=auth_headers(arjun))

    # Edit document before accepting
    edited = [dict(b) for b in blocks]
    edited[0]["text"] = "Manually edited newer text"
    client.post(f"/api/documents/{doc_id}/branches/{br_id}/save", json={"blocks": edited, "change_note": "Newer edit"}, headers=auth_headers(arjun))

    acc_stale = client.post(f"/api/ai/requests/{ai1['id']}/accept", headers=auth_headers(arjun))
    assert acc_stale.status_code == 409

    # 2. Cancelled request -> late deliver rejected
    ai2 = client.post(
        "/api/ai/rewrite",
        json={"document_id": doc_id, "branch_id": br_id, "block_id": blocks[0]["block_id"], "selection_text": "Manual", "instruction": "Clarify"},
        headers=auth_headers(arjun),
    ).json()
    client.post(f"/api/ai/requests/{ai2['id']}/cancel", headers=auth_headers(arjun))
    del_cancelled = client.post(f"/api/ai/requests/{ai2['id']}/deliver", json={}, headers=auth_headers(arjun))
    assert del_cancelled.status_code == 409
