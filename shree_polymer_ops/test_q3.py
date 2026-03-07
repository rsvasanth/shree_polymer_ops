import frappe
from time import time

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()

    warehouse = "U3-Store - SPP INDIA"
    item_groups = ["Compound", "Master Batch", "Batch", "Finished Product", "Plastisizer", "Rubber", "Carbon", "Chemicals", "Pre-Form", "Chemical"]
    
    print(f"Testing REVISED NATIVE SABB Logic for {warehouse}...")
    start = time()
    
    # We join Bin -> Bundle (indexed on item/warehouse) -> Entry (indexed on parent)
    # This should be much faster than scanning ALL entries by warehouse.
    query = f"""
        SELECT 
            bin.item_code,
            bin.warehouse,
            sbe.batch_no,
            SUM(sbe.qty) as actual_qty
        FROM `tabBin` bin
        INNER JOIN `tabItem` item ON bin.item_code = item.name
        INNER JOIN `tabSerial and Batch Bundle` sabb ON sabb.item_code = bin.item_code AND sabb.warehouse = bin.warehouse AND sabb.docstatus = 1 AND sabb.is_cancelled = 0
        INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sabb.name AND sbe.docstatus = 1
        WHERE 
            bin.warehouse = %s
            AND item.item_group IN ({', '.join(['%s']*len(item_groups))})
            AND item.has_batch_no = 1
            AND item.disabled = 0
            AND bin.actual_qty > 0
        GROUP BY bin.item_code, bin.warehouse, sbe.batch_no
        HAVING SUM(sbe.qty) > 0.0001
    """
    
    result = frappe.db.sql(query, [warehouse] + item_groups, as_dict=True)
    
    print(f"Revised Native took: {time() - start:.2f}s (Returned {len(result)} rows)")
    
    if result:
        print("\nSample Row:", result[0])

