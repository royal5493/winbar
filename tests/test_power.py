"""Unit tests for WinBar Focus / Battery power manager."""

from pathlib import Path
from unittest.mock import patch

from winbar.power import GUID_BALANCED, GUID_HIGH_PERF, GUID_POWER_SAVER, PowerManager, PowerScheme


def test_power_manager_toggle_and_restore(tmp_path: Path) -> None:
    state_file = tmp_path / "power_state.json"
    mgr = PowerManager(state_file=state_file)

    fake_schemes = [
        PowerScheme(guid=GUID_BALANCED, name="Balanced", active=True),
        PowerScheme(guid=GUID_HIGH_PERF, name="High performance", active=False),
        PowerScheme(guid=GUID_POWER_SAVER, name="Power saver", active=False),
    ]
    active_guid = {"value": GUID_BALANCED}

    def fake_get_active() -> PowerScheme:
        for s in fake_schemes:
            if s.guid == active_guid["value"]:
                return PowerScheme(guid=s.guid, name=s.name, active=True)
        return fake_schemes[0]

    def fake_set_scheme(guid: str) -> bool:
        active_guid["value"] = guid
        return True

    with (
        patch.object(mgr, "list_schemes", return_value=fake_schemes),
        patch.object(mgr, "get_active_scheme", side_effect=fake_get_active),
        patch.object(mgr, "set_scheme", side_effect=fake_set_scheme),
    ):
        # Switch to Focus Mode (High Performance)
        res_focus = mgr.toggle_mode("focus")
        assert res_focus["ok"] is True
        assert res_focus["mode"] == "focus"
        assert active_guid["value"] == GUID_HIGH_PERF

        # Toggle Focus Mode off -> restores previous Balanced scheme
        res_off = mgr.toggle_mode("focus")
        assert res_off["ok"] is True
        assert res_off["mode"] == "normal"
        assert active_guid["value"] == GUID_BALANCED

        # Switch to Battery Mode (Power Saver)
        res_batt = mgr.toggle_mode("battery")
        assert res_batt["ok"] is True
        assert res_batt["mode"] == "battery"
        assert active_guid["value"] == GUID_POWER_SAVER

        # Explicitly restore normal
        res_norm = mgr.toggle_mode("normal")
        assert res_norm["ok"] is True
        assert res_norm["mode"] == "normal"
        assert active_guid["value"] == GUID_BALANCED
