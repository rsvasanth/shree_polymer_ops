import frappe
import csv
import os

def check_item(item_code):
    item = frappe.db.get_value("Item", item_code, ["name", "disabled", "end_of_life", "is_stock_item"], as_dict=True)
    print(f"DIAG: Item '{item_code}' in DB: {item}")
    if item:
        from frappe.utils import nowdate
        today = nowdate()
        disabled_ok = (item.disabled == 0)
        eol_ok = (item.end_of_life is None or str(item.end_of_life) < "1900-01-01" or str(item.end_of_life) > today)
        print(f"DIAG: disabled_ok={disabled_ok}, eol_ok={eol_ok}, today={today}")
    else:
        print(f"DIAG: Item '{item_code}' NOT FOUND")

def run():
    csv_path = "/home/friday/Desktop/spp-bench/Items (3).csv"
    if not os.path.exists(csv_path):
        print(f"File not found: {csv_path}")
        return

    print(f"--- Processing CSV: {csv_path} (Site: {frappe.local.site}) ---")
    
    # Just check one item first
    check_item("Trial B_75H03")

    with open(csv_path, 'r') as f:
        reader = csv.reader(f)
        lines = list(reader)

    # Headers are at index 2 (line 3)
    # Data starts at index 7 (line 8)
    data_lines = lines[7:]
    
    items_to_receive = []
    for line in data_lines:
        if not line or len(line) < 52:
            continue
            
        item_code = line[4].strip()
        if not item_code:
            continue
            
        qty = float(line[20]) if line[20] else 0
        spp_batch_number = line[17].strip()
        batch_no = line[50].strip()
        mix_barcode = line[51].strip()
        warehouse = line[3].strip() or "U3-Store - SPP INDIA"
        valuation_rate = float(line[29]) if line[29] else 0

        items_to_receive.append({
            "item_code": item_code,
            "qty": qty,
            "batch_no": batch_no,
            "spp_batch_number": spp_batch_number,
            "mix_barcode": mix_barcode,
            "warehouse": warehouse,
            "valuation_rate": valuation_rate
        })

    if not items_to_receive:
        print("No items found to receive.")
        return

    print(f"Found {len(items_to_receive)} items.")
    # 1. Ensure Items and Batches exist
    for row in items_to_receive:
        if not frappe.db.exists("Item", row["item_code"]):
            print(f"Creating missing Item: {row['item_code']}")
            frappe.get_doc({
                "doctype": "Item",
                "item_code": row["item_code"],
                "item_name": row["item_code"],
                "item_group": "Batch", # Fallback
                "is_stock_item": 1,
                "has_batch_no": 1,
                "stock_uom": "Kg",
                "disabled": 0,
                "include_item_in_manufacturing": 1,
                "end_of_life": "2030-01-01"
            }).insert(ignore_permissions=True)
            frappe.db.commit()
        else:
            # Ensure it is enabled and not EOL
            doc = frappe.get_doc("Item", row["item_code"])
            print(f"DEBUG: Item {row['item_code']} disabled={doc.disabled}, eol={doc.end_of_life}")
            
            from frappe.utils import nowdate
            today = nowdate()
            is_eol = doc.end_of_life and str(doc.end_of_life) <= today
            
            if doc.disabled or not doc.include_item_in_manufacturing or is_eol:
                print(f"Updating Item status/EOL: {row['item_code']}")
                doc.disabled = 0
                doc.include_item_in_manufacturing = 1
                doc.end_of_life = "2030-01-01"
                doc.save(ignore_permissions=True)
                frappe.db.commit()
            
        if not frappe.db.exists("Batch", row["batch_no"]):
            print(f"Creating missing Batch: {row['batch_no']} for {row['item_code']}")
            frappe.get_doc({
                "doctype": "Batch",
                "batch_id": row["batch_no"],
                "item": row["item_code"],
                "spp_batch_no": row["spp_batch_number"]
            }).insert(ignore_permissions=True)
            frappe.db.commit()

    # 2. Create Stock Entry
    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Receipt"
    se.company = "SPP"
    se.posting_date = frappe.utils.nowdate()
    se.posting_time = frappe.utils.nowtime()

    for row in items_to_receive:
        se.append("items", {
            "item_code": row["item_code"],
            "t_warehouse": row["warehouse"],
            "qty": row["qty"],
            "uom": "Kg",
            "stock_uom": "Kg",
            "conversion_factor": 1,
            "batch_no": row["batch_no"],
            "spp_batch_number": row["spp_batch_number"],
            "mix_barcode": row["mix_barcode"],
            "basic_rate": row["valuation_rate"],
            "use_serial_batch_fields": 1
        })

    se.insert(ignore_permissions=True)
    print(f"Created Material Receipt: {se.name}")
    se.submit()
    print(f"Submitted Material Receipt: {se.name}")

    frappe.db.commit()

    # 3. Trigger Sync Events
    from shree_polymer_ops.sync_api import process_stock_sync_event
    print("\n--- Processing Sync Events ---")
    
    for row in items_to_receive:
        process_stock_sync_event(
            item_code=row["item_code"],
            warehouse=row["warehouse"],
            batch_no=row["batch_no"],
            spp_batch_number=row["spp_batch_number"],
            mix_barcode=row["mix_barcode"]
        )
    
    frappe.db.commit()
    print("Done.")

if __name__ == "__main__":
    run()
