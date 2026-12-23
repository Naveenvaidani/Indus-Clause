# Indus Clause — Evidence-Linked Legal Drafting & Review

Repository: https://github.com/Naveenvaidani/Indus-Clause

A locally runnable full-stack prototype for a collaborative legal document workspace built with **Next.js (App Router, TypeScript, Tailwind CSS)** and **Python 3.11+ (FastAPI, SQLAlchemy, SQLite WAL)**.

---

## 1. Prerequisites & Installation

- **OS:** Windows 10/11, macOS, or Linux
- **Python:** 3.11+ (tested on Python 3.13.12)
- **Node.js:** 18+ (tested on Node v24.13.0, npm 11.6.2)

### Backend Setup
```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate

pip install -r backend/requirements.txt
cp .env.example .env
```

### Seed / Reset Database
Restores the SQLite WAL database, encrypted file store (`storage/encrypted_files/`), and all fixtures from `sample_data/seed_data.json`, `sample_data/source_manifest.json`, and `sample_data/sources/`:
```bash
python -m backend.seed --reset
```

### Frontend Setup
```bash
cd frontend
npm install
```

---

## 2. Running Locally

1. **Start Backend (port 8000):**
   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```
2. **Start Frontend (port 3000):**
   ```bash
   cd frontend
   npm run dev
   ```
3. Open **http://localhost:3000** in your browser.

### Optional: Live Local AI with Ollama
By default, `AI_MODE=demo` uses `sample_data/ai_cases.json` with zero model downloads. To use a live local **Ollama** model instead:
1. Install Ollama and pull a model:
   ```bash
   ollama pull llama3.2
   ollama serve
   ```
2. Set `AI_MODE=ollama` in `.env` (and optionally `OLLAMA_MODEL=llama3.2`), then restart the backend. If Ollama is unreachable, it automatically falls back to demo mode.

---

## 3. Local Test Accounts

All seeded accounts use the local password: **`Pramaan2027!`**

| Name | Email | Firm | Role & Access |
| --- | --- | --- | --- |
| **Maya Sen** | `maya@mehtarao.example` | Mehta & Rao Legal | Partner — Sahyadri Components + Aravali Research |
| **Arjun Rao** | `arjun@mehtarao.example` | Mehta & Rao Legal | Editor — Sahyadri Components + Aravali Research |
| **Nisha Verma** | `nisha@mehtarao.example` | Mehta & Rao Legal | Editor — Sahyadri Components ONLY (blocked from Aravali) |
| **Kabir Das** | `kabir@reviewer.example` | Mehta & Rao Legal | Invited Reviewer — Sahyadri Components ONLY |
| **Leena Shah** | `leena@iyermenon.example` | Iyer & Menon Associates | Partner — Malabar Trading ONLY |

---

## 4. Running Automated Tests & Measured Latency

Run the full `pytest` suite covering Tasks 01–05:
```bash
python -m pytest -s tests/test_all_tasks.py
```

- **Measured Real-Time Edit Latency:** `10.58 ms` (measured in `test_task03_idempotency_conflict_and_ws_latency` via `time.perf_counter()` from Arjun's `POST /save` call to Nisha's WebSocket `revision_saved` frame receipt over `TestClient`).

---

## 5. Architecture Choices

- **Database & Atomicity:** SQLite with `PRAGMA journal_mode=WAL`, `PRAGMA synchronous=NORMAL`, and `PRAGMA foreign_keys=ON`. Multi-record merge commits (`Revision`, `Branch.head_revision_id`, `MergeRequest.status`, `AuditLog`) execute inside a single SQLAlchemy transaction with `db.rollback()` on any failure.
- **Collaboration & Conflict Handling:** Optimistic version-checked saves (`expected_revision_id` -> `409 Conflict` if stale) combined with client-generated `operation_id` stored in `idempotency_records` so lost-reply retries never duplicate revisions. Real-time presence and live updates are broadcast over FastAPI WebSockets (`ws_manager.py`).
- **Encryption at Rest:** Private uploaded files are encrypted at rest using `cryptography.fernet.Fernet` with keys loaded from `ENCRYPTION_KEY` or `.encryption_key`.
- **Git-Style Merge & Approval Lock:** `find_lca_revision_id` performs BFS on the revision DAG (`parent_revision_ids`) to locate the Lowest Common Ancestor. `three_way_merge` compares `base`, `source`, and `target` by `block_id`. Partner approvals record `(source_revision_id, target_revision_id, combined_text_hash)` and are automatically invalidated if either branch advances or combined text changes.
- **Demo AI Mode:** Uses `sample_data/ai_cases.json` with zero API keys or model downloads, enforcing `attempt_number`, `cancelled` rejection, `input_revision_id` staleness, and `context_snapshot_hash` checks.

---

## 6. Reused Libraries & Limitations

- **Libraries:** FastAPI, Uvicorn, SQLAlchemy, Pydantic, `cryptography`, PyJWT, Passlib/bcrypt, `python-docx`, `pypdf`, Next.js, React, Tailwind CSS, Lucide React.
- **Limitations:**
  - The frontend uses structured block textareas rather than a full ProseMirror/TipTap AST editor; inline character-level bold/italic ranges are preserved in DOCX round-trip via `runs` but edited as plain text per block in the UI.
  - Real-time collaboration uses optimistic revision locking rather than character-level CRDTs (Yjs), so concurrent edits to the exact same branch head surface a `409 Conflict` rather than auto-merging keystrokes.
