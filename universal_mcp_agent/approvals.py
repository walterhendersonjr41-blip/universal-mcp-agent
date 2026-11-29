"""Approval gate. Matched actions wait for the owner, including AI-issued commands."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


@dataclass
class PolicyRule:
    id: str
    description: str = ""
    tool_name_regex: str | None = None
    argument_regex: str | None = None

    def matches(self, tool_name: str, arguments: dict[str, Any] | None) -> bool:
        name_hit = False
        if self.tool_name_regex:
            name_hit = re.search(self.tool_name_regex, tool_name) is not None
        arg_hit = False
        if self.argument_regex and arguments:
            blob = json.dumps(arguments, default=str)
            # Also check argument keys and string values one by one.
            arg_hit = re.search(self.argument_regex, blob) is not None
        if self.tool_name_regex and self.argument_regex:
            # Either the tool name or a telling argument is enough.
            return name_hit or arg_hit
        if self.tool_name_regex:
            return name_hit
        if self.argument_regex:
            return arg_hit
        return False


@dataclass
class Approval:
    id: str
    rule_id: str
    tool_name: str
    arguments: dict[str, Any]
    source: str
    job_id: str
    tool_call_id: str
    status: str = "pending"  # pending | approved | denied
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    resolved_at: str | None = None
    note: str = ""


class ApprovalGate:
    def __init__(self, policy_path: Path, store_path: Path, on_create=None) -> None:
        self.policy_path = policy_path
        self.store_path = store_path
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        self.rules = load_policy(policy_path)
        self._items: dict[str, Approval] = {}
        self.on_create = on_create
        self._load()

    def _load(self) -> None:
        if not self.store_path.exists():
            return
        try:
            raw = json.loads(self.store_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return
        for row in raw:
            item = Approval(**row)
            self._items[item.id] = item

    def _save(self) -> None:
        payload = [asdict(item) for item in self._items.values()]
        self.store_path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")

    def required_rule(self, tool_name: str, arguments: dict[str, Any] | None) -> PolicyRule | None:
        for rule in self.rules:
            if rule.matches(tool_name, arguments or {}):
                return rule
        return None

    def create(
        self,
        *,
        rule_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        source: str,
        job_id: str,
        tool_call_id: str,
    ) -> Approval:
        item = Approval(
            id=str(uuid.uuid4()),
            rule_id=rule_id,
            tool_name=tool_name,
            arguments=arguments,
            source=source,
            job_id=job_id,
            tool_call_id=tool_call_id,
        )
        self._items[item.id] = item
        self._save()
        if self.on_create is not None:
            try:
                self.on_create(item)
            except Exception:
                # A failed notice must not block the approval itself.
                pass
        return item

    def get(self, approval_id: str) -> Approval | None:
        return self._items.get(approval_id)

    def pending(self) -> list[Approval]:
        return [item for item in self._items.values() if item.status == "pending"]

    def list_all(self) -> list[Approval]:
        return list(self._items.values())

    def resolve(self, approval_id: str, status: str, note: str = "") -> Approval:
        if status not in {"approved", "denied"}:
            raise ValueError("status must be approved or denied")
        item = self._items.get(approval_id)
        if item is None:
            raise KeyError(approval_id)
        if item.status != "pending":
            raise ValueError(f"approval {approval_id} is already {item.status}")
        item.status = status
        item.note = note
        item.resolved_at = datetime.now(timezone.utc).isoformat()
        self._save()
        return item


def load_policy(path: Path) -> list[PolicyRule]:
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rules = []
    for row in data.get("require_approval", []):
        rules.append(
            PolicyRule(
                id=str(row["id"]),
                description=str(row.get("description", "")),
                tool_name_regex=row.get("tool_name_regex"),
                argument_regex=row.get("argument_regex"),
            )
        )
    return rules
