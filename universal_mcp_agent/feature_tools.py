"""Built-in tools for Round A features: talks, vault, PDFs, signatures, drives, printing."""

from __future__ import annotations

import json
from typing import Any

from .conversations import MultiAI
from .flashdrive import FlashDrives
from .images import Images
from .pdfs import PdfTools
from .printing import Printer
from .signatures import Signatures
from .vault import Vault


def _tool(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    params: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        params["required"] = required
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


SPECS = [
    _tool(
        "ai_conversation",
        "Run a recorded back-and-forth between two or more AI models. The log stores only what each model actually said.",
        {
            "topic": {"type": "string", "description": "What they should discuss"},
            "models": {"type": "string", "description": "Optional comma-separated LiteLLM model names. Defaults to MULTI_AI_MODELS."},
            "rounds": {"type": "integer", "description": "How many rounds (1-6). Each round lets every model speak once."},
        },
        ["topic"],
    ),
    _tool(
        "continue_ai_conversation",
        "Continue an existing recorded multi-AI conversation.",
        {
            "conversation_id": {"type": "string"},
            "instruction": {"type": "string", "description": "Optional follow-up for the models"},
            "rounds": {"type": "integer"},
        },
        ["conversation_id"],
    ),
    _tool("list_ai_conversations", "List recorded multi-AI conversations.", {}),
    _tool("read_ai_conversation", "Read the real log of a multi-AI conversation.", {"conversation_id": {"type": "string"}}, ["conversation_id"]),
    _tool("vault_unlock", "Unlock the encrypted password vault with the master passphrase.", {"passphrase": {"type": "string"}}, ["passphrase"]),
    _tool(
        "vault_store",
        "Store a secret in the encrypted vault. The secret is not written to the action log.",
        {"name": {"type": "string"}, "secret": {"type": "string"}, "kind": {"type": "string"}, "note": {"type": "string"}},
        ["name", "secret"],
    ),
    _tool("vault_get", "Read a secret from the unlocked vault. Use it only to fill a form or sign in. It will be redacted in the action log.", {"name": {"type": "string"}}, ["name"]),
    _tool("vault_list", "List the names of vault entries, not their secrets.", {}),
    _tool("vault_delete", "Delete a vault entry.", {"name": {"type": "string"}}, ["name"]),
    _tool("pdf_read", "Extract text and form field names from a PDF in the workspace.", {"path": {"type": "string"}}, ["path"]),
    _tool("pdf_create", "Create a new PDF in the workspace from plain text.", {"filename": {"type": "string"}, "text": {"type": "string"}, "title": {"type": "string"}}, ["filename", "text"]),
    _tool("pdf_merge", "Merge PDF files from the workspace into one file.", {"inputs": {"type": "string", "description": "Comma-separated file names"}, "output": {"type": "string"}}, ["inputs", "output"]),
    _tool("pdf_split", "Copy selected pages of a PDF into a new file. Pages are like 1-3,5.", {"path": {"type": "string"}, "pages": {"type": "string"}, "output": {"type": "string"}}, ["path", "pages", "output"]),
    _tool("pdf_fill", "Fill fillable PDF form fields. fields_json is a JSON object of field name to value.", {"path": {"type": "string"}, "fields_json": {"type": "string"}, "output": {"type": "string"}}, ["path", "fields_json", "output"]),
    _tool("pdf_print", "Print a workspace PDF through CUPS (lp).", {"path": {"type": "string"}, "printer": {"type": "string"}}, ["path"]),
    _tool("list_printers", "List CUPS printers on this computer.", {}),
    _tool(
        "stamp_signature",
        "Stamp a cursive name or an uploaded signature image onto a PDF. This always waits for the owner's approval.",
        {
            "path": {"type": "string"},
            "output": {"type": "string"},
            "name": {"type": "string", "description": "Name to render in cursive"},
            "image": {"type": "string", "description": "Optional saved or workspace signature image"},
            "page": {"type": "integer"},
            "x": {"type": "number", "description": "X position in PDF points from the left"},
            "y": {"type": "number", "description": "Y position in PDF points from the bottom"},
            "width": {"type": "number"},
        },
        ["path", "output"],
    ),
    _tool("render_cursive_name", "Render a name in a cursive font and save it as a signature image (does not stamp a PDF).", {"name": {"type": "string"}, "filename": {"type": "string"}}, ["name"]),
    _tool("list_signatures", "List saved signature images.", {}),
    _tool(
        "generate_image",
        "Make a picture from a text description and save it to the outbox.",
        {
            "prompt": {"type": "string", "description": "What the picture should show"},
            "filename": {"type": "string", "description": "Optional file name, like sunset.png. Defaults to picture-<time>.png"},
        },
        ["prompt"],
    ),
    _tool("list_flash_drives", "List mounted USB or removable drives.", {}),
    _tool("flash_list", "List files on a mounted flash drive.", {"mount": {"type": "string"}, "folder": {"type": "string"}}, ["mount"]),
    _tool("flash_read", "Read a text file from a mounted flash drive.", {"mount": {"type": "string"}, "path": {"type": "string"}}, ["mount", "path"]),
    _tool("flash_write", "Write a text file to a mounted flash drive.", {"mount": {"type": "string"}, "path": {"type": "string"}, "content": {"type": "string"}}, ["mount", "path", "content"]),
]


REDACT_RESULTS = {"vault_get", "vault_store", "vault_unlock"}


class FeatureTools:
    def __init__(
        self,
        *,
        conversations: MultiAI | None = None,
        vault: Vault | None = None,
        pdfs: PdfTools | None = None,
        signatures: Signatures | None = None,
        drives: FlashDrives | None = None,
        printer: Printer | None = None,
        images: Images | None = None,
    ) -> None:
        self.conversations = conversations
        self.vault = vault
        self.pdfs = pdfs
        self.signatures = signatures
        self.drives = drives
        self.printer = printer
        self.images = images

    def openai_tools(self) -> list[dict[str, Any]]:
        return list(SPECS)

    def tool_names(self) -> set[str]:
        return {spec["function"]["name"] for spec in SPECS}

    def is_browser_tool(self, name: str) -> bool:
        return False

    async def call(self, name: str, arguments: dict[str, Any] | None) -> str:
        arguments = arguments or {}
        try:
            return await self._call(name, arguments)
        except Exception as exc:  # noqa: BLE001 — honest errors
            return f"ERROR: {type(exc).__name__}: {exc}"

    async def _call(self, name: str, arguments: dict[str, Any]) -> str:
        if name in {"ai_conversation", "continue_ai_conversation", "list_ai_conversations", "read_ai_conversation"}:
            if self.conversations is None:
                return "ERROR: multi-AI conversations are not available"
            if name == "ai_conversation":
                models = None
                raw = arguments.get("models") or ""
                if raw:
                    models = [part.strip() for part in str(raw).split(",") if part.strip()]
                return await self.conversations.run(
                    arguments.get("topic", ""),
                    models=models,
                    rounds=int(arguments.get("rounds") or 1),
                )
            if name == "continue_ai_conversation":
                return await self.conversations.continue_talk(
                    arguments["conversation_id"],
                    instruction=arguments.get("instruction") or "",
                    rounds=int(arguments.get("rounds") or 1),
                )
            if name == "list_ai_conversations":
                items = self.conversations.store.list_all()
                if not items:
                    return "No conversations have been recorded yet."
                return "\n".join(f"{i['id']} · {i['topic']} · {i['turns']} turns · {', '.join(i['models'])}" for i in items)
            return self.conversations.format(arguments["conversation_id"])

        if name.startswith("vault_"):
            if self.vault is None:
                return "ERROR: vault is not available"
            if name == "vault_unlock":
                return self.vault.unlock(arguments.get("passphrase", ""))
            if name == "vault_store":
                return self.vault.put(
                    arguments["name"],
                    arguments.get("secret", ""),
                    kind=arguments.get("kind") or "password",
                    note=arguments.get("note") or "",
                )
            if name == "vault_get":
                return self.vault.get(arguments["name"])
            if name == "vault_list":
                names = self.vault.list_names()
                if not self.vault.unlocked:
                    return "ERROR: vault is locked. Unlock it first."
                return "Vault entries: " + (", ".join(names) if names else "(none)")
            if name == "vault_delete":
                return self.vault.delete(arguments["name"])

        if name in {"pdf_read", "pdf_create", "pdf_merge", "pdf_split", "pdf_fill", "pdf_print"}:
            if self.pdfs is None:
                return "ERROR: PDF tools are not available"
            if name == "pdf_read":
                return self.pdfs.read(arguments["path"])
            if name == "pdf_create":
                return self.pdfs.create(arguments["filename"], arguments.get("text", ""), title=arguments.get("title") or "")
            if name == "pdf_merge":
                inputs = [part.strip() for part in str(arguments["inputs"]).split(",") if part.strip()]
                return self.pdfs.merge(inputs, arguments["output"])
            if name == "pdf_split":
                return self.pdfs.split(arguments["path"], arguments["pages"], arguments["output"])
            if name == "pdf_fill":
                raw = arguments.get("fields_json") or "{}"
                fields = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(fields, dict):
                    return "ERROR: fields_json must be a JSON object"
                return self.pdfs.fill(arguments["path"], fields, arguments["output"])
            return self.pdfs.print_pdf(arguments["path"], printer=arguments.get("printer") or None)

        if name == "list_printers":
            if self.printer is None:
                return "ERROR: printing is not available"
            return self.printer.list_printers()

        if name in {"stamp_signature", "render_cursive_name", "list_signatures"}:
            if self.signatures is None:
                return "ERROR: signature tools are not available"
            if name == "stamp_signature":
                return self.signatures.stamp(
                    arguments["path"],
                    arguments["output"],
                    name=arguments.get("name") or "",
                    image=arguments.get("image") or "",
                    page=int(arguments.get("page") or 1),
                    x=float(arguments.get("x") or 72),
                    y=float(arguments.get("y") or 72),
                    width=float(arguments.get("width") or 180),
                )
            if name == "render_cursive_name":
                path = self.signatures.render_cursive(arguments["name"], arguments.get("filename") or "signature.png")
                return f"Saved cursive signature image: {path.name}"
            saved = self.signatures.list_saved()
            return "Saved signatures: " + (", ".join(saved) if saved else "(none)")

        if name == "generate_image":
            if self.images is None:
                return "ERROR: picture-making is not available"
            return self.images.generate(arguments.get("prompt", ""), arguments.get("filename") or None)

        if name.startswith("flash_") or name == "list_flash_drives":
            if self.drives is None:
                return "ERROR: flash drive tools are not available"
            if name == "list_flash_drives":
                return self.drives.describe()
            if name == "flash_list":
                return self.drives.list_files(arguments["mount"], arguments.get("folder") or ".")
            if name == "flash_read":
                return self.drives.read_file(arguments["mount"], arguments["path"])
            if name == "flash_write":
                return self.drives.write_file(arguments["mount"], arguments["path"], arguments.get("content", ""))

        return f"ERROR: unknown feature tool {name}"
