import io
import uuid
from typing import List, Dict, Any
from docx import Document as DocxDocument
from pypdf import PdfReader


def extract_blocks_from_docx(file_bytes: bytes) -> List[Dict[str, Any]]:
    """
    Parse a DOCX file into structured blocks:
    {
      "block_id": str,
      "type": "heading" | "paragraph" | "bullet_list" | "numbered_list",
      "level": int (for headings, 1-3),
      "text": str,
      "runs": [{"text": str, "bold": bool, "italic": bool}]
    }
    """
    doc = DocxDocument(io.BytesIO(file_bytes))
    blocks: List[Dict[str, Any]] = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style_name = (para.style.name or "").lower() if para.style else ""
        block_type = "paragraph"
        level = 0
        if "heading" in style_name:
            block_type = "heading"
            for digit in ("1", "2", "3", "4"):
                if digit in style_name:
                    level = int(digit)
                    break
            if level == 0:
                level = 1
        elif "list bullet" in style_name or "bullet" in style_name:
            block_type = "bullet_list"
        elif "list number" in style_name or "number" in style_name:
            block_type = "numbered_list"

        runs = []
        for r in para.runs:
            if r.text:
                runs.append({
                    "text": r.text,
                    "bold": bool(r.bold),
                    "italic": bool(r.italic),
                })
        if not runs:
            runs = [{"text": text, "bold": False, "italic": False}]

        blocks.append({
            "block_id": f"blk-{uuid.uuid4().hex[:8]}",
            "type": block_type,
            "level": level,
            "text": text,
            "runs": runs,
        })
    return blocks


def export_blocks_to_docx(blocks: List[Dict[str, Any]], title: str = "Document") -> bytes:
    """
    Export structured blocks back to DOCX preserving headings, bullet lists,
    numbered lists, bold, italic, and Hindi/Devanagari Unicode text.
    """
    doc = DocxDocument()
    for blk in blocks:
        btype = blk.get("type", "paragraph")
        level = blk.get("level", 1) or 1
        runs = blk.get("runs")
        text = blk.get("text", "")

        if btype == "heading":
            p = doc.add_heading(level=min(max(level, 1), 3))
        elif btype == "bullet_list":
            p = doc.add_paragraph(style="List Bullet")
        elif btype == "numbered_list":
            p = doc.add_paragraph(style="List Number")
        else:
            p = doc.add_paragraph()

        if runs and isinstance(runs, list):
            for r in runs:
                run = p.add_run(r.get("text", ""))
                run.bold = bool(r.get("bold", False))
                run.italic = bool(r.get("italic", False))
        else:
            p.add_run(text)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()


def extract_text_from_pdf(file_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(file_bytes))
    pages = []
    for i, page in enumerate(reader.pages):
        txt = page.extract_text() or ""
        pages.append(f"--- Page {i + 1} ---\n{txt.strip()}")
    return "\n\n".join(pages).strip()
