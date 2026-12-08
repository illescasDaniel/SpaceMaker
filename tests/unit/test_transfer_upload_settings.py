from __future__ import annotations

import pytest

from spacemaker.application.transfer_upload_settings import TransferUploadSettings
from spacemaker.domain.transfer_session import TransferOrigin
from spacemaker.domain.transfer_upload_policy import (
	DEFAULT_TRANSFER_UPLOAD_POLICY,
	TransferUploadPolicy,
	TransferUploadsDisabledError,
)


class InMemoryPreferences:
	def __init__(self, stored: str | None = None) -> None:
		self.stored = stored

	def get_transfer_upload_policy(self) -> str | None:
		return self.stored

	def set_transfer_upload_policy(self, value: str) -> None:
		self.stored = value


def test_given_first_run_when_policy_then_anyone_with_qr():
	# given
	settings = TransferUploadSettings(InMemoryPreferences())  # type: ignore[arg-type]

	# when / then
	assert settings.policy() is TransferUploadPolicy.ANYONE_WITH_QR
	assert DEFAULT_TRANSFER_UPLOAD_POLICY is TransferUploadPolicy.ANYONE_WITH_QR


def test_given_set_policy_when_new_settings_instance_then_choice_is_remembered():
	# given
	prefs = InMemoryPreferences()
	TransferUploadSettings(prefs).set_policy(TransferUploadPolicy.PC_ONLY)  # type: ignore[arg-type]

	# when
	policy = TransferUploadSettings(prefs).policy()  # type: ignore[arg-type]

	# then
	assert policy is TransferUploadPolicy.PC_ONLY
	assert prefs.stored == "pc_only"


def test_given_unreadable_stored_value_when_policy_then_default():
	# given
	settings = TransferUploadSettings(InMemoryPreferences("everyone"))  # type: ignore[arg-type]

	# when / then
	assert settings.policy() is TransferUploadPolicy.ANYONE_WITH_QR


def test_given_pc_only_when_require_allowed_phone_then_raises_but_pc_passes():
	# given
	settings = TransferUploadSettings(InMemoryPreferences("pc_only"))  # type: ignore[arg-type]

	# when / then
	settings.require_allowed(TransferOrigin.PC)
	with pytest.raises(TransferUploadsDisabledError):
		settings.require_allowed(TransferOrigin.PHONE)


def test_given_anyone_with_qr_when_require_allowed_phone_then_passes():
	# given
	settings = TransferUploadSettings(InMemoryPreferences("anyone_with_qr"))  # type: ignore[arg-type]

	# when / then
	settings.require_allowed(TransferOrigin.PHONE)
