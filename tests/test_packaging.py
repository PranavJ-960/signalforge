"""Server teardown must release the entire owned process tree on Windows."""

import subprocess
from unittest.mock import Mock

import pytest

from scripts import smoke_test


def test_windows_redirector_cleanup_targets_only_the_owned_pid(monkeypatch):
    process = Mock(pid=12345)
    process.poll.return_value = None
    run = Mock()
    monkeypatch.setattr(smoke_test.subprocess, "run", run)
    # The constant is Windows-only; provide it when checking from Linux CI.
    monkeypatch.setattr(smoke_test.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    smoke_test.stop_server(process, platform="nt")
    assert run.call_args.args[0] == ["taskkill", "/PID", "12345", "/T", "/F"]
    assert run.call_args.kwargs["check"] is True
    process.wait.assert_called_once_with(timeout=5)
    process.terminate.assert_not_called()


def test_cleanup_failure_is_not_hidden(monkeypatch):
    process = Mock(pid=12345)
    process.poll.return_value = None
    monkeypatch.setattr(smoke_test.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(smoke_test.subprocess, "run", Mock(side_effect=subprocess.CalledProcessError(1, "taskkill")))
    with pytest.raises(subprocess.CalledProcessError):
        smoke_test.stop_server(process, platform="nt")


def test_exited_process_is_not_killed_again():
    process = Mock()
    process.poll.return_value = 0
    smoke_test.stop_server(process)
    process.terminate.assert_not_called()
    process.kill.assert_not_called()


def test_posix_server_escalates_only_after_grace_period():
    process = Mock()
    process.poll.return_value = None
    process.wait.side_effect = [subprocess.TimeoutExpired("owned server", 5), 0]
    smoke_test.stop_server(process, platform="posix")
    process.terminate.assert_called_once()
    process.kill.assert_called_once()
    assert process.wait.call_count == 2
