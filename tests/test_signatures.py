from pypdf import PdfReader

from universal_mcp_agent.approvals import ApprovalGate
from universal_mcp_agent.config import POLICY_PATH
from universal_mcp_agent.pdfs import PdfTools
from universal_mcp_agent.signatures import Signatures
from tests.conftest import text_reply, tool_reply


def test_cursive_signature_is_stamped_on_pdf(tmp_path):
    pdfs = PdfTools(tmp_path)
    pdfs.create("contract.pdf", "Please sign below.")
    signs = Signatures(tmp_path, tmp_path / "signatures")
    image = signs.render_cursive("Ada Lovelace")
    assert image.is_file()
    assert image.stat().st_size > 0
    before = (tmp_path / "contract.pdf").stat().st_size
    result = signs.stamp("contract.pdf", "signed.pdf", name="Ada Lovelace", page=1, x=72, y=120, width=200)
    assert "Stamped" in result
    signed = tmp_path / "signed.pdf"
    assert signed.is_file()
    assert signed.stat().st_size >= before
    assert len(PdfReader(str(signed)).pages) == 1


def test_stamp_signature_tool_requires_approval(tmp_path):
    gate = ApprovalGate(POLICY_PATH, tmp_path / "approvals.json")
    rule = gate.required_rule("stamp_signature", {"path": "contract.pdf", "name": "Ada"})
    assert rule is not None
    assert rule.id == "sign"


async def test_agent_does_not_stamp_until_approved(harness):
    agent = harness["agent"]
    llm = harness["llm"]
    llm.replies = [
        tool_reply("stamp_signature", {"path": "contract.pdf", "output": "signed.pdf", "name": "Owner"}, "c1"),
        text_reply("I stamped it after you approved."),
    ]
    # Put a real PDF in the runtime workspace if we can; approval happens before execute.
    job = await agent.run("sign the contract")
    assert job.status == "needs_approval"
    assert agent.gate.pending()[0].rule_id == "sign"
    # The file must not have been created yet if workspace is the repo default and empty.
