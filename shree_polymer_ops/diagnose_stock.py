import frappe
from frappe.utils import flt

def run_diagnostics():
    wh = "U3-Store - SPP INDIA"
    items = ["B_6023", "MB_6023"]
    
    results = {}
    for item_code in items:
        # 1. Total Bin Qty
        bin_data = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": wh}, ["actual_qty", "reserved_qty"], as_dict=True) or {}
        
        # 2. Sum of Sle Qty (Total)
        sle_total = frappe.db.get_value("Stock Ledger Entry", {"item_code": item_code, "warehouse": wh, "is_cancelled": 0}, "SUM(actual_qty)") or 0
        
        # 3. Batch specific totals
        batches = frappe.db.sql("""
            SELECT batch_no, SUM(actual_qty) as qty 
            FROM `tabStock Ledger Entry` 
            WHERE item_code = %s AND warehouse = %s AND is_cancelled = 0 
            GROUP BY batch_no
        """, (item_code, wh), as_dict=True)
        
        # 4. Any entries with NULL batch?
        null_batch_sle = frappe.db.get_value("Stock Ledger Entry", {"item_code": item_code, "warehouse": wh, "batch_no": ["is", "not set"], "is_cancelled": 0}, "SUM(actual_qty)") or 0
        
        results[item_code] = {
            "bin": bin_data,
            "sle_total": flt(sle_total),
            "batches": batches,
            "null_batch_sum": flt(null_batch_sle)
        }
    
    import json
    print(json.dumps(results, indent=2))

if __name__ == "__main__":
    frappe.connect()
    try:
        run_diagnostics()
    finally:
        frappe.destroy()
