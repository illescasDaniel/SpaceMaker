"""Who may upload into a Transfers session (pure: no I/O)."""

from __future__ import annotations

from enum import StrEnum

from spacemaker.domain.transfer_session import TransferOrigin


class TransferUploadPolicy(StrEnum):
	PC_ONLY = "pc_only"
	ANYONE_WITH_QR = "anyone_with_qr"

	def allows(self, origin: TransferOrigin) -> bool:
		if self is TransferUploadPolicy.ANYONE_WITH_QR:
			return True
		return origin is TransferOrigin.PC


DEFAULT_TRANSFER_UPLOAD_POLICY = TransferUploadPolicy.ANYONE_WITH_QR


class TransferUploadsDisabledError(Exception):
	"""The PC turned uploads off (F3): nothing was stored."""


def parse_transfer_upload_policy(value: object) -> TransferUploadPolicy | None:
	"""The policy for a stored or requested value; ``None`` when it is not one of the two."""
	if isinstance(value, str):
		try:
			return TransferUploadPolicy(value)
		except ValueError:
			return None
	return None
