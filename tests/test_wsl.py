"""Unit tests for WinBar WSL2 detector & standby RAM reclaimer."""

from winbar.wsl import get_wsl_and_standby_status, reclaim_memory


def test_wsl_status_schema() -> None:
    status = get_wsl_and_standby_status()
    assert isinstance(status["wsl_running"], bool)
    assert isinstance(status["wsl_processes"], list)
    assert status["wsl_total_bytes"] >= 0
    assert status["system_total_bytes"] > 0
    assert status["system_available_bytes"] >= 0


def test_reclaim_memory_non_destructive() -> None:
    # shutdown_wsl=False only runs GC and working-set trim (safe in tests)
    result = reclaim_memory(shutdown_wsl=False)
    assert result["ok"] is True
    assert result["shutdown_wsl"] is False
    assert result["freed_bytes"] >= 0
    assert len(result["actions"]) >= 1
    assert "status" in result
