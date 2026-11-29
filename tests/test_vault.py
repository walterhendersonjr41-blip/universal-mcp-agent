from universal_mcp_agent.vault import Vault


def test_vault_encrypts_secrets_and_needs_the_passphrase(tmp_path):
    path = tmp_path / "vault.enc"
    vault = Vault(path)
    assert "unlocked" in vault.unlock("correct-horse").lower()
    assert "Stored" in vault.put("gmail", "super-secret-password", kind="password")
    raw = path.read_text(encoding="utf-8")
    assert "super-secret-password" not in raw
    assert vault.get("gmail") == "super-secret-password"
    assert "gmail" in vault.list_names()
    vault.lock()
    assert vault.get("gmail").startswith("ERROR")
    other = Vault(path)
    assert "wrong" in other.unlock("incorrect-pass").lower()
    assert other.unlocked is False
    assert "unlocked" in other.unlock("correct-horse").lower()
    assert other.get("gmail") == "super-secret-password"
