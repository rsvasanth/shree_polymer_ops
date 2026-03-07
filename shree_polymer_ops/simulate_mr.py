import frappe

def execute():
    frappe.init(site="sppmaster.local")
    try:
        frappe.connect()
    except Exception:
        pass

    print("--- Simulating the Bulk Material Receipt (SABB Initial Entry) ---")
    
    frappe.db.sql("DELETE FROM `tabStock Sync Event`")
    frappe.db.commit()
    
    items = [
        {"item_code": "B_6122", "batch_no": "25C05TEST1", "qty": 18.00},
        {"item_code": "FB_6122", "batch_no": "25C05TEST2", "qty": 0.250},
        {"item_code": "B_EH0039", "batch_no": "25C05TEST3", "qty": 18.210},
        {"item_code": "FB_EH0039", "batch_no": "25C05TEST4", "qty": 0.340},
        {"item_code": "B_70103", "batch_no": "25C05TEST5", "qty": 18.500},
        {"item_code": "FB_70103", "batch_no": "25C05TEST6", "qty": 0.450}
    ]
    warehouse = "U3-Store - SPP INDIA"
    
    # Needs actual Batch docs in v15
    for row in items:
        if not frappe.db.exists("Batch", row["batch_no"]):
            frappe.get_doc({
                "doctype": "Batch",
                "batch_id": row["batch_no"],
                "item": row["item_code"]
            }).insert()

    se = frappe.new_doc("Stock Entry")
    se.stock_entry_type = "Material Receipt"
    se.company = "SPP"
    
    for row in items:
        se.append("items", {
            "item_code": row["item_code"],
            "t_warehouse": warehouse,
            "qty": row["qty"],
            "batch_no": row["batch_no"],
            "spp_batch_number": row["batch_no"],
            "mix_barcode": row["batch_no"],
            "use_serial_batch_fields": 1
        })
        
    se.insert()
    print(f"Created Material Receipt: {se.name}")
    se.submit()
    print(f"Submitted Material Receipt: {se.name}")
    frappe.db.commit()

    from shree_polymer_ops.sync_api import process_stock_sync_event
    print("\n--- Processing Async Events (SABB quantity computation) ---")
    
    for row in items:
        process_stock_sync_event(
            item_code=row["item_code"],
            warehouse=warehouse,
            batch_no=row["batch_no"],
            spp_batch_number=row["batch_no"],
            mix_barcode=row["batch_no"]
        )
    frappe.db.commit()
    
    print("\n--- Resulting Stock Sync Events for these batches ---")
    events = frappe.get_all("Stock Sync Event", 
                            filters={"batch_no": ("like", "25C05TEST%")},
                            fields=["name", "item_code", "batch_no", "warehouse", "available_qty"],
                            order_by="creation ASC")
    
    for e in events:
        print(f"Event {e.name}: Item {e.item_code} | Batch {e.batch_no} | Qty {e.available_qty}")
