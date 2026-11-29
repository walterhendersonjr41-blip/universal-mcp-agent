from reportlab.lib.colors import black
from reportlab.pdfgen import canvas

from universal_mcp_agent.pdfs import PdfTools
from universal_mcp_agent.printing import Printer
from pypdf import PdfReader


def test_create_read_merge_split(tmp_path):
    tools = PdfTools(tmp_path)
    tools.create("a.pdf", "Alpha page", title="Doc A")
    tools.create("b.pdf", "Beta page", title="Doc B")
    read = tools.read("a.pdf")
    assert "Doc A" in read and "Alpha page" in read
    merged = tools.merge(["a.pdf", "b.pdf"], "ab.pdf")
    assert "2 pages" in merged
    split = tools.split("ab.pdf", "2", "b-only.pdf")
    assert "1 page" in split
    only = tools.read("b-only.pdf")
    assert "Beta page" in only
    assert "Alpha page" not in only


def test_fill_form_fields(tmp_path):
    form_path = tmp_path / "form.pdf"
    c = canvas.Canvas(str(form_path))
    c.drawString(72, 740, "Name")
    c.acroForm.textfield(name="full_name", tooltip="Name", x=72, y=710, width=200, height=20, borderWidth=1, borderColor=black, forceBorder=True)
    c.save()
    tools = PdfTools(tmp_path)
    result = tools.fill("form.pdf", {"full_name": "Test Owner"}, "filled.pdf")
    assert "Filled form" in result
    fields = PdfReader(str(tmp_path / "filled.pdf")).get_fields()
    value = fields["full_name"].get("/V")
    assert str(value) == "Test Owner"


def test_print_uses_lp(tmp_path):
    commands = []

    def runner(command, timeout=15):
        commands.append(command)
        class Result:
            returncode = 0
            stdout = "request id is Printer-1 (1 file)"
            stderr = ""
        return Result()

    tools = PdfTools(tmp_path, printer=Printer(runner=runner))
    tools.create("print-me.pdf", "hello")
    message = tools.print_pdf("print-me.pdf", printer="Office")
    assert "Printer-1" in message
    assert commands[0][0] == "lp"
    assert "-d" in commands[0] and "Office" in commands[0]
    assert str(tmp_path / "print-me.pdf") in commands[0]
