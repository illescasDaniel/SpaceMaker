from __future__ import annotations

from spacemaker.domain.transfer_session import (
	TransferIngestDisposition,
	TransferItemKind,
	TransferOrigin,
	TransferSessionItem,
	allocate_transfer_display_name,
	effective_transfer_state,
)
from spacemaker.domain.transfer_upload_policy import (
	TransferUploadPolicy,
	parse_transfer_upload_policy,
)
from spacemaker.domain.transfer_zip import TransferFailure, TransferItemState


def _item(
	name: str = "report.pdf",
	*,
	content_hash: str | None = None,
	state: TransferItemState = TransferItemState.READY,
) -> TransferSessionItem:
	return TransferSessionItem(
		file_id="i-" + name,
		display_name=name,
		source_path="/pc/" + name,
		owned=False,
		content_hash=content_hash,
		kind=TransferItemKind.FILE,
		origin=TransferOrigin.PC,
		state=state,
	)


def test_given_pc_only_when_allows_then_only_pc_origin():
	# given
	policy = TransferUploadPolicy.PC_ONLY

	# when / then
	assert policy.allows(TransferOrigin.PC) is True
	assert policy.allows(TransferOrigin.PHONE) is False


def test_given_anyone_with_qr_when_allows_then_both_origins():
	# given
	policy = TransferUploadPolicy.ANYONE_WITH_QR

	# when / then
	assert policy.allows(TransferOrigin.PC) is True
	assert policy.allows(TransferOrigin.PHONE) is True


def test_given_unknown_value_when_parse_policy_then_none():
	# given / when / then
	assert parse_transfer_upload_policy("pc_only") is TransferUploadPolicy.PC_ONLY
	assert parse_transfer_upload_policy("everyone") is None
	assert parse_transfer_upload_policy(None) is None
	assert parse_transfer_upload_policy(3) is None


def test_given_no_name_collision_when_allocate_then_nothing_is_hashed():
	# given
	calls: list[str] = []

	def incoming() -> str:
		calls.append("incoming")
		return "H"

	def hash_of(item: TransferSessionItem) -> str | None:
		calls.append(item.display_name)
		return "H"

	# when
	allocation = allocate_transfer_display_name("new.pdf", incoming, [_item("report.pdf")], hash_of=hash_of)

	# then
	assert allocation.disposition is TransferIngestDisposition.ADDED
	assert allocation.display_name == "new.pdf"
	assert calls == []


def test_given_collision_and_unset_stored_hash_when_allocate_then_hashes_both_and_skips_equal():
	# given
	existing = [_item("report.pdf", content_hash=None)]

	# when
	allocation = allocate_transfer_display_name("report.pdf", lambda: "H", existing, hash_of=lambda _item: "H")

	# then
	assert allocation.disposition is TransferIngestDisposition.SKIPPED_DUPLICATE


def test_given_collision_with_different_bytes_when_allocate_then_suffixes():
	# given
	existing = [_item("report.pdf")]

	# when
	allocation = allocate_transfer_display_name("report.pdf", lambda: "H2", existing, hash_of=lambda _item: "H1")

	# then
	assert allocation.disposition is TransferIngestDisposition.ADDED
	assert allocation.display_name == "report (2).pdf"


def test_given_collision_with_unreadable_existing_when_allocate_then_counts_as_different():
	# given
	existing = [_item("report.pdf")]

	# when
	allocation = allocate_transfer_display_name("report.pdf", "H", existing, hash_of=lambda _item: None)

	# then
	assert allocation.display_name == "report (2).pdf"


def test_given_ready_item_when_source_gone_then_effective_state_is_unavailable_and_recovers():
	# given
	item = _item()

	# when / then
	assert effective_transfer_state(item, source_exists=True) is TransferItemState.READY
	assert effective_transfer_state(item, source_exists=False) is TransferItemState.UNAVAILABLE


def test_given_preparing_or_failed_item_when_effective_state_then_unchanged():
	# given / when / then
	assert effective_transfer_state(_item(state=TransferItemState.PREPARING), False) is TransferItemState.PREPARING
	assert effective_transfer_state(_item(state=TransferItemState.FAILED), False) is TransferItemState.FAILED
	assert TransferFailure.NO_SPACE.value == "no_space"
