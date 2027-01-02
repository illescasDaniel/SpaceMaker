"""What a device on the LAN may reach, the security headers, and that the unchanged UI is served."""

from __future__ import annotations

import pytest
from api import ok, snapshot
from servers import STATIC, Server


REFUSED = [
	("GET", "/api/settings"),
	("PUT", "/api/settings"),
	("GET", "/api/server-info"),
	("GET", "/api/defaults"),
	("GET", "/api/gallery/qr.svg"),
	("GET", "/api/devices?connection_method=adb"),
	("GET", "/api/library/counts"),
	("GET", "/api/legal/privacy"),
	("GET", "/api/network-passcode"),
	("PUT", "/api/network-passcode"),
	("DELETE", "/api/network-passcode"),
	("GET", "/api/extract/upload-qr.svg"),
	("GET", "/api/transfer/qr.svg"),
	("GET", "/json/version"),
	("GET", "/docs"),
	("GET", "/nothing-here"),
	("POST", "/upload"),
	("PUT", "/api/transfer"),
	("GET", "/static/../api/settings"),
	*(
		("POST", f"/api/{path}")
		for path in (
			"module/enter",
			"module/home",
			"preferences/clear",
			"easy/bootstrap",
			"extract/start",
			"extract/pause",
			"extract/resume",
			"extract/stop",
			"extract/extras",
			"usb-transfer/start",
			"usb-transfer/stop",
			"usb-transfer/extras",
			"usb-transfer/open-folder",
			"documents/open-folder",
			"library/open-folder",
			"library/reset",
			"transfer/add",
			"transfer/add-text",
			"transfer/save",
			"transfer/save-all",
			"transfer/save-waiting",
			"transfer/cancel-save",
			"transfer/upload-policy",
			"transfer/retry",
			"transfer/remove",
			"transfer/open-folder",
			"transfer/open-file",
		)
	),
	("PUT", "/api/transfer/save-settings"),
	("DELETE", "/api/extract/extras"),
	("DELETE", "/api/usb-transfer/extras"),
]

ALLOWED = [
	("GET", "/upload"),
	("GET", "/upload/ended"),
	("GET", "/transfer"),
	("GET", "/favicon.ico"),
	("GET", "/static/theme.css"),
	("GET", "/static/js/auth-guard.js"),
	("GET", "/api/upload/session?t=x"),
	("GET", "/api/transfer/session?t=x"),
]


@pytest.mark.parametrize(("method", "path"), REFUSED)
def test_given_phone_when_control_route_then_403_desktop_only(server: Server, method: str, path: str) -> None:
	# when
	answer = server.phone.request(method, path, json={} if method in {"POST", "PUT"} else None)
	# then
	assert (answer.status_code, answer.json()) == (403, {"detail": "desktop-only"})


def test_given_phone_spoofing_localhost_when_control_route_then_403(server: Server) -> None:
	# when
	headers = {"Host": f"localhost:{server.port}", "X-Forwarded-For": "127.0.0.1", "Origin": server.loopback_url}
	answer = server.phone.get("/api/settings", headers=headers)
	# then
	assert answer.status_code == 403


@pytest.mark.parametrize(("method", "path"), ALLOWED)
def test_given_phone_when_listed_route_then_reached(server: Server, method: str, path: str) -> None:
	# when
	answer = server.phone.request(method, path)
	# then
	assert answer.status_code == 200, answer.text


def test_given_phone_when_head_of_listed_page_then_not_refused(server: Server) -> None:
	# when: HEAD counts as GET in the policy; the route itself may not offer it
	answer = server.phone.head("/favicon.ico")
	# then
	assert answer.status_code in (200, 405)


def test_given_phone_when_listed_post_with_dead_token_then_route_answers_session_ended(server: Server) -> None:
	# when
	upload = server.phone.post("/api/upload?t=x", files=[("files", ("a.jpg", b"a"))])
	transfer = server.phone.post("/api/transfer?t=x", files=[("files", ("a.jpg", b"a"))])
	text = server.phone.post("/api/transfer/text?t=x", json={"text": "a"})
	# then
	assert upload.json() == {"detail": "upload session ended"}
	assert transfer.json() == text.json() == {"detail": "transfer session ended"}
	assert (upload.status_code, transfer.status_code, text.status_code) == (403, 403, 403)


def test_given_loopback_when_root_then_app_with_current_shell_version(server: Server) -> None:
	# given
	version = snapshot(server)["ui_shell_version"]
	# when
	answer = server.pc.get("/")
	# then
	assert answer.status_code == 200
	assert f'SPACEMAKER_UI_SHELL_VERSION = "{version}"' in answer.text
	assert f"/static/js/main.js?v={version}" in answer.text
	assert answer.headers["cache-control"] == "no-store, must-revalidate"
	assert "'unsafe-eval'" in answer.headers["content-security-policy"]


def test_given_phone_when_root_then_notice_page_not_the_app(server: Server) -> None:
	# when
	answer = server.phone.get("/")
	# then
	assert answer.status_code == 200
	assert "controlled from the computer" in answer.text
	assert "btn-extract" not in answer.text
	policy = answer.headers["content-security-policy"]
	assert "default-src 'self'" in policy
	assert "frame-ancestors 'none'" in policy
	assert "'unsafe-eval'" not in policy


def test_given_phone_pages_when_served_then_csp_without_eval(server: Server) -> None:
	for path in ("/upload", "/transfer"):
		policy = server.phone.get(path).headers["content-security-policy"]
		assert "default-src 'self'" in policy
		assert "script-src 'self' 'unsafe-inline'" in policy
		assert "'unsafe-eval'" not in policy


def test_given_static_files_when_served_then_unchanged_typed_and_not_cached(server: Server) -> None:
	for name, kind in (
		("theme.css", "text/css"),
		("js/main.js", "javascript"),
		("favicon.png", "image/png"),
		("vendor/fontawesome/css/solid.min.css", "text/css"),
	):
		# when
		answer = server.pc.get(f"/static/{name}?v=1")
		# then
		assert answer.content == (STATIC / name).read_bytes()
		assert kind in answer.headers["content-type"]
		assert answer.headers["cache-control"] == "no-store, must-revalidate"


def test_given_paths_outside_static_when_asked_then_404(server: Server) -> None:
	for path in ("/static/%2e%2e/app.py", "/static/..%2fapp.py", "/static/js/%2e%2e%2f%2e%2e%2fapp.py", "/static/none"):
		assert server.pc.get(path).status_code == 404, path


def test_given_out_of_scope_or_unknown_when_asked_then_404(server: Server) -> None:
	assert server.pc.get("/nothing-here").status_code == 404
	assert server.pc.get("/api/legal/nothing").status_code == 404


def test_given_server_info_when_asked_then_lan_address_and_gallery_link(server: Server) -> None:
	# when
	info = ok(server.pc.get("/api/server-info"))
	qr = server.pc.get("/api/gallery/qr.svg")
	# then
	assert server.lan_url == f"http://{info['host']}:{info['port']}"
	assert info["gallery_url"] == f"{server.lan_url}/gallery"
	assert (info["lan_listening"], info["lan_reachable"], info["qr_url"]) == (True, True, "/api/gallery/qr.svg")
	assert set(info["firewall"]) == {"backend", "active", "port_open", "lan_connect_ok", "message"}
	assert qr.headers["content-type"].startswith("image/svg+xml")
