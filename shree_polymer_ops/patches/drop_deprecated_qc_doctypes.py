# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt
"""Drop the deprecated SPP QC Parameter / Template / Template Parameter
doctypes from the Ops site.

These were originally introduced as the Ops-side masters for an
ERPNext-QI-style parameter/tolerance QC design. That design was abandoned
when QC was realigned to legacy `Inspection Entry` shape (defect-row
counting, not tolerance bands). The new design uses:

  - `Console SPP Defect Type`         (Console-native; not sourced from Ops)
  - `Console SPP Inspection Template` (Console-native)

with the masters managed directly on the Console site (no Ops sync leg).

This patch:
  1. Removes Custom Fields / Property Setters / Workflow / etc. attached
     to the deprecated doctypes (Frappe handles this in delete_doc).
  2. Deletes the three DocType definitions from the DB.
  3. Drops the underlying tabSPP QC * tables.

Idempotent: safe to re-run after the doctypes are gone.
"""

import frappe


DEPRECATED = [
    "SPP QC Template Parameter",  # child first (parent FK)
    "SPP QC Template",
    "SPP QC Parameter",
]


def execute():
    for dt in DEPRECATED:
        if not frappe.db.exists("DocType", dt):
            print(f"  [drop_deprecated_qc_doctypes] {dt!r}: not present, skipping")
            continue

        # Warn if rows exist (small data — log + continue, but do not block)
        try:
            row_count = frappe.db.count(dt)
            if row_count:
                print(
                    f"  [drop_deprecated_qc_doctypes] WARN {dt!r}: dropping "
                    f"{row_count} row(s) of legacy data (pre-realign test seeds)"
                )
        except Exception:
            pass

        # Frappe-aware delete: removes Custom Field / Property Setter / etc.
        try:
            frappe.delete_doc("DocType", dt, force=True, ignore_missing=True)
            print(f"  [drop_deprecated_qc_doctypes] dropped DocType {dt!r}")
        except Exception as e:
            print(f"  [drop_deprecated_qc_doctypes] WARN delete_doc({dt!r}) failed: {e}")

        # Belt-and-braces: drop the underlying table if still present
        table = f"tab{dt}"
        try:
            frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `{table}`")
            print(f"  [drop_deprecated_qc_doctypes] dropped table {table!r}")
        except Exception as e:
            print(f"  [drop_deprecated_qc_doctypes] WARN drop table {table!r}: {e}")

    frappe.db.commit()
    print("  [drop_deprecated_qc_doctypes] cleanup complete")
