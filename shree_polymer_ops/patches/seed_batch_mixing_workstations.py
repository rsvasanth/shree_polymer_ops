"""Seed Master/Final Batch Mixing Workstation Types + Workstations.

Factory feedback: the Operations 'Master Batch Mixing' and 'Final Batch Mixing'
already existed but had no matching Workstation Type / Workstation, so they
couldn't be assigned or selected (incl. in the new PMD Allowed Work Stations).
Create both types + one dedicated workstation each. Idempotent.

These are native ERPNext masters on Ops; once created they sync to the Console
Workstation mirror via the existing Workstation master-sync.
"""

import frappe

# (Workstation Type name, Workstation name)
_PAIRS = [
    ("Master Batch Mixing", "Master Batch Mixing"),
    ("Final Batch Mixing", "Final Batch Mixing"),
]


def execute():
    for wtype, wstation in _PAIRS:
        if not frappe.db.exists("Workstation Type", wtype):
            frappe.get_doc({
                "doctype": "Workstation Type",
                "workstation_type": wtype,
            }).insert(ignore_permissions=True)

        if not frappe.db.exists("Workstation", wstation):
            frappe.get_doc({
                "doctype": "Workstation",
                "workstation_name": wstation,
                "workstation_type": wtype,
            }).insert(ignore_permissions=True)

    frappe.db.commit()
