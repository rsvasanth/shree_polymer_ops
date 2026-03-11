"""
Create Material Receipt Stock Entry on spp15.local (Legacy Site)
Uses exact items, batches, mix barcodes, and SPP batch numbers from factory CSV (2026-03-11).
All items go to U3-Store - SPP INDIA.
"""
import frappe
from frappe.utils import nowdate, nowtime

ITEMS = [
    {"item_code": "B_6122",   "qty": 18.5,  "batch_no": "B_6122/26/03/11/001",   "spp_batch_no": "226C11X01", "mix_barcode": "226C11X01", "valuation_rate": 375.4773495},
    {"item_code": "FB_6122",  "qty": 0.4,   "batch_no": "FB_6122/26/03/11/001",  "spp_batch_no": "226C11X02", "mix_barcode": "226C11X02", "valuation_rate": 144611.4256},
    {"item_code": "B_70103",  "qty": 18.9,  "batch_no": "B_70103/26/03/11/001",  "spp_batch_no": "226C11X03", "mix_barcode": "226C11X03", "valuation_rate": 169.1457475},
    {"item_code": "FB_70103", "qty": 0.44,  "batch_no": "FB_70103/26/03/11/001", "spp_batch_no": "226C11X04", "mix_barcode": "226C11X04", "valuation_rate": 1885.830031},
    {"item_code": "B_70104",  "qty": 18.7,  "batch_no": "B_70104/26/03/11/001",  "spp_batch_no": "226C11X05", "mix_barcode": "226C11X05", "valuation_rate": 135.1329542},
    {"item_code": "FB_70104", "qty": 0.45,  "batch_no": "FB_70104/26/03/11/001", "spp_batch_no": "226C11X06", "mix_barcode": "226C11X06", "valuation_rate": 5791.347034},
    {"item_code": "B_60103",  "qty": 19.5,  "batch_no": "B_60103/26/03/11/001",  "spp_batch_no": "226C11X07", "mix_barcode": "226C11X07", "valuation_rate": 0},
    {"item_code": "FB_60103", "qty": 0.5,   "batch_no": "FB_60103/26/03/11/001", "spp_batch_no": "226C11X08", "mix_barcode": "226C11X08", "valuation_rate": 29392.83026},
    {"item_code": "B_70253",  "qty": 21.2,  "batch_no": "B_70253/26/03/11/001",  "spp_batch_no": "226C11X09", "mix_barcode": "226C11X09", "valuation_rate": 7039.376035},
    {"item_code": "FB_70253", "qty": 0.41,  "batch_no": "FB_70253/26/03/11/001", "spp_batch_no": "226C11X10", "mix_barcode": "226C11X10", "valuation_rate": 6520830},
    {"item_code": "B_7025",   "qty": 21.0,  "batch_no": "B_7025/26/03/11/001",   "spp_batch_no": "226C11X11", "mix_barcode": "226C11X11", "valuation_rate": 2027.10517},
    {"item_code": "FB_7025",  "qty": 0.45,  "batch_no": "FB_7025/26/03/11/001",  "spp_batch_no": "226C11X12", "mix_barcode": "226C11X12", "valuation_rate": 16738.73962},
    {"item_code": "FB_6040",  "qty": 5.2,   "batch_no": "FB_6040/26/03/11/001",  "spp_batch_no": "226C11X13", "mix_barcode": "226C11X13", "valuation_rate": 358.1862745},
    {"item_code": "FB_7040",  "qty": 5.5,   "batch_no": "FB_7040/26/03/11/001",  "spp_batch_no": "226C11X14", "mix_barcode": "226C11X14", "valuation_rate": 375.8209709},
]

WAREHOUSE = "U3-Store - SPP INDIA"

