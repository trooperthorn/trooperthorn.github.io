from custom_components.demo import ws


def test_non_owner_refused():
    assert not ws.require_owner("guest")


def test_owner_allowed():
    assert ws.require_owner("owner")
