"""Tests for the Concept2 Logbook diagnostics download."""

import json
from typing import Any
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant

from custom_components.concept2.api import Concept2ConnectionError
from custom_components.concept2.diagnostics import async_get_config_entry_diagnostics

REQUEST_PATH = "custom_components.concept2.api.Concept2ApiClient._request"
RESULT_PATH = "custom_components.concept2.api.Concept2ApiClient.async_get_recent_rower_results"

TOKEN = "existing-token"


def _leaf_values(value: Any) -> list[Any]:
    """Every scalar value in a nested dict or list."""
    if isinstance(value, dict):
        return [leaf for item in value.values() for leaf in _leaf_values(item)]
    if isinstance(value, (list, tuple)):
        return [leaf for item in value for leaf in _leaf_values(item)]
    return [value]


PAYLOAD = {
    "data": [
        {
            "id": 111,
            "user_id": 12345,
            "type": "rower",
            "date": "2026-09-15T08:00:00",
            "distance": 6000,
            "time": 13500,
            "comments": "felt strong; door code 4242",
            "calories_total": 450,
            "stroke_count": 900,
            "stroke_rate": 24,
            "drag_factor": 128,
            "workout": {
                "splits": [
                    {
                        "time": 2400,
                        "distance": 867,
                        "heart_rate": {"average": 151, "ending": 173},
                    }
                ]
            },
        }
    ]
}


async def test_diagnostics_has_state_and_raw_response_without_the_token(
    hass: HomeAssistant, mock_config_entry
) -> None:
    """The payload has coordinator state and the raw response, and no token or personal data."""
    mock_config_entry.add_to_hass(hass)
    with patch(REQUEST_PATH, AsyncMock(return_value=PAYLOAD)):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    coordinator = diagnostics["coordinator"]
    assert coordinator["last_update_success"] is True
    assert coordinator["consecutive_failures"] == 0
    assert coordinator["data"]["latest"]["distance_meters"] == 6000
    assert coordinator["data"]["latest"]["heart_rate_avg"] == "**REDACTED**"
    assert coordinator["data"]["latest"]["heart_rate_ending"] == "**REDACTED**"

    raw_result = diagnostics["last_raw_response"]["data"][0]
    assert raw_result["distance"] == 6000
    assert raw_result["type"] == "rower"

    dumped = json.dumps(diagnostics, default=str)
    assert TOKEN not in dumped
    assert "door code" not in dumped
    # Check whole values, not substrings: the entry's random id and its timestamps can
    # contain these digits by chance, which made a substring check fail now and then.
    leaves = set(_leaf_values(diagnostics))
    for personal in (12345, 151, 173):
        assert personal not in leaves
        assert str(personal) not in leaves
    assert diagnostics["last_raw_response"]["data"][0]["workout"]["splits"][0]["distance"] == 867
    assert diagnostics["entry"]["data"]["access_token"] == "**REDACTED**"


async def test_diagnostics_reports_failures(hass: HomeAssistant, mock_config_entry) -> None:
    """After a failed poll the payload shows the failure, keeps the last response, and hides the token."""
    mock_config_entry.add_to_hass(hass)
    with patch(REQUEST_PATH, AsyncMock(return_value=PAYLOAD)):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    coordinator = mock_config_entry.runtime_data
    with patch(RESULT_PATH, AsyncMock(side_effect=Concept2ConnectionError("boom"))):
        await coordinator.async_refresh()

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert diagnostics["coordinator"]["last_update_success"] is False
    assert diagnostics["coordinator"]["consecutive_failures"] == 1
    assert "boom" in diagnostics["coordinator"]["last_exception"]
    assert diagnostics["last_raw_response"]["data"][0]["distance"] == 6000
    assert TOKEN not in json.dumps(diagnostics, default=str)


async def test_diagnostics_before_any_response(hass: HomeAssistant, mock_config_entry) -> None:
    """With no response yet the raw response is None."""
    mock_config_entry.add_to_hass(hass)
    with patch(RESULT_PATH, AsyncMock(return_value=[])):
        assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert diagnostics["last_raw_response"] is None
    assert diagnostics["coordinator"]["data"]["latest"] is None
