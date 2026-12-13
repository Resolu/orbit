"""Unit tests of the per-activation identity token registry (prompt 11-01,
DEC-P08, PERM-004, SDK-002)."""

from __future__ import annotations

import pytest

from orbit.core.security.identity import IdentityClaim, IdentityTokenRegistry

pytestmark = pytest.mark.unit


def test_issue_binds_plugin_and_instance() -> None:
    registry = IdentityTokenRegistry()
    claim = registry.issue("plugin-a", "instance-1")
    assert claim.plugin_id == "plugin-a"
    assert claim.instance_id == "instance-1"
    assert claim.token
    assert registry.current("plugin-a") == claim
    assert registry.verify(claim.token, plugin_id="plugin-a", instance_id="instance-1") == claim


def test_issue_generates_instance_when_omitted() -> None:
    registry = IdentityTokenRegistry()
    first = registry.issue("plugin-a")
    second = registry.issue("plugin-a")
    assert first.instance_id != second.instance_id
    assert first.token != second.token


def test_reissue_invalidates_the_previous_token() -> None:
    registry = IdentityTokenRegistry()
    old = registry.issue("plugin-a", "instance-1")
    new = registry.issue("plugin-a", "instance-2")
    assert registry.verify(old.token) is None
    assert registry.verify(new.token, plugin_id="plugin-a") == new


def test_foreign_plugin_token_is_refused() -> None:
    registry = IdentityTokenRegistry()
    claim = registry.issue("plugin-a", "instance-1")
    assert registry.verify(claim.token, plugin_id="plugin-b") is None
    assert registry.verify(claim.token, instance_id="instance-2") is None


def test_revoke_at_destroy_invalidates_the_token() -> None:
    registry = IdentityTokenRegistry()
    claim = registry.issue("plugin-a", "instance-1")
    assert registry.revoke("plugin-a", instance_id="instance-1") is True
    assert registry.verify(claim.token) is None
    assert registry.current("plugin-a") is None
    assert registry.revoke("plugin-a") is False


def test_late_revoke_of_an_old_activation_keeps_the_new_claim() -> None:
    registry = IdentityTokenRegistry()
    registry.issue("plugin-a", "instance-1")
    new = registry.issue("plugin-a", "instance-2")
    assert registry.revoke("plugin-a", instance_id="instance-1") is False
    assert registry.verify(new.token, instance_id="instance-2") == new


def test_empty_token_and_unknown_plugin_are_refused() -> None:
    registry = IdentityTokenRegistry()
    assert registry.verify(None) is None
    assert registry.verify("") is None
    assert registry.verify("unknown") is None


def test_claim_repr_never_reveals_the_token() -> None:
    claim = IdentityClaim(plugin_id="plugin-a", instance_id="instance-1", token="super-secret")
    assert "super-secret" not in repr(claim)
    assert "REDACTED" in repr(claim)


def test_issue_requires_a_plugin_id() -> None:
    with pytest.raises(ValueError):
        IdentityTokenRegistry().issue("")


def test_plugin_identity_repr_hides_the_token() -> None:
    from pathlib import Path

    from orbit.core.runtime.model import PluginIdentity

    identity = PluginIdentity(
        plugin_id="plugin-a",
        instance_id="instance-1",
        token="identity-token-sentinel",
        session="session-1",
        plugin_dir=Path("."),
    )
    assert "identity-token-sentinel" not in repr(identity)
    assert identity.core_token == "identity-token-sentinel"
