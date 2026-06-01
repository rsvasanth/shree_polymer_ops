"""Ops-side fixture for the Deflash Dispatch real E2E.

Seeds moulded FG stock (item T5071, batch T<lot>) into U2-Store so a live
Deflash Dispatch can move it to the single `Deflashing Vendors - SPP` warehouse
tagged with the vendor inventory dimension. Idempotent.

Run:
    bench --site 25spp.local execute shree_polymer_ops.ops_deflash_e2e_fixture.run
"""

import frappe
from frappe.utils import flt, nowdate
from erpnext.stock.doctype.batch.batch import get_batch_qty

COMPANY = "Shree Polymer Products"
ITEM = "T5071"
U2 = "Unit-2 Store - SPP"
QTY = 20.0
RATE = 100.0


def run(lot="DDE2E001"):
    batch = "T" + lot
    if not frappe.db.exists("Batch", batch):
        b = frappe.new_doc("Batch")
        b.batch_id = batch
        b.item = ITEM
        b.insert(ignore_permissions=True)
    have = flt(get_batch_qty(batch_no=batch, warehouse=U2, item_code=ITEM) or 0)
    received = None
    if have < QTY:
        se = frappe.new_doc("Stock Entry")
        se.stock_entry_type = "Material Receipt"
        se.purpose = "Material Receipt"
        se.company = COMPANY
        se.posting_date = nowdate()
        se.append("items", {
            "item_code": ITEM, "qty": QTY - have, "t_warehouse": U2,
            "basic_rate": RATE, "allow_zero_valuation_rate": 1,
            "uom": "Kg", "stock_uom": "Kg", "conversion_factor": 1,
            "use_serial_batch_fields": 1, "batch_no": batch,
        })
        se.insert(ignore_permissions=True)
        se.submit()
        received = se.name
    frappe.db.commit()
    out = {
        "lot": lot, "batch": batch, "received": received,
        "u2_qty": flt(get_batch_qty(batch_no=batch, warehouse=U2, item_code=ITEM) or 0),
    }
    print(out)
    return out
