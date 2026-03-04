import frappe
import time
from frappe.utils import today

def test_delta_sync():
    # Use a highly specific barcode to trace it easily
    test_barcode = "26TESTSYNC01"
    item_code = "B_EH0039"
    qty = 5.0

    print(f"🔄 Creating Batch: {test_barcode}")
    if getattr(frappe.db, "exists", None) and getattr(frappe.db, "exists")("Batch", test_barcode):
        frappe.delete_doc("Batch", test_barcode, ignore_permissions=True)
        frappe.db.commit()

    if not frappe.db.exists("Batch", test_barcode):
        batch = frappe.new_doc("Batch")
        batch.batch_id = test_barcode
        batch.item = item_code
        batch.insert(ignore_permissions=True)
        frappe.db.commit()

    print(f"📦 Creating Material Receipt for {item_code}...")
    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Receipt"
    se.company = "SPP INDIA" if frappe.db.exists("Company", "SPP INDIA") else "SPP"
    se.posting_date = today()
    se.set_posting_time = 1

    se.append("items", {
        "item_code": item_code,
        "qty": qty,
        "t_warehouse": "U3-Store - SPP INDIA",
        "uom": "Kg",
        "stock_uom": "Kg",
        "conversion_factor": 1,
        "use_serial_batch_fields": 1,
        "batch_no": test_barcode,
        "spp_batch_number": test_barcode,
        "mix_barcode": test_barcode,
        "barcode_text": test_barcode,
    })

    se.insert(ignore_permissions=True)
    se.submit()
    frappe.db.commit()
    print(f"✅ Material Receipt Submitted: {se.name}")
    print(f"⏳ Waiting for background sync event to fire (5s)...")
    time.sleep(5)
    print(f"✅ Action complete. The console should now have this stock via delta event.")

test_delta_sync()
