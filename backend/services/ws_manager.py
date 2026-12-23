from typing import Dict, List, Any
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        # room_key = f"{document_id}:{branch_id}"
        # value = list of {"ws": WebSocket, "user_id": str, "user_name": str, "matter_id": str}
        self.rooms: Dict[str, List[Dict[str, Any]]] = {}

    def _room_key(self, document_id: str, branch_id: str) -> str:
        return f"{document_id}:{branch_id}"

    async def connect(
        self,
        websocket: WebSocket,
        document_id: str,
        branch_id: str,
        user_id: str,
        user_name: str,
        matter_id: str,
    ):
        await websocket.accept()
        key = self._room_key(document_id, branch_id)
        self.rooms.setdefault(key, []).append({
            "ws": websocket,
            "user_id": user_id,
            "user_name": user_name,
            "matter_id": matter_id,
        })
        await self.broadcast_presence(document_id, branch_id)

    def disconnect(self, websocket: WebSocket, document_id: str, branch_id: str):
        key = self._room_key(document_id, branch_id)
        if key in self.rooms:
            self.rooms[key] = [c for c in self.rooms[key] if c["ws"] is not websocket]
            if not self.rooms[key]:
                del self.rooms[key]

    async def broadcast_presence(self, document_id: str, branch_id: str):
        key = self._room_key(document_id, branch_id)
        conns = self.rooms.get(key, [])
        users = []
        seen = set()
        for c in conns:
            if c["user_id"] not in seen:
                seen.add(c["user_id"])
                users.append({"user_id": c["user_id"], "name": c["user_name"]})
        await self.broadcast(document_id, branch_id, {"type": "presence", "users": users})

    async def broadcast(self, document_id: str, branch_id: str, message: dict):
        key = self._room_key(document_id, branch_id)
        conns = list(self.rooms.get(key, []))
        for c in conns:
            try:
                await c["ws"].send_json(message)
            except Exception:
                pass

    async def disconnect_user_from_matter(self, user_id: str, matter_id: str):
        for key, conns in list(self.rooms.items()):
            remaining = []
            for c in conns:
                if c["user_id"] == user_id and c["matter_id"] == matter_id:
                    try:
                        await c["ws"].send_json({
                            "type": "access_revoked",
                            "message": "Access revoked. Unsent offline edits were not saved.",
                        })
                        await c["ws"].close(code=4003)
                    except Exception:
                        pass
                else:
                    remaining.append(c)
            if remaining:
                self.rooms[key] = remaining
            else:
                del self.rooms[key]


ws_manager = ConnectionManager()
