from collections import deque
from typing import Dict, List, Any, Optional, Tuple
from sqlalchemy.orm import Session
from backend.models import Revision
from backend.security import compute_blocks_hash


def find_lca_revision_id(
    db: Session,
    source_rev_id: str,
    target_rev_id: str,
) -> Optional[str]:
    """
    Find the Lowest Common Ancestor (LCA) of two revisions in the revision DAG.
    Uses BFS distances from both revisions to find the nearest shared ancestor.
    """
    if source_rev_id == target_rev_id:
        return source_rev_id

    def get_ancestors_with_distance(start_id: str) -> Dict[str, int]:
        dist: Dict[str, int] = {start_id: 0}
        q = deque([(start_id, 0)])
        while q:
            curr_id, d = q.popleft()
            rev = db.query(Revision).filter(Revision.id == curr_id).first()
            if not rev:
                continue
            for pid in (rev.parent_revision_ids or []):
                if pid not in dist:
                    dist[pid] = d + 1
                    q.append((pid, d + 1))
        return dist

    src_anc = get_ancestors_with_distance(source_rev_id)
    tgt_anc = get_ancestors_with_distance(target_rev_id)
    common = set(src_anc.keys()) & set(tgt_anc.keys())
    if not common:
        return None

    # Pick the common ancestor with minimum combined distance (and minimum max distance)
    best = min(common, key=lambda r: (src_anc[r] + tgt_anc[r], max(src_anc[r], tgt_anc[r])))
    return best


def three_way_merge(
    base_blocks: List[Dict[str, Any]],
    source_blocks: List[Dict[str, Any]],
    target_blocks: List[Dict[str, Any]],
    resolutions: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], str]:
    """
    Perform a clause-by-clause (block_id) 3-way merge.
    Returns:
      - combined_blocks: list of blocks
      - conflicts: list of conflict dicts
      - combined_hash: sha256 of combined_blocks
    """
    resolutions = resolutions or {}
    base_map = {b["block_id"]: b for b in base_blocks}
    src_map = {b["block_id"]: b for b in source_blocks}
    tgt_map = {b["block_id"]: b for b in target_blocks}

    # Preserve order: base order first, then any new blocks from source, then target
    ordered_ids: List[str] = []
    seen = set()
    for blk in base_blocks + source_blocks + target_blocks:
        bid = blk["block_id"]
        if bid not in seen:
            seen.add(bid)
            ordered_ids.append(bid)

    combined: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []

    for bid in ordered_ids:
        b_blk = base_map.get(bid)
        s_blk = src_map.get(bid)
        t_blk = tgt_map.get(bid)

        b_txt = b_blk["text"] if b_blk else None
        s_txt = s_blk["text"] if s_blk else None
        t_txt = t_blk["text"] if t_blk else None

        if s_txt == t_txt:
            # Both agree (including both deleted)
            if s_blk is not None:
                combined.append(s_blk)
        elif s_txt == b_txt:
            # Only target changed
            if t_blk is not None:
                combined.append(t_blk)
        elif t_txt == b_txt:
            # Only source changed
            if s_blk is not None:
                combined.append(s_blk)
        else:
            # Both changed differently -> Conflict
            res = resolutions.get(bid)
            conflict_entry = {
                "block_id": bid,
                "base_text": b_txt,
                "source_text": s_txt,
                "target_text": t_txt,
                "resolved": bool(res and res.get("reason")),
                "resolution": res,
            }
            conflicts.append(conflict_entry)
            if res and res.get("choice") == "source" and s_blk is not None:
                combined.append(s_blk)
            elif res and res.get("choice") == "target" and t_blk is not None:
                combined.append(t_blk)
            elif res and res.get("choice") == "custom" and res.get("custom_text") is not None:
                template = s_blk or t_blk or b_blk or {"block_id": bid, "type": "paragraph", "level": 0}
                new_blk = dict(template)
                new_blk["text"] = res["custom_text"]
                new_blk["runs"] = [{"text": res["custom_text"], "bold": False, "italic": False}]
                combined.append(new_blk)
            else:
                # Default placeholder in combined until resolved
                if s_blk is not None:
                    combined.append(s_blk)
                elif t_blk is not None:
                    combined.append(t_blk)

    combined_hash = compute_blocks_hash(combined)
    return combined, conflicts, combined_hash
