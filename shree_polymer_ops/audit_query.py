import frappe
import json

def audit_full_snapshot_query():
    frappe.connect()
    item_code = "C_6122"
    warehouse = "Compound Inspection - SPP INDIA"
    
    # Part 1: Legacy SLE Batches
    query1 = f"""
        SELECT 
            bin.item_code, bin.warehouse, sle.actual_qty as actual_qty, batch.name as batch_no
        FROM `tabBin` bin
        INNER JOIN `tabItem` item ON bin.item_code = item.name
        INNER JOIN `tabStock Ledger Entry` sle ON sle.item_code = bin.item_code AND sle.warehouse = bin.warehouse
        LEFT JOIN `tabBatch` batch ON sle.batch_no = batch.name AND item.has_batch_no = 1
        WHERE 
            bin.item_code = '{item_code}' AND bin.warehouse = '{warehouse}'
            AND item.has_batch_no = 1
            AND sle.batch_no IS NOT NULL AND sle.batch_no != ''
            AND sle.is_cancelled = 0
    """
    
    # Part 2: Modern v15 SABB Batches
    query2 = f"""
        SELECT 
            bin.item_code, bin.warehouse, sbe.qty as actual_qty, sbe.batch_no as batch_no
        FROM `tabBin` bin
        INNER JOIN `tabItem` item ON bin.item_code = item.name
        INNER JOIN `tabStock Ledger Entry` sle ON sle.item_code = bin.item_code AND sle.warehouse = bin.warehouse
        INNER JOIN `tabSerial and Batch Bundle` sabb ON sle.serial_and_batch_bundle = sabb.name
        INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sabb.name
        WHERE 
            bin.item_code = '{item_code}' AND bin.warehouse = '{warehouse}'
            AND item.has_batch_no = 1
            AND (sle.batch_no IS NULL OR sle.batch_no = '')
            AND sle.is_cancelled = 0
    """

    res1 = frappe.db.sql(query1, as_dict=1)
    res2 = frappe.db.sql(query2, as_dict=1)
    
    print(f"--- Part 1: Legacy SLE Batches for {item_code} ---")
    print(json.dumps(res1, indent=2))
    
    print(f"\n--- Part 2: Modern v15 SABB Batches for {item_code} ---")
    print(json.dumps(res2, indent=2))

if __name__ == "__main__":
    audit_full_snapshot_query()
