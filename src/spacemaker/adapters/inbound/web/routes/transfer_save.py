from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from spacemaker.adapters.inbound.web.client_access import require_loopback
from spacemaker.adapters.inbound.web.models import (
	TransferCancelSaveBody,
	TransferOpenFileBody,
	TransferSaveSettingsBody,
)
from spacemaker.bootstrap.services import AppServices
from spacemaker.domain.transfer_save import OpenFailedError, TransferSaveFolderMissingError


def build_transfer_save_router(services: AppServices) -> APIRouter:
	"""Desktop actions for transfer saves: open the save folder, open a saved item, save the waiting items.

	Failures carry the design failure ID in ``detail.failure`` (F3 open failed, F8 folder missing).
	"""
	router = APIRouter()

	@router.post("/api/transfer/open-folder")
	def transfer_open_folder(request: Request) -> dict[str, bool]:
		require_loopback(request)
		try:
			services.open_transfer_save_folder()
		except TransferSaveFolderMissingError as exc:
			raise HTTPException(status_code=404, detail={"message": "Save folder not found", "failure": "F8"}) from exc
		except OpenFailedError as exc:
			raise HTTPException(status_code=409, detail={"message": "Could not open", "failure": "F3"}) from exc
		return {"ok": True}

	@router.post("/api/transfer/open-file")
	def transfer_open_file(request: Request, body: TransferOpenFileBody) -> dict[str, bool]:
		require_loopback(request)
		try:
			services.open_transfer_saved_file(body.file_id)
		except (FileNotFoundError, OpenFailedError) as exc:
			raise HTTPException(status_code=409, detail={"message": "Could not open", "failure": "F3"}) from exc
		return {"ok": True}

	@router.post("/api/transfer/save-waiting")
	def transfer_save_waiting(request: Request) -> dict[str, bool]:
		require_loopback(request)
		services.transfer_auto_save.save_waiting()
		return {"ok": True}

	@router.put("/api/transfer/save-settings")
	def transfer_save_settings(request: Request, body: TransferSaveSettingsBody) -> dict[str, bool]:
		require_loopback(request)
		if body.folder is not None:
			try:
				services.transfer_save_folder.set_folder(body.folder)
			except ValueError as exc:
				raise HTTPException(status_code=400, detail=str(exc)) from exc
		if body.auto_download is not None:
			services.transfer_save_folder.set_auto_download(body.auto_download)
			if not body.auto_download:
				services.transfer_auto_save.switch_off()
		services.push_state()
		return {"ok": True}

	@router.post("/api/transfer/cancel-save")
	def transfer_cancel_save(request: Request, body: TransferCancelSaveBody) -> dict[str, bool]:
		require_loopback(request)
		services.transfer_auto_save.cancel(body.file_id)
		return {"ok": True}

	return router
