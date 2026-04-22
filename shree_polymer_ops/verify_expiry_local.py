import frappe
from frappe.utils import add_to_date, nowdate, getdate
from shree_polymer_ops.api import TransactionEngine

def verify():
    # Setup test data
    item_code = 'TEST-EXP-FIX'
    batch_no = 'BATCH-FIX-VERIFY-02'
    wh = 'Finished Goods - SPP'
    
    # 1. Ensure Item has shelf life
    if not frappe.db.exists("Item", item_code):
        frappe.get_doc({
            "doctype": "Item",
            "item_code": item_code,
            "item_group": "All Item Groups",
            "stock_uom": "Kg",
            "has_batch_no": 1,
            "shelf_life_in_days": 15
        }).insert()
    else:
        frappe.db.set_value("Item", item_code, "shelf_life_in_days", 15)
        
    # 2. Setup Batch WITHOUT expiry date
    if frappe.db.exists("Batch", batch_no):
        frappe.delete_doc("Batch", batch_no)
        
    mfg_date = nowdate()
    frappe.get_doc({
        "doctype": "Batch",
        "item_code": item_code,
        "batch_id": batch_no,
        "manufacturing_date": mfg_date,
        "expiry_date": None
    }).insert()
    
    # 3. Test Engine
    engine = TransactionEngine()
    engine.impacted_keys.add((item_code, wh, batch_no))
    balances = engine._fetch_impacted_balances()
    result = next((b for b in balances if b["batch_no"] == batch_no), None)
    
    print("\n--- FALLBACK EXPIRY VERIFICATION ---")
    if result:
        expected = getdate(add_to_date(mfg_date, days=15))
        actual = getdate(result["batch_expiry"])
        print(f"Expected (Today + 15): {expected}")
        print(f"Actual Return from API: {actual}")
        if expected == actual:
            print("PASSED ✅")
        else:
            print("FAILED ❌")
    else:
        print("FAILED: No balance entry found ❌")
    
    frappe.db.rollback()

if __name__ == "__main__":
    verify()
