import frappe
import json

def execute():
    # Find any SABB entry to understand the schema
    sbe = frappe.db.sql("""
        SELECT 
            sbe.name as sbe_name, 
            sbe.parent as sabb_name, 
            sbe.qty, 
            sbe.batch_no,
            sabb.item_code,
            sabb.warehouse,
            sabb.voucher_type
        FROM `tabSerial and Batch Entry` sbe
        JOIN `tabSerial and Batch Bundle` sabb ON sbe.parent = sabb.name
        WHERE sabb.docstatus = 1
        LIMIT 2
    """, as_dict=True)

    print("SBE Entries Sample:")
    print(json.dumps(sbe, indent=2, default=str))

    if not sbe:
        print("No SABB entries found in local DB.")
        return

    # Now let's test get_batch_qty on one of them
    from erpnext.stock.get_item_details import get_batch_qty
    b = sbe[0]
    
    print(f"\nTesting get_batch_qty for {b.batch_no} / {b.warehouse} / {b.item_code}:")
    try:
        qty = get_batch_qty(b.batch_no, b.warehouse, b.item_code)
        print("Standard Frappe get_batch_qty returned:", qty)
    except Exception as e:
        print("Error calling get_batch_qty:", e)

