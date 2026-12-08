from __future__ import annotations

import pytest

from spacemaker import desktop
from spacemaker.adapters.outbound.host.file_instance_lock import FileInstanceLock


def _boom(*args, **kwargs):  # type: ignore[no-untyped-def]
	raise AssertionError("must not start anything")


def test_given_port_held_by_another_process_when_main_then_exit_1_with_clear_message(monkeypatch, capsys) -> None:
	# given
	probed: list[int] = []
	monkeypatch.setattr(desktop, "_port_in_use", lambda port: probed.append(port) or True)
	monkeypatch.setattr(desktop, "create_app", _boom)
	monkeypatch.setattr(desktop.threading, "Thread", _boom)
	# when
	with pytest.raises(SystemExit) as exit_info:
		desktop.main(["--server-only"])
	# then
	assert exit_info.value.code == 1
	assert probed == [8765]
	assert "SpaceMaker is already running on port 8765" in capsys.readouterr().err


def test_given_custom_port_held_when_main_then_probe_uses_requested_port(monkeypatch, capsys) -> None:
	# given
	probed: list[int] = []
	monkeypatch.setattr(desktop, "_port_in_use", lambda port: probed.append(port) or True)
	monkeypatch.setattr(desktop, "create_app", _boom)
	# when
	with pytest.raises(SystemExit):
		desktop.main(["--server-only", "--port", "9100"])
	# then
	assert probed == [9100]
	assert "port 9100" in capsys.readouterr().err


class _FakeLock:
	def __init__(self, free: bool, events: list[str]) -> None:
		self._free = free
		self._events = events
		self.location = "/fake/instance.lock"

	def try_acquire(self) -> bool:
		self._events.append("lock")
		return self._free


def test_given_lock_held_by_other_instance_when_main_then_exit_1_before_app_created(monkeypatch, capsys) -> None:
	# given
	events: list[str] = []
	monkeypatch.setattr(desktop, "_port_in_use", lambda port: False)
	monkeypatch.setattr(desktop, "_instance_lock", lambda: _FakeLock(False, events))
	monkeypatch.setattr(desktop, "create_app", _boom)
	monkeypatch.setattr(desktop.threading, "Thread", _boom)
	# when
	with pytest.raises(SystemExit) as exit_info:
		desktop.main(["--server-only", "--port", "9200"])
	# then
	assert exit_info.value.code == 1
	assert events == ["lock"]
	assert "SpaceMaker is already running (lock /fake/instance.lock)" in capsys.readouterr().err


def test_given_lock_free_when_main_then_lock_taken_before_server_starts(monkeypatch) -> None:
	# given
	events: list[str] = []

	class _StopThread:
		def __init__(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
			pass

		def start(self) -> None:
			events.append("server")
			raise RuntimeError("stop")

	monkeypatch.setattr(desktop, "_port_in_use", lambda port: False)
	monkeypatch.setattr(desktop, "_instance_lock", lambda: _FakeLock(True, events))
	monkeypatch.setattr(desktop.threading, "Thread", _StopThread)
	# when
	with pytest.raises(RuntimeError):
		desktop.main(["--server-only"])
	# then
	assert events == ["lock", "server"]


def test_given_file_lock_held_when_second_lock_on_same_file_then_acquire_fails(tmp_path) -> None:
	# given
	path = tmp_path / "sub" / "instance.lock"
	first = FileInstanceLock(path)
	second = FileInstanceLock(path)
	# when
	first_ok = first.try_acquire()
	second_ok = second.try_acquire()
	# then
	assert first_ok is True
	assert first.try_acquire() is True
	assert second_ok is False
