import frappe
from time import time

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()

    warehouse = "U3-Store - SPP INDIA"
    item_groups = ["Compound", "Master Batch", "Batch", "Finished Product", "Plastisizer", "Rubber", "Carbon", "Chemicals", "Pre-Form", "Chemical"]
    
    print("Testing ORIGINAL SABB Logic...")
    start = time()
    old = frappe.db.sql(f"""
        SELECT 
            bin.item_code,
            bin.warehouse,
            sbe.batch_no,
            SUM(sbe.qty) as actual_qty
        FROM `tabBin` bin
        INNER JOIN `tabItem` item ON bin.item_code = item.name
        INNER JOIN `tabWarehouse` ware ON bin.warehouse = ware.name
        INNER JOIN `tabSerial and Batch Bundle Entry` sbe ON sbe.warehouse = bin.warehouse AND sbe.docstatus = 1
        INNER JOIN `tabSerial and Batch Bundle` sabb ON sbe.parent = sabb.name AND sabb.item_code = bin.item_code AND sabb.docstatus = 1
        LEFT JOIN `tabBatch` batch ON sbe.batch_no = batch.name
        WHERE 
            bin.warehouse = %s
            AND item.item_group IN ({', '.join(['%s']*len(item_groups))})
            AND item.has_batch_no = 1
            AND item.disabled = 0
            AND sbe.qty > 0
        GROUP BY bin.item_code, bin.warehouse, sbe.batch_no
    """, [warehouse] + item_groups, as_dict=True)
    print(f"Original took: {time() - start:.2f}s (Returned {len(old)} rows)")


    print("\nTesting NEW SABB Logic (Filtering by BIN QTY > 0)...")
    start = time()
    newq = frappe.db.sql(f"""
        SELECT 
            bin.item_code,
            bin.warehouse,
            sbe.batch_no,
            SUM(sbe.qty) as actual_qty
        FROM `tabBin` bin
        INNER JOIN `tabItem` item ON bin.item_code = item.name
        INNER JOIN `tabWarehouse` ware ON bin.warehouse = ware.name
        INNER JOIN `tabSerial and Batch Bundle Entry` sbe ON sbe.warehouse = bin.warehouse AND sbe.docstatus = 1
        INNER JOIN `tabSerial and Batch Bundle` sabb ON sbe.parent = sabb.name AND sabb.item_code = bin.item_code AND sabb.docstatus = 1
        LEFT JOIN `tabBatch` batch ON sbe.batch_no = batch.name
        WHERE 
            bin.warehouse = %s
            AND item.item_group IN ({', '.join(['%s']*len(item_groups))})
            AND item.has_batch_no = 1
            AND item.disabled = 0
            AND bin.actual_qty > 0
        GROUP BY bin.item_code, bin.warehouse, sbe.batch_no
    """, [warehouse] + item_groups, as_dict=True)
    print(f"New (+Bin.qty) took: {time() - start:.2f}s (Returned {len(newq)} rows)")

    
    print("\nTesting NEW SABB Logic (Using Item Batch Stock Balance table)...")
    start = time()
    newq2 = frappe.db.sql(f"""
        SELECT 
            bin.item_code,
            bin.warehouse,
            bsb.batch_no,
            bsb.qty as actual_qty
        FROM `tabBin` bin
        INNER JOIN `tabItem` item ON bin.item_code = item.name
        INNER JOIN `tabWarehouse` ware ON bin.warehouse = ware.name
        INNER JOIN `tabItem Batch Stock Balance` bsb ON bsb.item_code = bin.item_code AND bsb.warehouse = bin.warehouse 
        LEFT JOIN `tabBatch` batch ON bsb.batch_no = batch.name
        WHERE 
            bin.warehouse = %s
            AND item.item_group IN ({', '.join(['%s']*len(item_groups))})
            AND bin.actual_qty > 0
            AND bsb.qty > 0
    """, [warehouse] + item_groups, as_dict=True)
    print(f"New (tabItem Batch Stock Balance) took: {time() - start:.2f}s (Returned {len(newq2)} rows)")

