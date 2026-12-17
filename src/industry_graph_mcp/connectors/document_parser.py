"""Document bytes/file parser supporting PDF, XLSX, XLS, and DOCX without external services."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any


def parse_bytes(
    data: bytes,
    url: str = "",
    content_type: str = "",
    *,
    max_pdf_pages: int = 200,
    max_sheet_rows: int = 8000,
) -> dict[str, Any]:
    """Parse PDF / XLSX / XLS / DOCX bytes into structured plain text + extracted table rows."""
    lower_url = (url or "").split("?", 1)[0].lower()
    ct = (content_type or "").lower()

    if lower_url.endswith(".doc") and not lower_url.endswith(".docx"):
        return {"title": Path(lower_url).name, "text": "", "tables_rows": [], "kind": "doc", "error": "unsupported_doc"}

    # 1. PDF (require actual %PDF header so HTML anti-bot pages with .pdf URLs do not spew pypdf warnings)
    if data[:4] == b"%PDF" or ((lower_url.endswith(".pdf") or "application/pdf" in ct) and b"%PDF-" in data[:1024]):
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            pages = reader.pages[:max_pdf_pages]
            texts: list[str] = []
            for idx, page in enumerate(pages):
                txt = (page.extract_text() or "").strip()
                if txt:
                    texts.append(txt)
            meta_title = ""
            try:
                if reader.metadata and getattr(reader.metadata, "title", None):
                    meta_title = str(reader.metadata.title).strip()
            except Exception:
                pass
            return {
                "title": meta_title,
                "text": "\n".join(texts),
                "tables_rows": [],
                "kind": "pdf",
                "error": "",
            }
        except Exception as exc:
            return {"title": "", "text": "", "tables_rows": [], "kind": "pdf", "error": f"pdf_parse_error: {exc}"}

    # 2. XLSX
    if (
        lower_url.endswith((".xlsx", ".xlsm"))
        or "spreadsheetml.sheet" in ct
    ):
        try:
            import openpyxl

            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            rows_out: list[list[str]] = []
            lines: list[str] = []
            for sheet in wb.worksheets:
                lines.append(f"[Sheet: {sheet.title}]")
                for row in sheet.iter_rows(values_only=True):
                    vals = [str(v).strip() if v is not None else "" for v in row]
                    if not any(vals):
                        continue
                    rows_out.append(vals)
                    lines.append(" | ".join(v for v in vals if v))
                    if len(rows_out) >= max_sheet_rows:
                        break
                if len(rows_out) >= max_sheet_rows:
                    break
            wb.close()
            return {"title": "", "text": "\n".join(lines), "tables_rows": rows_out, "kind": "xlsx", "error": ""}
        except Exception as exc:
            return {"title": "", "text": "", "tables_rows": [], "kind": "xlsx", "error": f"xlsx_parse_error: {exc}"}

    # 3. Legacy XLS
    if lower_url.endswith(".xls") or "application/vnd.ms-excel" in ct:
        try:
            import xlrd

            book = xlrd.open_workbook(file_contents=data)
            rows_out = []
            lines = []
            for s_idx in range(book.nsheets):
                sh = book.sheet_by_index(s_idx)
                lines.append(f"[Sheet: {sh.name}]")
                for r_idx in range(sh.nrows):
                    vals = [str(sh.cell_value(r_idx, c_idx)).strip() for c_idx in range(sh.ncols)]
                    if not any(vals):
                        continue
                    rows_out.append(vals)
                    lines.append(" | ".join(v for v in vals if v))
                    if len(rows_out) >= max_sheet_rows:
                        break
                if len(rows_out) >= max_sheet_rows:
                    break
            return {"title": "", "text": "\n".join(lines), "tables_rows": rows_out, "kind": "xls", "error": ""}
        except Exception as exc:
            return {"title": "", "text": "", "tables_rows": [], "kind": "xls", "error": f"xls_parse_error: {exc}"}

    # 4. DOCX
    if lower_url.endswith(".docx") or "wordprocessingml.document" in ct:
        try:
            import docx

            doc = docx.Document(io.BytesIO(data))
            lines: list[str] = []
            rows_out = []
            for p in doc.paragraphs:
                t = p.text.strip()
                if t:
                    lines.append(t)
            for tbl in doc.tables:
                for row in tbl.rows:
                    vals = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                    if any(vals):
                        rows_out.append(vals)
                        lines.append(" | ".join(v for v in vals if v))
            return {"title": "", "text": "\n".join(lines), "tables_rows": rows_out, "kind": "docx", "error": ""}
        except Exception as exc:
            return {"title": "", "text": "", "tables_rows": [], "kind": "docx", "error": f"docx_parse_error: {exc}"}

    return {"title": "", "text": "", "tables_rows": [], "kind": "unknown", "error": "unsupported_format"}


def parse_local_file(path: str | Path) -> dict[str, Any]:
    """Read & parse a local PDF / XLSX / XLS / DOCX / CSV / TXT file."""
    p = Path(path)
    if not p.exists():
        return {"title": "", "text": "", "tables_rows": [], "kind": "missing", "error": f"File not found: {p}"}
    suffix = p.suffix.lower()
    if suffix in (".txt", ".md", ".csv", ".tsv", ".json"):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        return {"title": p.name, "text": txt, "tables_rows": [], "kind": suffix.lstrip("."), "error": ""}
    data = p.read_bytes()
    return parse_bytes(data, url=str(p))
