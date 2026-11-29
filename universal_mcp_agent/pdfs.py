"""Read, fill, create, merge, split, and print PDFs."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from .paths import resolve_under
from .printing import Printer


class PdfTools:
    def __init__(self, workspace: Path, printer: Printer | None = None) -> None:
        self.workspace = workspace.resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.printer = printer or Printer()
        self.rewind = None

    def resolve(self, path: str) -> Path:
        return resolve_under(self.workspace, path)

    def _snap(self, path: Path, action: str) -> None:
        if self.rewind is not None:
            self.rewind.snapshot(path, action)

    def read(self, path: str) -> str:
        file_path = self.resolve(path)
        if not file_path.is_file():
            return f"ERROR: file not found: {file_path}"
        reader = PdfReader(str(file_path))
        pages = []
        for index, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            pages.append(f"--- page {index} ---\n{text}".rstrip())
        fields = reader.get_fields() or {}
        header = f"{file_path.name}: {len(reader.pages)} page(s)"
        if fields:
            header += "\nForm fields: " + ", ".join(fields.keys())
        body = "\n\n".join(pages).strip() or "(no extractable text)"
        return f"{header}\n\n{body}"

    def create(self, filename: str, text: str, title: str = "") -> str:
        dest = self.resolve(filename)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)
        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        y = height - 72
        if title:
            c.setFont("Times-Bold", 16)
            c.drawString(72, y, title)
            y -= 28
        c.setFont("Times-Roman", 11)
        for line in (text or "").splitlines() or [""]:
            if y < 72:
                c.showPage()
                c.setFont("Times-Roman", 11)
                y = height - 72
            c.drawString(72, y, line[:110])
            y -= 16
        c.save()
        self._snap(dest, "pdf_create")
        dest.write_bytes(buffer.getvalue())
        return f"Created PDF {dest.name} ({dest.stat().st_size} bytes) in the workspace."

    def merge(self, inputs: list[str], output: str) -> str:
        writer = PdfWriter()
        used = []
        for name in inputs:
            path = self.resolve(name)
            if not path.is_file():
                return f"ERROR: file not found: {path}"
            writer.append(str(path))
            used.append(path.name)
        dest = self.resolve(output)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._snap(dest, "pdf_merge")
        with dest.open("wb") as handle:
            writer.write(handle)
        return f"Merged {', '.join(used)} into {dest.name} ({len(writer.pages)} pages)."

    def split(self, path: str, pages: str, output: str) -> str:
        source = self.resolve(path)
        if not source.is_file():
            return f"ERROR: file not found: {source}"
        reader = PdfReader(str(source))
        try:
            indexes = parse_page_list(pages, len(reader.pages))
        except ValueError as exc:
            return f"ERROR: {exc}"
        writer = PdfWriter()
        for index in indexes:
            writer.add_page(reader.pages[index])
        dest = self.resolve(output)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._snap(dest, "pdf_split")
        with dest.open("wb") as handle:
            writer.write(handle)
        return f"Wrote pages {pages} of {source.name} to {dest.name} ({len(indexes)} page(s))."

    def fill(self, path: str, fields: dict, output: str) -> str:
        source = self.resolve(path)
        if not source.is_file():
            return f"ERROR: file not found: {source}"
        reader = PdfReader(str(source))
        form = reader.get_fields() or {}
        if not form:
            return f"ERROR: {source.name} has no fillable form fields."
        writer = PdfWriter()
        writer.append(reader)
        missing = [key for key in fields if key not in form]
        writer.update_page_form_field_values(writer.pages[0], {k: str(v) for k, v in fields.items() if k in form})
        dest = self.resolve(output)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)
        self._snap(dest, "pdf_fill")
        with dest.open("wb") as handle:
            writer.write(handle)
        message = f"Filled form into {dest.name}."
        if missing:
            message += " Unknown fields were skipped: " + ", ".join(missing)
        return message

    def print_pdf(self, path: str, printer: str | None = None) -> str:
        file_path = self.resolve(path)
        return self.printer.print_file(file_path, printer=printer)


def parse_page_list(spec: str, page_count: int) -> list[int]:
    """Turn '1-3,5' into 0-based indexes. Pages are 1-based in the spec."""
    indexes: list[int] = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            start_s, end_s = chunk.split("-", 1)
            start, end = int(start_s), int(end_s)
            if start < 1 or end > page_count or start > end:
                raise ValueError(f"page range {chunk} is outside 1-{page_count}")
            indexes.extend(range(start - 1, end))
        else:
            page = int(chunk)
            if page < 1 or page > page_count:
                raise ValueError(f"page {page} is outside 1-{page_count}")
            indexes.append(page - 1)
    if not indexes:
        raise ValueError("no pages selected")
    return indexes
