from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings
from backend.database import Base, engine, SessionLocal
from backend.models import User, Document, MatterMembership
from backend.security import decode_token
from backend.services.ws_manager import ws_manager
from backend.routers import auth_matters, documents, branches_merge, ai

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Pramaan Legal Workspace API", version="1.0.0")

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_matters.router)
app.include_router(documents.router)
app.include_router(branches_merge.router)
app.include_router(ai.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "ai_mode": settings.ai_mode}


@app.websocket("/ws/documents/{doc_id}/branches/{branch_id}")
async def document_ws(
    websocket: WebSocket,
    doc_id: str,
    branch_id: str,
    token: str = Query(...),
):
    db = SessionLocal()
    try:
        payload = decode_token(token)
        user = db.query(User).filter(User.id == payload.get("sub")).first()
        if not user or user.token_version != payload.get("token_version"):
            await websocket.close(code=4001)
            return
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if not doc:
            await websocket.close(code=4003)
            return
        mem = (
            db.query(MatterMembership)
            .filter(
                MatterMembership.matter_id == doc.matter_id,
                MatterMembership.user_id == user.id,
                MatterMembership.is_active == True,  # noqa: E712
            )
            .first()
        )
        if not mem:
            await websocket.close(code=4003)
            return
        matter_id = doc.matter_id
        user_id = user.id
        user_name = user.name
    except Exception:
        await websocket.close(code=4001)
        return
    finally:
        db.close()

    await ws_manager.connect(websocket, doc_id, branch_id, user_id, user_name, matter_id)
    try:
        while True:
            data = await websocket.receive_json()
            # Re-verify active membership on every incoming WS message
            db_check = SessionLocal()
            try:
                mem_check = (
                    db_check.query(MatterMembership)
                    .filter(
                        MatterMembership.matter_id == matter_id,
                        MatterMembership.user_id == user_id,
                        MatterMembership.is_active == True,  # noqa: E712
                    )
                    .first()
                )
                if not mem_check:
                    await websocket.send_json({
                        "type": "access_revoked",
                        "message": "Access revoked. Unsent offline edits were not saved.",
                    })
                    await websocket.close(code=4003)
                    break
            finally:
                db_check.close()

            if data.get("type") == "live_patch":
                await ws_manager.broadcast(doc_id, branch_id, {
                    "type": "live_patch",
                    "user_id": user_id,
                    "user_name": user_name,
                    "blocks": data.get("blocks", []),
                    "sent_at": data.get("sent_at"),
                })
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, doc_id, branch_id)
        await ws_manager.broadcast_presence(doc_id, branch_id)
