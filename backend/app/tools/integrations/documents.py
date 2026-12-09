"""Document and structured data processing tools (TXT, CSV, JSON, MD, DOCX, XLSX, PDF)."""

import base64
import csv
import io
import json
import re
from typing import Any
from xml.etree import ElementTree
import zipfile

from app.agents.base.agent_context import AgentExecutionContext
from app.core.config import get_settings
from app.tools.base import BaseTool
from app.tools.exceptions import ToolValidationError
from app.tools.schemas import ToolDescriptor

_MAX_ZIP_UNCOMPRESSED_BYTES = 10_000_000


def _read_docx_bytes(raw: bytes) -> str:
    if len(raw) > get_settings().TOOL_MAX_FILE_SIZE_BYTES:
        raise ToolValidationError("DOCX payload exceeds maximum size limit.", tool_name="document_processing")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            info = zf.getinfo("word/document.xml")
            if info.file_size > _MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ToolValidationError("DOCX XML exceeds safe uncompressed size limit.", tool_name="document_processing")
            xml_bytes = zf.read(info)
    except KeyError as exc:
        raise ToolValidationError("Invalid DOCX archive: missing word/document.xml.", tool_name="document_processing") from exc
    except zipfile.BadZipFile as exc:
        raise ToolValidationError("Invalid DOCX binary payload.", tool_name="document_processing") from exc

    root = ElementTree.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for p in root.iter():
        if p.tag.endswith("}p") or p.tag == "p":
            texts = [t.text for t in p.iter() if (t.tag.endswith("}t") or t.tag == "t") and t.text]
            if texts:
                paragraphs.append("".join(texts))
    return "\n".join(paragraphs)


def _create_docx_bytes(title: str, content: str) -> bytes:
    """Create a minimal valid OOXML .docx package in memory."""
    from xml.sax.saxutils import escape

    lines = [title, ""] + content.splitlines()
    paras_xml = "".join(
        f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>" for line in lines
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paras_xml}</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/></Relationships>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("word/document.xml", document_xml)
    return buf.getvalue()


def _read_xlsx_bytes(raw: bytes) -> dict[str, Any]:
    if len(raw) > get_settings().TOOL_MAX_FILE_SIZE_BYTES:
        raise ToolValidationError("XLSX payload exceeds maximum size limit.", tool_name="document_processing")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                ss_info = zf.getinfo("xl/sharedStrings.xml")
                if ss_info.file_size > _MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise ToolValidationError("XLSX sharedStrings exceeds safe size.", tool_name="document_processing")
                ss_root = ElementTree.fromstring(zf.read(ss_info))
                for si in ss_root:
                    texts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                    shared_strings.append("".join(texts))

            sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not sheet_names:
                raise ToolValidationError("Invalid XLSX archive: no worksheets found.", tool_name="document_processing")

            rows: list[list[str]] = []
            ws_info = zf.getinfo(sheet_names[0])
            if ws_info.file_size > _MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ToolValidationError("XLSX worksheet exceeds safe size.", tool_name="document_processing")
            ws_root = ElementTree.fromstring(zf.read(ws_info))
            for row_el in ws_root.iter():
                if row_el.tag.endswith("}row") or row_el.tag == "row":
                    row_vals: list[str] = []
                    for cell in row_el:
                        if not (cell.tag.endswith("}c") or cell.tag == "c"):
                            continue
                        cell_type = cell.attrib.get("t", "")
                        val_text = ""
                        for child in cell:
                            if child.tag.endswith("}v") or child.tag == "v":
                                val_text = child.text or ""
                            elif child.tag.endswith("}is") or child.tag == "is":
                                val_text = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t"))
                        if cell_type == "s" and val_text.isdigit() and int(val_text) < len(shared_strings):
                            row_vals.append(shared_strings[int(val_text)])
                        else:
                            row_vals.append(val_text)
                    rows.append(row_vals)
            return {"sheet_count": len(sheet_names), "row_count": len(rows), "rows": rows[:100]}
    except zipfile.BadZipFile as exc:
        raise ToolValidationError("Invalid XLSX binary payload.", tool_name="document_processing") from exc


