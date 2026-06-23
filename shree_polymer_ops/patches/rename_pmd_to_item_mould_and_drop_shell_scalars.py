"""PMD redesign cleanup:

1. Rename existing Product Mould Definition records (autoincrement names 1,2,..)
   to the new naming format {spp_ref}{mould_item_name} (e.g. T5035MLD-5035-A),
   matching autoname = format:{spp_ref}{mould_item_name}.

2. Drop the orphaned scalar columns left behind when the shell + compound
   fields were replaced by the Production Items / Insert Specification tables.
   Frappe never DROPs removed-field columns on migrate, so we do it here.
"""

import frappe


_DEAD_COLUMNS = ["has_shell", "shell_item", "shell_weight", "compound_code"]


def execute():
    _ensure_name_column_is_varchar()
    _rename_existing_records()
    _drop_dead_columns()


def _ensure_name_column_is_varchar():
    """The doctype was created with autoname=autoincrement, so the `name`
    column is BIGINT. Switching to an Expression (format) naming rule does not
    convert it, so renaming to a string name fails with a DataError. Convert
    the PK column to varchar so both the renames below and future format-named
    inserts work.
    """
    col = frappe.db.sql(
        """SELECT DATA_TYPE FROM information_schema.columns
           WHERE table_name = 'tabProduct Mould Definition' AND column_name = 'name'""",
        as_dict=True,
    )
    if col and col[0].DATA_TYPE.lower() in ("varchar", "char"):
        return
    frappe.db.sql_ddl(
        "ALTER TABLE `tabProduct Mould Definition` MODIFY `name` varchar(140)"
    )
    frappe.db.commit()


def _rename_existing_records():
    rows = frappe.db.sql(
        """SELECT name, spp_ref, mould_item_name
           FROM `tabProduct Mould Definition`""",
        as_dict=True,
    )
    for r in rows:
        if not (r.spp_ref and r.mould_item_name):
            # Can't build the concat name without both halves — skip; the
            # record keeps its numeric name until spp_ref/mould are set.
            continue
        new_name = f"{r.spp_ref}{r.mould_item_name}"
        if r.name == new_name:
            continue
        if frappe.db.exists("Product Mould Definition", new_name):
            # Already renamed (idempotent re-run) or a collision; leave it.
            continue
        frappe.rename_doc(
            "Product Mould Definition", r.name, new_name,
            force=True, show_alert=False,
        )
    frappe.db.commit()


def _drop_dead_columns():
    existing = {
        c["Field"]
        for c in frappe.db.sql("DESCRIBE `tabProduct Mould Definition`", as_dict=True)
    }
    for col in _DEAD_COLUMNS:
        if col in existing:
            frappe.db.sql_ddl(
                f"ALTER TABLE `tabProduct Mould Definition` DROP COLUMN `{col}`"
            )
    frappe.db.commit()
