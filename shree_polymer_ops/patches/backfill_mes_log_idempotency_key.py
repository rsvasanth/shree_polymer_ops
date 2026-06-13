"""Backfill idempotency_key on existing MES Transaction Log records.

idempotency_key is the stable Console reference_id, newly introduced to make
transaction dedup and Console-side reconciliation reliable. Existing logs
predate the field, so this one-shot backfill derives the key from each log's
stored payload (reference_id / metadata.reference_id), falling back to parsing
the process_name suffix ("<process> - <reference_id>").

Backfilling lets Console reconcile transactions that committed on Ops before
this field existed but whose response was lost in transit (split-brain).

Idempotent: only writes rows where idempotency_key is currently empty.
"""

import json

import frappe


def _extract_reference_id(payload_str, process_name):
	"""Pull the Console reference_id from the stored payload, else process_name."""
	if payload_str:
		try:
			payload = json.loads(payload_str)
			if isinstance(payload, dict):
				ref = (
					payload.get("reference_id")
					or (payload.get("metadata") or {}).get("reference_id")
					or (payload.get("context") or {}).get("reference_id")
					or ((payload.get("context") or {}).get("metadata") or {}).get("reference_id")
				)
				if ref:
					return ref
		except (ValueError, TypeError):
			pass

	# Fallback: "<process name> - <reference_id>". The reference_id itself may
	# contain hyphens, but the separator is " - " (space-hyphen-space).
	if process_name and " - " in process_name:
		candidate = process_name.split(" - ", 1)[1].strip()
		if candidate:
			return candidate

	return None


def execute():
	if not frappe.db.has_column("MES Transaction Log", "idempotency_key"):
		print("  [backfill_mes_log_idempotency_key] column not present — skipping")
		return

	rows = frappe.get_all(
		"MES Transaction Log",
		filters={"idempotency_key": ["in", ["", None]]},
		fields=["name", "payload", "process_name"],
		limit_page_length=0,
	)

	updated = 0
	skipped = 0
	for row in rows:
		ref = _extract_reference_id(row.payload, row.process_name)
		if not ref:
			skipped += 1
			continue
		frappe.db.set_value(
			"MES Transaction Log", row.name, "idempotency_key", ref,
			update_modified=False,
		)
		updated += 1

	frappe.db.commit()
	print(f"  [backfill_mes_log_idempotency_key] done — updated={updated} skipped={skipped}")
