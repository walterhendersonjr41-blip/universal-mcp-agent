"""Cursive or uploaded e-signatures stamped onto a PDF only after approval."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas

from .paths import resolve_under

BUNDLED_FONT = Path(__file__).resolve().parent / "fonts" / "DancingScript-Regular.ttf"


class Signatures:
    def __init__(self, workspace: Path, signatures_dir: Path, font_path: Path | None = None) -> None:
        self.workspace = workspace.resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.signatures_dir = signatures_dir
        self.signatures_dir.mkdir(parents=True, exist_ok=True)
        self.font_path = font_path or BUNDLED_FONT
        self.rewind = None

    def render_cursive(self, name: str, filename: str = "signature.png", size: int = 96) -> Path:
        name = (name or "").strip()
        if not name:
            raise ValueError("a name is required to render a signature")
        if not self.font_path.is_file():
            raise FileNotFoundError(f"cursive font not found at {self.font_path}")
        font = ImageFont.truetype(str(self.font_path), size=size)
        dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        draw = ImageDraw.Draw(dummy)
        left, top, right, bottom = draw.textbbox((0, 0), name, font=font)
        width, height = right - left + 24, bottom - top + 24
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(image).text((12 - left, 12 - top), name, font=font, fill=(16, 24, 64, 255))
        dest_name = Path(filename).name
        if not dest_name.lower().endswith(".png"):
            dest_name += ".png"
        dest = self.signatures_dir / dest_name
        image.save(dest)
        return dest

    def save_upload(self, source: Path, filename: str | None = None) -> Path:
        source = source.resolve()
        if not source.is_file():
            raise FileNotFoundError(str(source))
        dest = self.signatures_dir / (filename or source.name)
        Image.open(source).convert("RGBA").save(dest)
        return dest

    def list_saved(self) -> list[str]:
        return sorted(path.name for path in self.signatures_dir.iterdir() if path.is_file() and not path.name.startswith("."))

    def stamp(
        self,
        pdf_path: str,
        output: str,
        *,
        name: str = "",
        image: str = "",
        page: int = 1,
        x: float = 72,
        y: float = 72,
        width: float = 180,
    ) -> str:
        """Stamp a signature onto a PDF. Call this only after the approval gate has passed."""
        source = resolve_under(self.workspace, pdf_path)
        if not source.is_file():
            return f"ERROR: file not found: {source}"
        if image:
            image_path = Path(image)
            if not image_path.is_absolute():
                uploaded = self.signatures_dir / image_path.name
                workspace_copy = self.workspace / image_path
                if uploaded.is_file():
                    image_path = uploaded
                elif workspace_copy.is_file():
                    image_path = workspace_copy
                else:
                    return f"ERROR: signature image not found: {image}"
            if not image_path.is_file():
                return f"ERROR: signature image not found: {image_path}"
        elif name:
            image_path = self.render_cursive(name)
        else:
            return "ERROR: provide a name to render in cursive, or an uploaded signature image."

        reader = PdfReader(str(source))
        if page < 1 or page > len(reader.pages):
            return f"ERROR: page {page} is outside 1-{len(reader.pages)}"
        target = reader.pages[page - 1]
        pw, ph = float(target.mediabox.width), float(target.mediabox.height)
        overlay_buf = BytesIO()
        c = pdf_canvas.Canvas(overlay_buf, pagesize=(pw, ph))
        c.drawImage(ImageReader(str(image_path)), x, y, width=width, preserveAspectRatio=True, mask="auto")
        c.save()
        overlay_buf.seek(0)
        overlay = PdfReader(overlay_buf)
        writer = PdfWriter()
        writer.append(reader)
        writer.pages[page - 1].merge_page(overlay.pages[0])
        dest = resolve_under(self.workspace, output)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if self.rewind is not None:
            self.rewind.snapshot(dest, "stamp_signature")
        with dest.open("wb") as handle:
            writer.write(handle)
        how = f"cursive name '{name}'" if name and not image else f"image {image_path.name}"
        return f"Stamped {how} onto page {page} of {source.name}; saved as {dest.name}."
