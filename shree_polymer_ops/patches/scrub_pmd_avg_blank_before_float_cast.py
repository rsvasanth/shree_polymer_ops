"""Pre-model-sync scrub so the PMD schema sync doesn't choke on bad varchar data.

Product Mould Definition.avg_blank_wtproduct_gms was a Data (varchar) field and
is now a Float. The schema sync ALTERs the column to decimal(21,9); MariaDB in
strict mode aborts with "Data truncated" on any non-numeric / empty / NULL
varchar value (e.g. records seeded before the value was computed).

This patch runs in [pre_model_sync] — BEFORE the schema ALTER — and coerces
those bad values to 0 so the conversion succeeds. Valid numeric strings (e.g.
"16.147") are left untouched and convert cleanly.

Idempotent: harmless if the column is already decimal (the predicates simply
match nothing).
"""

import frappe


def execute():
    if not frappe.db.table_exists("Product Mould Definition"):
        return

    columns = {c.get("Field") for c in frappe.db.sql(
        "DESCRIBE `tabProduct Mould Definition`", as_dict=True)}
    if "avg_blank_wtproduct_gms" not in columns:
        return

    frappe.db.sql(
        r"""UPDATE `tabProduct Mould Definition`
            SET avg_blank_wtproduct_gms = 0
            WHERE avg_blank_wtproduct_gms IS NULL
               OR TRIM(avg_blank_wtproduct_gms) = ''
               OR avg_blank_wtproduct_gms NOT REGEXP '^[0-9]+(\\.[0-9]+)?$'"""
    )
    frappe.db.commit()
