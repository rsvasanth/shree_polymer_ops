"""Ops-side fixture for the Moulding Production Entry real E2E.

Grounds the fixture in real legacy MPE MLDPE-31081 (lot 26E16Z04, FG T5071,
compound C_4910). Everything that entry references already exists in Ops
(items T5071 + C_4910 are batch-tracked Kg items, the bin Assets BLB-00092/84/03
exist, T5071 has an active default BOM). Two native-data gaps remain:

  1. compound stock: the moulding source warehouse (Sheeting - SPP) has no
     C_4910 batch stock to consume — receive some on a known batch;
  2. bin locations: the empty-bin Asset Movement moves each normal bin from
     "Moulding" to "Blanking", so those Locations must exist and the 2 normal
     bins must currently sit at "Moulding" for the Transfer to validate.

Idempotent. Run:
    bench --site 25spp.local execute shree_polymer_ops.ops_mpe_e2e_fixture.run
"""

import frappe
from frappe.utils import flt, nowdate
from erpnext.stock.doctype.batch.batch import get_batch_qty

COMPANY = "Shree Polymer Products"
COMPOUND = "C_4910"
COMPOUND_BATCH = "C_4910/26/05/16/001"
SOURCE_WAREHOUSE = "Sheeting - SPP"
RECEIVE_QTY = 30.0          # comfortably covers the ~12.7 kg consumed by the lot
BASIC_RATE = 100.0          # give the compound a non-zero valuation

BIN_FROM_LOCATION = "Moulding"
BIN_TO_LOCATION = "Blanking"
NORMAL_BINS = ["BLB -00092", "BLB -00084"]   # the 2 normal (non-balance) bins


def _ensure_batch():
    if frappe.db.exists("Batch", COMPOUND_BATCH):
        return "exists"
    batch = frappe.new_doc("Batch")
    batch.batch_id = COMPOUND_BATCH
    batch.item = COMPOUND
    batch.insert(ignore_permissions=True)
    return "created"


def _current_stock():
    return flt(get_batch_qty(batch_no=COMPOUND_BATCH, warehouse=SOURCE_WAREHOUSE,
                             item_code=COMPOUND) or 0.0)


def _receive_stock():
    have = _current_stock()
    if have >= RECEIVE_QTY:
        return {"action": "skip", "have": have}
    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Receipt"
    se.purpose = "Material Receipt"
    se.company = COMPANY
    se.posting_date = nowdate()
    se.append("items", {
        "item_code": COMPOUND, "qty": RECEIVE_QTY - have,
        "t_warehouse": SOURCE_WAREHOUSE, "basic_rate": BASIC_RATE,
        "allow_zero_valuation_rate": 1, "uom": "Kg", "stock_uom": "Kg",
        "conversion_factor": 1, "use_serial_batch_fields": 1,
        "batch_no": COMPOUND_BATCH,
    })
    se.insert(ignore_permissions=True)
    se.submit()
    return {"action": "received", "stock_entry": se.name, "qty": RECEIVE_QTY - have}


def _ensure_location(name):
    if frappe.db.exists("Location", name):
        return "exists"
    loc = frappe.new_doc("Location")
    loc.location_name = name
    loc.insert(ignore_permissions=True)
    return "created"


def _position_bins_at_moulding():
    """Each normal bin must sit at BIN_FROM_LOCATION before the MPE transfer.
    Move any bin not already there from its current location to Moulding."""
    moves = []
    for asset in NORMAL_BINS:
        # Bin assets were migrated as drafts; a draft asset cannot be transferred.
        # A real Ops has them submitted/active — submit before moving.
        adoc = frappe.get_doc("Asset", asset)
        if adoc.docstatus == 0:
            adoc.submit()
        current = frappe.db.get_value("Asset", asset, "location")
        if current == BIN_FROM_LOCATION:
            moves.append({"asset": asset, "action": "already_at_moulding"})
            continue
        am = frappe.new_doc("Asset Movement")
        am.purpose = "Transfer"
        am.company = COMPANY
        am.transaction_date = nowdate() + " 00:00:00"
        am.append("assets", {
            "asset": asset,
            "source_location": current,
            "target_location": BIN_FROM_LOCATION,
        })
        am.insert(ignore_permissions=True)
        am.submit()
        moves.append({"asset": asset, "from": current, "to": BIN_FROM_LOCATION, "movement": am.name})
    return moves


def run():
    batch_state = _ensure_batch()
    frappe.db.commit()
    receipt = _receive_stock()
    frappe.db.commit()
    locations = {
        BIN_FROM_LOCATION: _ensure_location(BIN_FROM_LOCATION),
        BIN_TO_LOCATION: _ensure_location(BIN_TO_LOCATION),
    }
    frappe.db.commit()
    bin_moves = _position_bins_at_moulding()
    frappe.db.commit()
    result = {
        "batch": COMPOUND_BATCH, "batch_state": batch_state, "receipt": receipt,
        "stock_after": _current_stock(), "locations": locations, "bin_moves": bin_moves,
    }
    print(result)
    return result
