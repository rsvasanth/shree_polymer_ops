# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt
"""Drop the deprecated Ops `Work Planning` / `Add On Work Planning` doctypes.

These are 2023-era artifacts from Tridotstech that predate the Console-as-brain
architecture. Per ADR-006 ("Zero Logic in Ops"), Ops must own only masters and
native ERPNext doctypes (Work Order, Job Card, Stock Entry, Asset Movement).
Work Planning / Add-On Work Planning are custom transactional doctypes with
their own validate/on_submit logic — that responsibility now lives entirely on
`Console Work Planning`, whose validate enforces all 8 rules previously held by
the Ops controllers (shipped in shree_polymer_console 3caf1f0 and verified on
staging 2026-05-29).

Kept (untouched):
  - `Work Plan Item Target` — master, synced TO Console.

Idempotent: safe to re-run after the doctypes are gone.
"""

import frappe


DEPRECATED = [
	# Parents first — Frappe will cascade-clean any child references it tracks.
	"Add On Work Planning",
	"Work Planning",
	# Children — drop after parents in case any FK / Property Setter survives.
	"Add On Work Plan Item",
	"Work Plan Item",
	"Work Plan Station",
]


def execute():
	for dt in DEPRECATED:
		if not frappe.db.exists("DocType", dt):
			print(f"  [drop_ops_work_planning] {dt!r}: not present, skipping")
			continue

		try:
			row_count = frappe.db.count(dt)
			if row_count:
				print(
					f"  [drop_ops_work_planning] WARN {dt!r}: dropping "
					f"{row_count} row(s) of historical data (Phase C retirement)"
				)
		except Exception:
			pass

		try:
			frappe.delete_doc("DocType", dt, force=True, ignore_missing=True)
			print(f"  [drop_ops_work_planning] dropped DocType {dt!r}")
		except Exception as e:
			print(f"  [drop_ops_work_planning] WARN delete_doc({dt!r}) failed: {e}")

		# Belt-and-braces: drop the underlying table if still present.
		table = f"tab{dt}"
		try:
			frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `{table}`")
			print(f"  [drop_ops_work_planning] dropped table {table!r}")
		except Exception as e:
			print(f"  [drop_ops_work_planning] WARN drop table {table!r}: {e}")

	frappe.db.commit()
	print("  [drop_ops_work_planning] cleanup complete")
