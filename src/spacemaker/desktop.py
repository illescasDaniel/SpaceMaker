from __future__ import annotations

import argparse
import contextlib
import os
import socket
import sys
import threading
import time
import webbrowser
from typing import cast

import uvicorn
import webview
from webview.errors import WebViewException
from webview.guilib import GUIType

from spacemaker.adapters.inbound.desktop_api import DesktopApi
from spacemaker.adapters.inbound.qt_native_style import install_qt_native_style
from spacemaker.adapters.inbound.qt_webengine_chromium_flags import install_qt_webengine_chromium_flags
from spacemaker.adapters.inbound.qt_webengine_shutdown import (
	finalize_qt_after_webview,
	install_qt_webengine_shutdown_fix,
)
from spacemaker.adapters.outbound.host.file_instance_lock import FileInstanceLock
from spacemaker.bootstrap.bundled_tools import ensure_host_tool_path_dirs
from spacemaker.bootstrap.event_loop import uvicorn_loop_for_platform
from spacemaker.bootstrap.logging_setup import configure_logging
from spacemaker.bootstrap.paths import (
	app_cache_dir,
	app_icon_path,
	clear_webengine_http_cache,
	webengine_storage_path,
)
from spacemaker.bootstrap.services import AppServices, create_app
from spacemaker.bootstrap.ui_shell import UI_SHELL_VERSION
from spacemaker.bootstrap.window_geometry import (
	DESKTOP_WINDOW_HEIGHT,
	DESKTOP_WINDOW_MIN_SIZE,
	DESKTOP_WINDOW_WIDTH,
)
from spacemaker.ports.outbound.instance_lock import InstanceLock


def _apply_qt_window_icon() -> None:
	icon = app_icon_path()
	if icon is None:
		return
	try:
		from typing import cast

		from qtpy.QtGui import QIcon
		from qtpy.QtWidgets import QApplication

		app = cast(QApplication, QApplication.instance())
		if app is not None:
			app.setWindowIcon(QIcon(str(icon)))
	except ImportError:
		return


def _default_gui_backend() -> str:
	"""Native WebView2/WKWebView on Windows/macOS (no Qt needed); Qt WebEngine on Linux,
	where it is bundled to pin a known Chromium version instead of the host's webkit2gtk.
	"""
	if sys.platform == "win32":
		return "edgechromium"
	if sys.platform == "darwin":
		return "cocoa"
	return "qt"


def _port_in_use(port: int) -> bool:
	with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
		sock.settimeout(0.4)
		return sock.connect_ex(("127.0.0.1", port)) == 0


def _instance_lock() -> InstanceLock:
	return FileInstanceLock(app_cache_dir() / "instance.lock")


def run_server(*, port: int, host: str, services_holder: list[AppServices | None]) -> None:
	app = create_app(port=port, bind_host=host)
	if services_holder:
		services_holder[0] = app.state.services
	uvicorn.run(app, host=host, port=port, log_level="info", loop=uvicorn_loop_for_platform())


def _shutdown_services(services_holder: list[AppServices | None]) -> None:
	if not services_holder or services_holder[0] is None:
		return
	with contextlib.suppress(Exception):
		services_holder[0].shutdown()


def main(argv: list[str] | None = None) -> None:
	ensure_host_tool_path_dirs()
	configure_logging()
	parser = argparse.ArgumentParser(prog="spacemaker")
	parser.add_argument("--port", type=int, default=8765)
	parser.add_argument("--host", default="0.0.0.0", help="Bind host (0.0.0.0 enables LAN gallery)")
	parser.add_argument("--server-only", action="store_true", help="Run API/UI in browser without pywebview")
	parser.add_argument(
		"--gui",
		choices=("qt", "gtk", "edgechromium", "cocoa", "auto"),
		default=None,
		help="pywebview backend (default: edgechromium on Windows, cocoa on macOS, qt on Linux)",
	)
	args = parser.parse_args(argv)
	# Single instance: refuse before anything else starts (logging aside), so a second copy can never touch
	# the first one's Transfers staging folders.
	if _port_in_use(args.port):
		print(
			f"SpaceMaker is already running on port {args.port} (or another program is using it).",
			file=sys.stderr,
		)
		print("Close the other SpaceMaker window or free the port, then run again.", file=sys.stderr)
		print(
			f"To run a second copy anyway, use another port: uv run spacemaker --port {args.port + 1}", file=sys.stderr
		)
		sys.exit(1)
	# The port check cannot see a second copy on another port; the per-user lock file can.
	instance_lock = _instance_lock()
	if not instance_lock.try_acquire():
		print(f"SpaceMaker is already running (lock {instance_lock.location}).", file=sys.stderr)
		print("Close the other instance first.", file=sys.stderr)
		sys.exit(1)

	gui = args.gui or _default_gui_backend()
	use_qt = gui == "qt"

	if use_qt:
		install_qt_webengine_chromium_flags()

	services_holder: list[AppServices | None] = [None]
	thread = threading.Thread(
		target=run_server,
		kwargs={"port": args.port, "host": args.host, "services_holder": services_holder},
		daemon=True,
		name="spacemaker-uvicorn",
	)
	thread.start()

	shell_query = UI_SHELL_VERSION.replace(".", "-")
	url = f"http://127.0.0.1:{args.port}/?_shell={shell_query}"

	if args.server_only:
		thread.join()
		return

	time.sleep(0.3)
	if use_qt:
		install_qt_webengine_shutdown_fix()
		install_qt_native_style()
		_apply_qt_window_icon()

	storage = webengine_storage_path()
	# Always start from fresh HTTP cache for lightweight shell assets (no manual version bump).
	clear_webengine_http_cache(storage)

	def on_closing() -> bool:
		_shutdown_services(services_holder)
		return True

	window = webview.create_window(
		"SpaceMaker",
		url,
		js_api=DesktopApi(),
		width=DESKTOP_WINDOW_WIDTH,
		height=DESKTOP_WINDOW_HEIGHT,
		min_size=DESKTOP_WINDOW_MIN_SIZE,
	)
	if window is None:
		print("Could not create desktop window.", file=sys.stderr)
		sys.exit(1)
	window.events.closing += on_closing
	try:
		webview.start(
			gui=None if gui == "auto" else cast(GUIType, gui),
			private_mode=False,
			storage_path=storage,
		)
	except WebViewException as exc:
		print(f"Desktop window unavailable ({exc}). Opening {url} in your browser.")
		webbrowser.open(url)
		thread.join()
		return
	if use_qt:
		finalize_qt_after_webview()
	_shutdown_services(services_holder)
	# Hard exit: uvicorn runs on a daemon thread we cannot join without refactoring
	# run_server(); Qt may also leave native threads that block sys.exit(0).
	os._exit(0)


if __name__ == "__main__":
	main()
