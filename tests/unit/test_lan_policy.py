import pytest

from spacemaker.adapters.inbound.web.lan_policy import is_lan_allowed


@pytest.mark.parametrize(
	("method", "path"),
	[
		("GET", "/gallery"),
		("GET", "/gallery/item/2024/a.avif"),
		("GET", "/upload"),
		("GET", "/upload/ended"),
		("GET", "/transfer"),
		("HEAD", "/gallery"),
		("GET", "/static/js/main.js"),
		("GET", "/thumbs/a/b.jpg"),
		("GET", "/media/a/b.mp4"),
		("GET", "/api/gallery/timeline"),
		("GET", "/api/gallery/item/neighbor"),
		("DELETE", "/api/gallery/item"),
		("POST", "/api/gallery/batch/trash"),
		("GET", "/api/gallery/export/abc123/file"),
		("GET", "/api/upload/session"),
		("POST", "/api/upload"),
		("GET", "/api/transfer/download-all"),
		("POST", "/api/transfer/text"),
		("GET", "/api/transfer/text"),
		("POST", "/api/unlock"),
	],
)
def test_given_lan_endpoint_when_checked_then_allowed(method: str, path: str) -> None:
	# given
	# when
	# then
	assert is_lan_allowed(method, path)


@pytest.mark.parametrize(
	("method", "path"),
	[
		("GET", "/"),
		("POST", "/api/gallery/open"),
		("GET", "/api/server-info"),
		("GET", "/api/gallery/qr.svg"),
		("GET", "/api/legal/privacy"),
		("GET", "/json/version"),
		("POST", "/api/device/list"),
		("PUT", "/api/device/view"),
		("PUT", "/api/settings"),
		("GET", "/api/network-passcode"),
		("POST", "/api/usb-transfer/open-folder"),
		("GET", "/receive"),
		("GET", "/share"),
		("GET", "/api/receive/session"),
		("GET", "/api/share/session"),
		("POST", "/api/receive"),
		("GET", "/api/receive/qr.svg"),
		("GET", "/api/share/qr.svg"),
		("GET", "/api/share/download"),
		("GET", "/api/share/download-all"),
		("POST", "/api/share/selection"),
		("POST", "/api/transfer/save-all"),
		("POST", "/api/transfer/add-text"),
		("GET", "/docs"),
		("GET", "/openapi.json"),
		("POST", "/gallery"),
		("GET", "/gallery-evil"),
		("GET", "/api/gallery/item/../settings"),
	],
)
def test_given_control_endpoint_when_checked_then_denied(method: str, path: str) -> None:
	# given
	# when
	# then
	assert not is_lan_allowed(method, path)
