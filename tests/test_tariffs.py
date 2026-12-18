from datetime import date, datetime, timezone
from unittest.mock import patch

import pytest

import data
import main
from consumption import process_consumption_data
from tariffs import active_cosy, daily_rates, fixed_candidate

NOW = datetime(2026, 1, 5, 12, tzinfo=timezone.utc)
CREDS = ("key", "meter", "serial")
PRODUCT = dict(brand="OCTOPUS_ENERGY", direction="IMPORT", is_variable=False,
               is_business=False, is_prepay=False, is_restricted=False, is_tracker=False, term=12)


def account(*codes):
    agreements = [
        dict(tariff_code=code, valid_from="2025-01-01T00:00:00Z", valid_to=None)
        for code in codes
    ]
    return {"properties": [{"electricity_meter_points": [
        dict(mpan="other", is_export=False, agreements=agreements),
        dict(mpan="meter", is_export=True, agreements=agreements),
        dict(mpan="meter", is_export=False, agreements=agreements),
    ]}]}


def band(start, end, rate):
    return dict(valid_from=start, valid_to=end, value_inc_vat=rate, payment_method=None)


def detail(code):
    tariff = dict(code=f"E-1R-{code}-B", standing_charge_inc_vat=48.5,
                  exit_fees_inc_vat=5000, standard_unit_rate_inc_vat=99)
    return dict(display_name=code, term=12, single_register_electricity_tariffs={
        "_B": {"direct_debit_monthly": tariff}
    })


def test_active_agreement_uses_matching_import_and_exclusive_end():
    payload = account("E-1R-OLD-B", "E-1R-COSY-TEST-B")
    agreements = payload["properties"][0]["electricity_meter_points"][2]["agreements"]
    agreements[0]["valid_to"] = NOW.isoformat()
    assert active_cosy(payload, "meter", NOW) == ("COSY-TEST", "B")


@pytest.mark.parametrize("codes", [(), ("E-1R-GO-B",), ("E-1R-COSY-A-B", "E-1R-COSY-B-B")])
def test_missing_unsupported_or_ambiguous_agreement(codes):
    with pytest.raises(ValueError):
        active_cosy(account(*codes), "meter", NOW)


@pytest.mark.parametrize("change", [
    {"is_variable": True}, {"is_business": True}, {"is_restricted": True},
    {"is_prepay": True}, {"direction": "EXPORT"}, {"brand": "OTHER"}, {"is_tracker": True},
])
def test_ineligible_products(change):
    assert not fixed_candidate(PRODUCT | change)


@pytest.mark.parametrize("day", [date(2026, 3, 29), date(2026, 10, 25)])
def test_clock_change_snapshot(day):
    assert daily_rates([band("2026-01-01T00:00:00Z", None, 24)], day) == (24,) * 48


def test_schedule_rejects_gaps():
    with pytest.raises(ValueError, match="gaps"):
        daily_rates([band("2026-01-05T01:00:00Z", None, 20)], NOW.date())


def test_discovery_and_replay(monkeypatch, api_response, reading, capsys):
    monkeypatch.setenv("OCTOPUS_ACCOUNT_NUMBER", "A-TEST")
    start = "2026-01-05T00:00:00Z"
    morning = "2026-01-05T04:00:00Z"
    evening = "2026-01-05T16:00:00Z"
    pages = [
        account("E-1R-COSY-TEST-B"), detail("COSY-TEST"),
        {"results": [band(start, morning, 30), band(morning, evening, 12),
                     band(evening, None, 44)]},
        {"results": [dict(PRODUCT, code="FIX")], "next": "https://api.octopus.energy/page2"},
        {"results": [dict(PRODUCT, code="SMART"), dict(PRODUCT, code="BAD")]},
        detail("FIX"), {"results": [band(start, None, 25)]},
        detail("SMART"), {"results": [band(start, morning, 11), band(morning, None, 32)]},
        {},
    ]
    with patch.object(data.requests, "get", side_effect=[api_response(p) for p in pages]) as get:
        result = data.discover_tariffs(CREDS, now=NOW)
    assert get.call_args_list[0].kwargs["auth"] == ("key", "")
    assert all(call.kwargs["auth"] is None for call in get.call_args_list[1:])
    assert result.failures == ("BAD",)
    assert [offer.code for offer in result.offers] == ["E-1R-FIX-B"]
    assert result.offers[0].standing_pence == 48.5
    rows = process_consumption_data([reading("2025-07-01T03:00:00Z")], cosy=result.cosy)
    assert rows["cost_cosy"].iloc[0] == pytest.approx(0.12, abs=1e-7)
    main.print_tariffs(result)
    output = capsys.readouterr().out
    assert "£50.00" in output and "Failed lookups: BAD" in output


def test_no_account_number_never_falls_back(monkeypatch):
    monkeypatch.delenv("OCTOPUS_ACCOUNT_NUMBER", raising=False)
    with pytest.raises(ValueError, match="OCTOPUS_ACCOUNT_NUMBER"):
        data.discover_tariffs(CREDS)


def test_listing_skips_consumption():
    with (
        patch.object(main, "load_credentials", return_value=CREDS),
        patch.object(main, "discover_tariffs") as discover,
        patch.object(main, "print_tariffs") as show,
        patch.object(main, "get_consumption") as fetch,
    ):
        main.main(["--list-tariffs"])
    discover.assert_called_once_with(CREDS, include_offers=True)
    show.assert_called_once_with(discover.return_value)
    fetch.assert_not_called()
