from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from spacemaker import __version__ as app_version
from spacemaker.adapters.inbound.web.client_access import is_loopback_client_host
from spacemaker.adapters.inbound.web.lan_policy import lan_policy_challenge
from spacemaker.adapters.inbound.web.media_paths import _STATIC
from spacemaker.adapters.inbound.web.passcode_guard import passcode_challenge
from spacemaker.adapters.inbound.web.routes import register_routes
from spacemaker.bootstrap.services import AppServices
from spacemaker.bootstrap.ui_shell import (
	CONTENT_SECURITY_POLICY,
	CONTENT_SECURITY_POLICY_DESKTOP,
	NO_CACHE_HEADERS,
)


def create_fastapi_app(services: AppServices) -> FastAPI:
	@asynccontextmanager
	async def lifespan(app: FastAPI) -> AsyncIterator[None]:
		_ = app
		yield
		services.shutdown()

	app = FastAPI(title="SpaceMaker", version=app_version, lifespan=lifespan)
	app.state.services = services
	app.mount("/static", StaticFiles(directory=_STATIC), name="static")

	# Innermost: runs after the passcode guard, so an unauthenticated LAN client gets 401 before 403.
	@app.middleware("http")
	async def lan_access_policy(
		request: Request,
		call_next: Callable[[Request], Awaitable[Response]],
	) -> Response:
		denied = lan_policy_challenge(request)
		if denied is not None:
			return denied
		return await call_next(request)

	# Phone uploads the PC turned off are refused here, before FastAPI reads a single byte of the body (S5, S8).
	# An invalid token passes through so the route keeps answering "transfer session ended".
	@app.middleware("http")
	async def transfer_uploads_policy(
		request: Request,
		call_next: Callable[[Request], Awaitable[Response]],
	) -> Response:
		if request.method == "POST" and request.url.path in {"/api/transfer", "/api/transfer/text"}:
			if services.transfer_uploads_blocked(request.query_params.get("t", "")):
				return JSONResponse({"detail": "uploads_disabled"}, status_code=403)
		return await call_next(request)

	# Registered after the LAN policy = outside it, so the unlock page still passes through the shell
	# middleware below and gets the same CSP / no-store headers as the pages it replaces.
	@app.middleware("http")
	async def network_passcode_guard(
		request: Request,
		call_next: Callable[[Request], Awaitable[Response]],
	) -> Response:
		challenge = passcode_challenge(request, services.network_passcode)
		if challenge is not None:
			return challenge
		return await call_next(request)

	@app.middleware("http")
	async def no_cache_shell_assets(
		request: Request,
		call_next: Callable[[Request], Awaitable[Response]],
	) -> Response:
		response = await call_next(request)
		path = request.url.path
		# Local desktop shell must always see current CSS/JS — never a stale WebEngine cache.
		if path == "/" or path.startswith("/gallery") or path.startswith("/static/"):
			for key, value in NO_CACHE_HEADERS.items():
				response.headers[key] = value
		if path == "/" or path.startswith("/gallery") or path in {"/upload", "/receive", "/share", "/transfer"}:
			client_host = request.client.host if request.client else None
			if is_loopback_client_host(client_host):
				response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY_DESKTOP
			else:
				response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
		return response

	register_routes(app, services)
	return app