def run():
    print(f"\n{'='*60}")
    print(f"Creating Material Receipt on: {frappe.local.site}")
    print(f"{'='*60}\n")

    company = frappe.db.get_single_value("Global Defaults", "default_company") or "SPP INDIA"
    print(f"Company: {company}")

    # Step 1: Ensure all items and batches exist
    for row in ITEMS:
        ic = row["item_code"]
        bn = row["batch_no"]

        # Check / enable item
        if not frappe.db.exists("Item", ic):
            print(f"  [!] Item missing, creating: {ic}")
            frappe.get_doc({
                "doctype": "Item",
                "item_code": ic,
                "item_name": ic,
                "item_group": "Batch",
                "is_stock_item": 1,
                "has_batch_no": 1,
                "stock_uom": "Kg",
                "disabled": 0,
                "include_item_in_manufacturing": 1,
                "end_of_life": "2030-01-01"
            }).insert(ignore_permissions=True)
            frappe.db.commit()
            print(f"  [+] Created item: {ic}")
        else:
            item_doc = frappe.get_doc("Item", ic)
            needs_save = False
            if item_doc.disabled:
                item_doc.disabled = 0
                needs_save = True
            if not item_doc.has_batch_no:
                item_doc.has_batch_no = 1
                needs_save = True
            if needs_save:
                item_doc.save(ignore_permissions=True)
                frappe.db.commit()
                print(f"  [~] Updated item flags: {ic}")
            else:
                print(f"  [✓] Item OK: {ic}")

        # Check / create batch
        if not frappe.db.exists("Batch", bn):
            print(f"  [!] Batch missing, creating: {bn}")
            batch_doc = frappe.new_doc("Batch")
            batch_doc.batch_id = bn
            batch_doc.item = ic
            # Set SPP batch fields if they exist
            if frappe.get_meta("Batch").has_field("spp_batch_no"):
                batch_doc.spp_batch_no = row["spp_batch_no"]
            batch_doc.insert(ignore_permissions=True)
            frappe.db.commit()
            print(f"  [+] Created batch: {bn}")
        else:
            print(f"  [✓] Batch OK: {bn}")

    # Step 2: Detect if site uses SABB (v15+) or legacy batch_no
    has_sabb = bool(frappe.db.table_exists("Serial and Batch Bundle"))
    print(f"\n  Site uses SABB: {has_sabb}")

    # Step 3: Build the Stock Entry
    print(f"\n--- Creating Stock Entry ---")
    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Receipt"
    se.company = company
    se.posting_date = nowdate()
    se.posting_time = nowtime()

    for row in ITEMS:
        item_row = {
            "item_code":         row["item_code"],
            "t_warehouse":       WAREHOUSE,
            "qty":               row["qty"],
            "uom":               "Kg",
            "stock_uom":         "Kg",
            "conversion_factor": 1,
            "basic_rate":        row["valuation_rate"],
        }

        # Set batch and SPP fields based on what the site supports
        if has_sabb:
            # v15 site: don't set batch_no directly (SABB will handle it)
            item_row["batch_no"] = row["batch_no"]
            item_row["use_serial_batch_fields"] = 1
        else:
            # Legacy site: set batch_no directly
            item_row["batch_no"] = row["batch_no"]

        # Custom SPP fields (safe - use hasattr pattern)
        meta = frappe.get_meta("Stock Entry Detail")
        if meta.has_field("spp_batch_number"):
            item_row["spp_batch_number"] = row["spp_batch_no"]
        if meta.has_field("mix_barcode"):
            item_row["mix_barcode"] = row["mix_barcode"]

        se.append("items", item_row)

    se.insert(ignore_permissions=True)
    print(f"  [+] Inserted: {se.name}")

    try:
        se.submit()
        frappe.db.commit()
        print(f"  [✓] Submitted: {se.name}")
    except Exception as e:
        print(f"  [!] Submit failed: {str(e)}")
        raise

    print(f"\n{'='*60}")
    print(f"Done! Stock Entry: {se.name}")
    print(f"{'='*60}\n")
