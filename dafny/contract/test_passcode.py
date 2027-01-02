"""The network passcode: what a phone meets while it is set, unlocking, lockout, change and clear."""

from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urlsplit

import httpx
import pytest
from api import enter, go_home, ok, snapshot
from servers import STATIC, Server, client


@pytest.fixture
def locked(server: Server) -> Iterator[Server]:
	# Setting a passcode also forgets failed attempts.
	ok(server.pc.put("/api/network-passcode", json={"passcode": "2468"}))
	yield server
	ok(server.pc.delete("/api/network-passcode"))
	go_home(server)


@pytest.fixture
def visitor(locked: Server) -> Iterator[httpx.Client]:
	with client(locked.lan_url) as phone:
		yield phone


def test_given_no_passcode_when_status_then_disabled_and_short_one_refused(server: Server) -> None:
	# when
	status = ok(server.pc.get("/api/network-passcode"))
	short = server.pc.put("/api/network-passcode", json={"passcode": "123"})
	# then
	assert status == {"enabled": False, "corrupt_warning": False}
	assert short.status_code == 400
	assert "at least 4" in short.json()["detail"]
	assert ok(server.phone.post("/api/unlock", json={"passcode": "anything"})) == {"ok": True}


def test_given_passcode_when_phone_browses_then_401_unlock_page(visitor: httpx.Client) -> None:
	for path in ("/", "/transfer", "/upload", "/api/settings", "/nothing-here"):
		# when
		answer = visitor.get(path, headers={"Accept": "text/html,*/*"})
		# then
		assert answer.status_code == 401, path
		assert answer.content == (STATIC / "unlock.html").read_bytes()
		assert answer.headers["content-type"].startswith("text/html")
		assert "no-store" in answer.headers["cache-control"]


def test_given_passcode_when_phone_calls_api_then_401_json(visitor: httpx.Client) -> None:
	for method, path in (
		("GET", "/api/transfer/session"),
		("POST", "/api/transfer"),
		("POST", "/api/upload"),
		("GET", "/static/theme.css"),
		("PUT", "/api/settings"),
	):
		answer = visitor.request(method, path)
		assert (answer.status_code, answer.json()) == (401, {"detail": "passcode-required"}), path


def test_given_passcode_when_unlock_page_assets_or_loopback_then_open(locked: Server, visitor: httpx.Client) -> None:
	for path in ("/static/unlock.css", "/static/js/unlock.js", "/favicon.ico"):
		assert visitor.get(path).status_code == 200, path
	assert locked.pc.get("/api/settings").status_code == 200
	assert ok(locked.pc.get("/api/network-passcode"))["enabled"] is True


def test_given_wrong_passcode_when_unlocking_then_401_and_no_cookie(visitor: httpx.Client) -> None:
	answer = visitor.post("/api/unlock", json={"passcode": "0000"})
	assert (answer.status_code, answer.json()) == (401, {"detail": "wrong-passcode"})
	assert "set-cookie" not in answer.headers
	forged = visitor.get("/api/transfer/session", headers={"Cookie": "spacemaker_login=forged"})
	assert forged.status_code == 401


def test_given_right_passcode_when_unlocked_then_cookie_opens_only_the_phone_routes(visitor: httpx.Client) -> None:
	# when
	answer = visitor.post("/api/unlock", json={"passcode": "2468"})
	# then
	assert ok(answer) == {"ok": True}
	cookie = answer.headers["set-cookie"].lower()
	for part in ("spacemaker_login=", "httponly", "samesite=strict", "path=/", "max-age="):
		assert part in cookie
	assert visitor.get("/api/transfer/session").status_code == 200
	assert visitor.get("/api/settings").status_code == 403


def test_given_phone_link_with_token_when_unlocked_then_signed_in(locked: Server, visitor: httpx.Client) -> None:
	# given
	page_url = enter(locked, "transfers")["transfers_session"]["page_url"]
	fragment = urlsplit(page_url).fragment
	assert fragment.startswith("k=")
	# when
	answer = visitor.post("/api/unlock", json={"token": fragment[2:]})
	# then
	assert ok(answer) == {"ok": True}
	assert visitor.get("/api/transfer/session").status_code == 200
	assert ok(locked.pc.get("/api/server-info"))["gallery_url"].endswith(f"/gallery#{fragment}")


def test_given_signed_in_phone_when_passcode_changed_then_signed_out(locked: Server, visitor: httpx.Client) -> None:
	# given
	ok(visitor.post("/api/unlock", json={"passcode": "2468"}))
	# when
	ok(locked.pc.put("/api/network-passcode", json={"passcode": "9753"}))
	# then
	assert visitor.get("/api/transfer/session").status_code == 401
	ok(visitor.post("/api/unlock", json={"passcode": "9753"}))
	assert visitor.get("/api/transfer/session").status_code == 200


def test_given_passcode_when_cleared_then_open_and_link_has_no_token(locked: Server, visitor: httpx.Client) -> None:
	# when
	status = ok(locked.pc.delete("/api/network-passcode"))
	# then
	assert status == {"enabled": False, "corrupt_warning": False}
	assert visitor.get("/api/transfer/session").status_code == 200
	enter(locked, "transfers")
	assert "#" not in snapshot(locked)["transfers_session"]["page_url"]


def test_given_five_wrong_attempts_when_trying_again_then_429_even_if_right(
	locked: Server, visitor: httpx.Client
) -> None:
	# given
	for _ in range(5):
		assert visitor.post("/api/unlock", json={"passcode": "0000"}).status_code == 401
	# when
	answer = visitor.post("/api/unlock", json={"passcode": "2468"})
	# then
	assert answer.status_code == 429
	wait = answer.json()["retry_after_seconds"]
	assert answer.json()["detail"] == "locked-out"
	assert 25 <= wait <= 30
	assert answer.headers["retry-after"] == str(wait)
	assert locked.pc.get("/api/settings").status_code == 200
	ok(locked.pc.put("/api/network-passcode", json={"passcode": "2468"}))
	ok(visitor.post("/api/unlock", json={"passcode": "2468"}))
