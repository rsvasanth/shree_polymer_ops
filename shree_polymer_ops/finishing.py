# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt

"""Finishing (P -> F) Ops-side helpers.

PDIR is the terminal finishing step and the only P -> F conversion. Besides the
stock movement, the factory wants the manufacturing record closed: a Work Order
for the finished item with its BOM operations, and dummy (zero-time) job-card
completions for the operations that were tracked via the Console finishing
screens rather than as Ops job cards (mirrors the legacy Lot Resource Tagging
'update_job_cards' pattern).

Invoked from the PDIR_ENTRY process template via the engine's call_function
action (see ALLOWED_FUNCTIONS / _call_function in api.py).
"""

import frappe
from frappe.utils import flt, now


@frappe.whitelist()
def pdir_manufacture(item, good_qty, p_batch, f_batch, source_warehouse, fg_warehouse,
                     company=None, lot=None):
    """Create the PDIR Work Order + dummy job cards + Manufacture stock entry.

    Good qty: consume p_batch from source_warehouse (F1-Inspection), produce
    f_batch into fg_warehouse (F1-Store), against a Work Order whose BOM-operation
    job cards are dummy-completed so the order can close.

    Idempotent on f_batch: if a submitted Manufacture SE already produced f_batch,
    returns it without re-running.
    """
    good_qty = flt(good_qty, 3)
    if not item or good_qty <= 0:
        return {"status": "skipped", "reason": "no good qty"}

    # Idempotency: already manufactured this F-batch?
    existing_se = frappe.db.sql(
        """SELECT sed.parent FROM `tabStock Entry Detail` sed
           JOIN `tabStock Entry` se ON se.name = sed.parent
           WHERE sed.batch_no = %s AND sed.is_finished_item = 1
             AND se.docstatus = 1 AND se.purpose = 'Manufacture' LIMIT 1""",
        (f_batch,),
    )
    if existing_se:
        return {"status": "success", "stock_entry": existing_se[0][0], "was_idempotent": True}

    company = company or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")

    # 1. Default active BOM for the finished item
    bom_no = frappe.db.get_value("BOM", {"item": item, "is_active": 1, "is_default": 1}, "name")

    work_order = None
    if bom_no:
        try:
            wo = frappe.get_doc({
                "doctype": "Work Order",
                "production_item": item,
                "qty": good_qty,
                "bom_no": bom_no,
                "company": company,
                "fg_warehouse": fg_warehouse,
                "wip_warehouse": source_warehouse,
                "use_multi_level_bom": 0,
                "skip_transfer": 1,
            })
            if hasattr(wo, "set_work_order_operations"):
                wo.set_work_order_operations()
            wo.insert(ignore_permissions=True)
            wo.submit()  # creates job cards (one per BOM operation)
            work_order = wo.name
            _dummy_complete_job_cards(wo.name, good_qty, lot or p_batch)
        except Exception:
            # WO/job-card setup is for traceability — never let it block the
            # P->F stock movement. The Manufacture SE still runs below.
            frappe.log_error(title="PDIR Work Order setup failed", message=frappe.get_traceback())
            work_order = None

    # 2. Manufacture stock entry (consume P, produce F)
    se = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Manufacture",
        "purpose": "Manufacture",
        "company": company,
        "work_order": work_order,
        "fg_completed_qty": good_qty,
        "items": [
            {
                "item_code": item, "s_warehouse": source_warehouse, "t_warehouse": None,
                "qty": good_qty, "transfer_qty": good_qty, "uom": "Kg", "stock_uom": "Kg",
                "conversion_factor": 1, "is_finished_item": 0, "allow_zero_valuation_rate": 1,
                "use_serial_batch_fields": 1, "batch_no": p_batch,
            },
            {
                "item_code": item, "s_warehouse": None, "t_warehouse": fg_warehouse,
                "qty": good_qty, "transfer_qty": good_qty, "uom": "Kg", "stock_uom": "Kg",
                "conversion_factor": 1, "is_finished_item": 1, "allow_zero_valuation_rate": 1,
                "use_serial_batch_fields": 1, "batch_no": f_batch,
            },
        ],
    })
    se.insert(ignore_permissions=True)
    se.submit()
    return {"status": "success", "stock_entry": se.name, "work_order": work_order}


def _dummy_complete_job_cards(work_order, qty, batch_code):
    """Dummy-complete every job card of the work order (zero elapsed time).

    Mirrors legacy update_job_cards: sets a from==to time log and forces
    docstatus=1, bypassing the normal job-card validation (the real work was
    tracked on the Console finishing screens, not as Ops job cards).
    """
    rounded = round(flt(qty))
    for jc_name in frappe.get_all("Job Card", filters={"work_order": work_order}, pluck="name"):
        try:
            jc = frappe.get_doc("Job Card", jc_name)
            ts = now()
            jc.append("time_logs", {"from_time": ts, "to_time": ts, "completed_qty": rounded})
            jc.total_completed_qty = rounded
            if hasattr(jc, "batch_code"):
                jc.batch_code = batch_code
            jc.docstatus = 1
            jc.save(ignore_permissions=True)
        except Exception:
            frappe.log_error(title=f"PDIR dummy job card {jc_name} failed", message=frappe.get_traceback())
