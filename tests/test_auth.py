from pathlib import Path

from universal_mcp_agent.auth import AuthStore


def test_only_two_controllers_are_active(tmp_path: Path):
    store = AuthStore(
        keys=["key-one", "key-two", "key-three"],
        revoked_path=tmp_path / "revoked.json",
        max_controllers=2,
    )
    assert store.active_keys() == ["key-one", "key-two"]
    assert store.authenticate("key-one") == "controller-1"
    assert store.authenticate("key-two") == "controller-2"
    assert store.authenticate("key-three") is None
    assert store.status()["ignored_extras"] == 1


def test_revoked_key_is_rejected(tmp_path: Path):
    store = AuthStore(
        keys=["key-one", "key-two"],
        revoked_path=tmp_path / "revoked.json",
    )
    store.revoke("key-one")
    assert store.authenticate("key-one") is None
    assert store.authenticate("key-two") == "controller-1"
    # After a revoke, the next unused configured key does not auto-fill in this core
    # unless it was already in the first two. That is documented by active_keys.
    assert store.active_keys() == ["key-two"]


def test_missing_or_wrong_key_is_rejected(tmp_path: Path):
    store = AuthStore(keys=["good"], revoked_path=tmp_path / "revoked.json")
    assert store.authenticate(None) is None
    assert store.authenticate("") is None
    assert store.authenticate("nope") is None
