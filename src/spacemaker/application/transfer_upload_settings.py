"""Who may upload into a Transfers session; the choice survives restarts."""

from __future__ import annotations

from spacemaker.domain.transfer_session import TransferOrigin
from spacemaker.domain.transfer_upload_policy import (
	DEFAULT_TRANSFER_UPLOAD_POLICY,
	TransferUploadPolicy,
	TransferUploadsDisabledError,
	parse_transfer_upload_policy,
)
from spacemaker.ports.outbound.user_preferences import UserPreferencesPort


class TransferUploadSettings:
	def __init__(self, preferences: UserPreferencesPort) -> None:
		self._preferences = preferences

	def policy(self) -> TransferUploadPolicy:
		stored = parse_transfer_upload_policy(self._preferences.get_transfer_upload_policy())
		return stored if stored is not None else DEFAULT_TRANSFER_UPLOAD_POLICY

	def set_policy(self, policy: TransferUploadPolicy) -> None:
		self._preferences.set_transfer_upload_policy(policy.value)

	def require_allowed(self, origin: TransferOrigin) -> None:
		"""Raise ``TransferUploadsDisabledError`` (F3) when the policy refuses uploads from ``origin``."""
		if not self.policy().allows(origin):
			raise TransferUploadsDisabledError