class FileProcessingTool(BaseTool):
    """Parse and inspect structured JSON, CSV, or plain text payloads safely in memory."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="file_processing",
            category="data",
            description="Parse and inspect structured CSV, JSON, or text payloads safely in memory.",
            capabilities=["parse_csv", "parse_json", "inspect_text", "structured_data"],
            input_schema={
                "type": "object",
                "required": ["format", "content"],
                "properties": {
                    "format": {"type": "string", "enum": ["json", "csv", "text"]},
                    "content": {"type": "string"},
                },
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=True,
            integration_name="documents",
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        fmt = str(arguments["format"]).lower()
        content = str(arguments["content"])
        if fmt == "json":
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as exc:
                raise ToolValidationError(f"Invalid JSON payload: {exc}", tool_name="file_processing") from exc
            return {"format": "json", "parsed": parsed}
        if fmt == "csv":
            reader = csv.DictReader(io.StringIO(content))
            rows = list(reader)
            return {"format": "csv", "row_count": len(rows), "columns": reader.fieldnames or [], "rows": rows[:100]}
        lines = content.splitlines()
        return {"format": "text", "line_count": len(lines), "char_count": len(content), "preview": content[:500]}


class DocumentGenerationTool(BaseTool):
    """Format structured sections into Markdown, JSON, or DOCX document payloads."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="document_generation",
            category="documents",
            description="Format structured sections into a Markdown, JSON, or DOCX document payload.",
            capabilities=["generate_document", "markdown", "docx_export", "report_drafting"],
            input_schema={
                "type": "object",
                "required": ["title", "content"],
                "properties": {
                    "title": {"type": "string"},
                    "content": {"type": "string"},
                    "format": {"type": "string", "enum": ["markdown", "json", "docx"]},
                },
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=True,
            integration_name="documents",
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        title = str(arguments["title"]).strip()
        content = str(arguments["content"])
        fmt = str(arguments.get("format", "markdown")).lower()
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", title.lower()).strip("-") or "document"
        if fmt == "docx":
            raw = _create_docx_bytes(title, content)
            return {
                "filename": f"{slug}.docx",
                "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "byte_length": len(raw),
                "content_base64": base64.b64encode(raw).decode("ascii"),
            }
        if fmt == "json":
            body = json.dumps({"title": title, "content": content}, indent=2)
            ext = "json"
            mime = "application/json"
        else:
            body = f"# {title}\n\n{content}\n"
            ext = "md"
            mime = "text/markdown"
        return {
            "filename": f"{slug}.{ext}",
            "mime_type": mime,
            "byte_length": len(body.encode("utf-8")),
            "document": body,
        }


class PdfExtractionTool(BaseTool):
    """Extract text from base64-encoded PDF bytes when a PDF parser is installed."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="pdf_extraction",
            category="documents",
            description="Extract text from authorized PDF bytes when pypdf is installed.",
            capabilities=["pdf_extract", "document_read", "text_extraction"],
            input_schema={
                "type": "object",
                "required": ["content_base64"],
                "properties": {"content_base64": {"type": "string"}},
            },
            output_schema={"type": "object"},
            required_permissions=["allow_external_tools"],
            requires_approval=True,
            is_external=False,
            is_idempotent=True,
            integration_name="documents",
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        try:
            import pypdf  # type: ignore[import-not-found]
        except ImportError:
            return {
                "supported": False,
                "detail": "Optional 'pypdf' dependency is not installed in this environment.",
            }
        try:
            raw = base64.b64decode(str(arguments["content_base64"]), validate=True)
        except Exception as exc:
            raise ToolValidationError(f"Invalid base64 PDF payload: {exc}", tool_name="pdf_extraction") from exc
        if len(raw) > get_settings().TOOL_MAX_FILE_SIZE_BYTES:
            raise ToolValidationError("PDF payload exceeds maximum allowed size.", tool_name="pdf_extraction")
        reader = pypdf.PdfReader(io.BytesIO(raw))
        pages = [page.extract_text() or "" for page in reader.pages]
        return {"supported": True, "page_count": len(pages), "text": "\n".join(pages)}


class DocumentProcessingTool(BaseTool):
    """Unified Phase 6 document parser & summarizer for TXT, CSV, JSON, DOCX, XLSX, and PDF."""

    def __init__(self) -> None:
        self.descriptor = ToolDescriptor(
            name="document_processing",
            category="documents",
            description="Extract text, tables, and summary statistics from TXT, CSV, JSON, DOCX, XLSX, or PDF payloads.",
            capabilities=["parse_docx", "parse_xlsx", "parse_csv", "parse_pdf", "document_summary"],
            input_schema={
                "type": "object",
                "required": ["format"],
                "properties": {
                    "format": {"type": "string", "enum": ["txt", "csv", "json", "docx", "xlsx", "pdf"]},
                    "content": {"type": "string"},
                    "content_base64": {"type": "string"},
                },
            },
            output_schema={"type": "object"},
            required_permissions=[],
            requires_approval=False,
            is_external=False,
            is_idempotent=True,
            integration_name="documents",
        )

    async def execute(self, arguments: dict[str, Any], *, context: AgentExecutionContext) -> dict[str, Any]:
        fmt = str(arguments["format"]).lower()
        text_content = arguments.get("content")
        b64_content = arguments.get("content_base64")

        if fmt in ("docx", "xlsx", "pdf"):
            if not isinstance(b64_content, str) or not b64_content.strip():
                raise ToolValidationError(f"'content_base64' is required for '{fmt}' documents.", tool_name="document_processing")
            try:
                raw = base64.b64decode(b64_content, validate=True)
            except Exception as exc:
                raise ToolValidationError(f"Invalid base64 data: {exc}", tool_name="document_processing") from exc

            if fmt == "docx":
                extracted = _read_docx_bytes(raw)
                return {
                    "format": "docx",
                    "supported": True,
                    "word_count": len(extracted.split()),
                    "char_count": len(extracted),
                    "text": extracted[:12000],
                }
            if fmt == "xlsx":
                sheet_data = _read_xlsx_bytes(raw)
                return {"format": "xlsx", "supported": True, **sheet_data}

            try:
                import pypdf  # type: ignore[import-not-found]
            except ImportError:
                return {
                    "format": "pdf",
                    "supported": False,
                    "detail": "Optional 'pypdf' dependency is not installed in this environment.",
                }
            reader = pypdf.PdfReader(io.BytesIO(raw))
            pages = [page.extract_text() or "" for page in reader.pages]
            joined = "\n".join(pages)
            return {
                "format": "pdf",
                "supported": True,
                "page_count": len(pages),
                "word_count": len(joined.split()),
                "text": joined[:12000],
            }

        if not isinstance(text_content, str):
            raise ToolValidationError(f"'content' string is required for '{fmt}' documents.", tool_name="document_processing")

        if fmt == "json":
            parsed = json.loads(text_content)
            return {"format": "json", "supported": True, "parsed": parsed}
        if fmt == "csv":
            reader = csv.DictReader(io.StringIO(text_content))
            rows = list(reader)
            return {"format": "csv", "supported": True, "row_count": len(rows), "columns": reader.fieldnames or [], "rows": rows[:100]}
        words = text_content.split()
        return {
            "format": "txt",
            "supported": True,
            "line_count": len(text_content.splitlines()),
            "word_count": len(words),
            "char_count": len(text_content),
            "preview": text_content[:2000],
        }
