"""Shop-network sign-in failures cannot lock the main computer, and every
network sale carries a real checkout identity.

Field test (v2.5.1): five wrong passwords a minute from any device on the shop
Wi-Fi kept the owner locked out of the main computer, because failed network
sign-ins shared the main computer's lock. A network sale with no checkout
identity passed the check as the text "None".
"""
import pytest

from core.lan_client import LanClient, ShopAuthorizationError, ShopOperationError
from tests.test_lan_service import lan_shop, _sale  # noqa: F401  (fixture)


def _wrong_network_sign_ins(lan_shop, count=5):  # noqa: F811
    for attempt in range(count):
        client = LanClient(lan_shop["url"], str(lan_shop["cert"]), f"Probe-{attempt}")
        try:
            assert client.login("admin", "wrong-password") is None
        except ShopAuthorizationError:
            pass


def test_network_guessing_does_not_lock_main_computer(lan_shop):  # noqa: F811
    from core.auth_service import login_user
    _wrong_network_sign_ins(lan_shop)
    # The network lock still holds, so guessing stays as slow as before ...
    with pytest.raises(ShopAuthorizationError):
        LanClient(lan_shop["url"], str(lan_shop["cert"]), "Counter-A").login("admin", "secret123")
    # ... but the owner can still sign in at the main computer.
    assert login_user("admin", "secret123") is not None


def test_main_computer_lock_still_applies_locally(lan_shop):  # noqa: F811
    from core.auth_service import login_user
    for _ in range(5):
        assert login_user("admin", "wrong-password") is None
    with pytest.raises(PermissionError):
        login_user("admin", "secret123")


def test_owner_recovery_clears_network_lock(lan_shop):  # noqa: F811
    from core.auth_service import enroll_owner_recovery, recover_owner_access
    ok, code = enroll_owner_recovery("admin", "secret123")
    assert ok, code
    _wrong_network_sign_ins(lan_shop)
    assert recover_owner_access("admin", code, "New-pass-123")[0]
    assert LanClient(lan_shop["url"], str(lan_shop["cert"]), "Counter-A").login("admin", "New-pass-123")


@pytest.mark.parametrize("token", [None, "", "has space", 12345])
def test_network_sale_needs_a_checkout_identity(lan_shop, token):  # noqa: F811
    client = lan_shop["connect"]()
    request = _sale(lan_shop["admin"], token)
    with pytest.raises(ShopOperationError):
        client.call("POSModel", "process_checkout", request, request_id=f"no-token-{type(token).__name__}")
    with lan_shop["db"].get_db() as (_conn, cur):
        cur.execute("SELECT COUNT(*) FROM Purchase")
        assert cur.fetchone()[0] == 0


def test_manager_approval_guesses_from_network_do_not_lock_main_computer(lan_shop):  # noqa: F811
    """Code review: discount approvals check the manager's password too. From a
    counter they must count against the network lock, not the main computer's."""
    from core.auth_service import login_user
    client = lan_shop["connect"]("Counter-B", "till", "counterpass")
    for _ in range(5):
        manager_id, _reason = client.call("ManagerAuthModel", "verify", "admin", "wrong-password")
        assert manager_id is None
    # A counter cannot ask for the main computer's lock instead.
    manager_id, _reason = client.call("ManagerAuthModel", "verify", "admin", "secret123", auth_origin="local")
    assert manager_id is None  # the network lock now holds
    assert login_user("admin", "secret123") is not None


def test_network_counter_cannot_claim_main_computer_name(lan_shop):  # noqa: F811
    """Security review: a counter naming itself "local" reached the main
    computer's drawer. That name now belongs to the main computer only."""
    from core.lan_config import validate_connection
    for name in ("local", "LOCAL"):
        with pytest.raises((ShopOperationError, ShopAuthorizationError, ValueError)):
            LanClient(lan_shop["url"], str(lan_shop["cert"]), name).login("till", "counterpass")
        with pytest.raises(ValueError):
            validate_connection(lan_shop["url"], str(lan_shop["cert"]), name)
    assert LanClient(lan_shop["url"], str(lan_shop["cert"]), "Counter-9").login("till", "counterpass")
