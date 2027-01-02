"""The state that the UI reads: its shape after start, and the pushes on `/ws`."""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from api import Json, enter, go_home, ok, put_settings, snapshot
from servers import Server
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import ClientConnection, connect


IDLE = {"phase": "idle", "progress": {"completed": 0, "total": 0, "percent": 0}}


def test_given_fresh_server_when_snapshot_then_types_and_values_the_ui_reads(server: Server) -> None:
	# when
	state = snapshot(server)
	# then
	expected: Json = {
		"library_root": str(server.pictures / "SpaceMakerLibrary"),
		"active_module": "home",
		"ui_mode": "easy",
		"connection_method": "wifi",
		"transfer_mode": "copy",
		"device_id": "",
		"device_label": "",
		"source_folders": [],
		"transfer_folders": [],
		"transfer_extra_paths": [],
		"extract_extra_paths": [],
		"extract": IDLE,
		"convert": IDLE,
		"usb_transfer": IDLE,
		"last_error": "",
		"extract_stopping": False,
		"extract_controls": {"start": True, "pause": False, "resume": False, "stop": False},
		"image_import_issues": {"errors": 0, "invalid": 0},
		"wifi_upload": {"active": False, "upload_url": "", "qr_url": ""},
		"transfers_session": {"active": False, "page_url": "", "qr_url": "", "item_count": 0, "items": []},
		"transfer_upload_policy": "anyone_with_qr",
		"documents_receive_root": str(server.documents / "SpaceMaker"),
		"documents_receive_root_display": "~/Documents/SpaceMaker/",
		"library_root_display": "~/Pictures/SpaceMakerLibrary/",
		"usb_transfer_actions": {"start": False, "pause": False, "resume": False, "stop": False},
		"usb_transfer_iphone_limit": False,
		"usb_transfer_show_open_folder": False,
		"usb_transfer_destination": str(server.documents / "SpaceMaker"),
		"usb_transfer_destination_custom": False,
		"usb_transfer_available_folders": None,
	}
	# The idle start button of usb_transfer_actions is off because nothing is selected.
	for key, value in expected.items():
		assert state[key] == value, key
	assert state["transfer_save"] == {
		"folder": str(server.documents / "SpaceMaker"),
		"auto_download": True,
		"waiting": [],
		"items": {},
	}
	assert (state["compress_media"]["enabled"], state["compress_media"]["control_enabled"]) == (False, False)
	assert state["usb_transfer_browse"]["picker_available"] is False
	assert state["usb_transfer_browse"]["available_folders"] is None
	assert isinstance(state["usb_transfer_browse"]["hint"], str)
	assert {"originals", "processed"} <= set(state["library_counts"])
	assert all(isinstance(count, int) for count in state["library_counts"].values())
	assert state["convert_controls"]["stop"] is False
	assert isinstance(state["can_start_convert"], bool)
	assert {"enabled", "percent", "phase", "status_text"} <= set(state["visualize"])
	assert isinstance(state["managed_tools"], dict)
	assert isinstance(state["missing_tools"], list)
	assert isinstance(state["tools_setup_pending"], bool)
	assert isinstance(state["video_friendly_export_available"], bool)
	for key in ("ui_shell_version", "app_version", "app_author", "app_contact"):
		assert isinstance(state[key], str), key
		assert state[key], key


def test_given_defaults_and_counts_when_asked_then_folders(server: Server) -> None:
	assert ok(server.pc.get("/api/defaults")) == {
		"default_library_root": str(server.pictures / "SpaceMakerLibrary"),
		"pictures_directory": str(server.pictures),
		"documents_receive_root": str(server.documents / "SpaceMaker"),
	}
	counts = ok(server.pc.get("/api/library/counts"))
	assert counts["originals"] == counts["processed"] == 0


@pytest.fixture
def socket(server: Server) -> Iterator[ClientConnection]:
	go_home(server)
	with connect(f"ws://127.0.0.1:{server.port}/ws", proxy=None, open_timeout=5) as connection:
		yield connection
	go_home(server)


def _next_state(socket: ClientConnection, wanted: str = "", value: object = None) -> Json:
	"""The first pushed state, or the first in which ``wanted`` has ``value``."""
	while True:
		message = json.loads(socket.recv(timeout=5))
		if message["type"] == "state" and (not wanted or message["state"][wanted] == value):
			return message["state"]


def test_given_ws_when_connected_then_current_state_at_once(server: Server, socket: ClientConnection) -> None:
	# when
	state = _next_state(socket)
	# then
	assert state == snapshot(server)


def test_given_ws_when_things_change_then_pushed(server: Server, socket: ClientConnection) -> None:
	# given
	_next_state(socket)
	# when
	enter(server, "transfers")
	# then
	assert _next_state(socket, "active_module", "transfers")["transfers_session"]["active"] is True
	# when
	ok(server.phone.post(f"/api/transfer?t={_token(server)}", files=[("files", ("a.txt", b"a"))]))
	# then
	while _next_state(socket)["transfers_session"]["item_count"] != 1:
		pass
	# when
	put_settings(server, ui_mode="advanced")
	# then
	_next_state(socket, "ui_mode", "advanced")


def _token(server: Server) -> str:
	return snapshot(server)["transfers_session"]["page_url"].split("t=")[1]


def test_given_ws_when_phone_connects_then_refused(server: Server) -> None:
	# when
	address = server.lan_url.replace("http://", "ws://") + "/ws"
	# then
	with pytest.raises((InvalidStatus, ConnectionClosed)):
		with connect(address, proxy=None, open_timeout=5) as connection:
			connection.recv(timeout=5)
