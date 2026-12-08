from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

from spacemaker.domain.app_module import AppModule
from spacemaker.domain.connection import ConnectionMethod
from spacemaker.domain.device_browse import BROWSE_PAGE_MAX, BROWSE_QUERY_MAX, BROWSE_SCROLL_PAGE_SIZE
from spacemaker.domain.library import TransferMode
from spacemaker.domain.ui_mode import UiMode


class PasscodeBody(BaseModel):
	passcode: str


class UnlockBody(BaseModel):
	passcode: str | None = None
	token: str | None = None


class GalleryExportBody(BaseModel):
	relative_path: str
	format: str
	allow_cpu_encode: bool = False


class GalleryBatchBody(BaseModel):
	# The hard item limit (500) lives in the domain; this cap only bounds the request body size.
	relative_paths: list[str] = Field(max_length=5000)
	allow_cpu_encode: bool = False


class GalleryOpenBody(BaseModel):
	relative_path: str
	target: str


class ModuleEnterBody(BaseModel):
	module: AppModule


class ShareSelectionBody(BaseModel):
	paths: list[str]


class TransferAddBody(BaseModel):
	paths: list[str]


class TransferSaveBody(BaseModel):
	file_id: str


class TransferItemBody(BaseModel):
	file_id: str


class TransferUploadPolicyBody(BaseModel):
	# Any JSON value: the route answers 400 ``invalid policy`` for anything but the two known strings.
	policy: object = None


class TransferTextBody(BaseModel):
	text: str


class LibraryOpenFolderBody(BaseModel):
	bucket: str


class SettingsBody(BaseModel):
	library_root: str = ""
	ui_mode: UiMode | None = None
	connection_method: ConnectionMethod = ConnectionMethod.WIFI
	transfer_mode: TransferMode = TransferMode.COPY
	device_id: str = ""
	device_label: str = ""
	source_folders: list[str] | None = None
	transfer_folders: list[str] | None = None
	transfer_extra_paths: list[str] | None = None
	compress_media: bool | None = None
	usb_transfer_destination: str | None = None


class TransferOpenFileBody(BaseModel):
	file_id: str


class TransferSaveSettingsBody(BaseModel):
	auto_download: bool | None = None
	folder: str | None = None


class TransferCancelSaveBody(BaseModel):
	file_id: str


class UsbTransferExtrasBody(BaseModel):
	paths: list[str] = []


class DeviceViewBody(BaseModel):
	path: str
	view: Literal["auto", "list", "grid"]


class DeviceListBody(BaseModel):
	method: str
	device_id: str
	path: str = ""
	cursor: str | None = None
	limit: int = Field(BROWSE_SCROLL_PAGE_SIZE, ge=1, le=BROWSE_PAGE_MAX)
	query: str = Field("", max_length=BROWSE_QUERY_MAX)
	show_hidden: bool = False
	refresh: bool = False
	sort: Literal["name", "mtime", "size"] | None = None
	order: Literal["asc", "desc"] | None = None

	@model_validator(mode="after")
	def _sort_and_order_together(self) -> DeviceListBody:
		if (self.sort is None) != (self.order is None):
			raise ValueError("sort and order must be sent together")
		return self
