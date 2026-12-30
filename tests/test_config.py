"""The company list and the rules files are complete and consistent."""

from market_desk.settings import concepts_for, load_companies, load_concepts


def test_the_company_list():
    companies = load_companies()
    assert len(companies) == 105
    deep = {one.ticker for one in companies if one.layer == "research"}
    assert deep == {"AMT", "CCI", "SBAC", "EQIX", "DLR"}
    assert {one.exchange for one in companies} == {"NYSE", "Nasdaq"}


def test_every_rule_has_tags_and_a_kind():
    for rule in load_concepts().values():
        assert rule["kind"] in ("flow", "instant") and rule["tags"]


def test_a_tag_with_another_meaning_is_not_used_for_that_company():
    """Honeywell tags its segment profit as operating income. Found by reading its release."""
    rules = load_concepts()
    assert concepts_for("HON", rules)["operating_income"]["tags"] == []
    assert concepts_for("AMT", rules)["operating_income"]["tags"] == ["OperatingIncomeLoss"]
