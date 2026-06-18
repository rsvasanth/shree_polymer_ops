"""Show Asset.item_code (e.g. MLD-7003-C) instead of the bare Asset.name
(e.g. ACC-ASS-2021-00013) in every Asset link picker across the system.

The PMD form's Mould Ref picker — and any other Asset Link in any doctype —
become searchable + readable by the human mould code instead of an opaque
autoincrement ID. The stored value is unchanged (still Asset.name); only the
display label is affected.

Implemented via a Property Setter so it survives upstream ERPNext upgrades.
"""

import frappe


def execute():
    frappe.make_property_setter(
        {
            "doctype": "Asset",
            "property": "title_field",
            "value": "item_code",
            "property_type": "Data",
        },
        validate_fields_for_doctype=False,
    )
    frappe.db.commit()
