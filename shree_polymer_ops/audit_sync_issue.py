import frappe
import json

def run_audit():
    item_code = 'C_6122'
    warehouse = 'Compound Inspection - SPP INDIA'
    
    # 1. Check SLEs
    query = f"""
        SELECT 
            batch_no, 
            serial_and_batch_bundle,
            SUM(actual_qty) as qty, 
            COUNT(*) as count 
        FROM `tabStock Ledger Entry` 
        WHERE item_code = '{item_code}' 
          AND warehouse = '{warehouse}' 
          AND is_cancelled = 0 
        GROUP BY batch_no, serial_and_batch_bundle
    """
    sle_data = frappe.db.sql(query, as_dict=True)
    print("--- SLE Aggregation ---")
    print(json.dumps(sle_data, indent=2))
    
    # 2. Check SBEs for SLEs with bundles
    bundles = [r.serial_and_batch_bundle for r in sle_data if r.serial_and_batch_bundle]
    if bundles:
        sbe_data = frappe.db.sql(f"""
            SELECT parent, batch_no, qty
            FROM `tabSerial and Batch Entry`
            WHERE parent IN ({", ".join(["'"+b+"'" for b in bundles])})
        """, as_dict=True)
        print("\n--- SBE Data (for bundles) ---")
        print(json.dumps(sbe_data, indent=2))
    
    # 3. Check Bins
    bins = frappe.get_all("Bin", filters={"item_code": item_code, "warehouse": warehouse}, fields=["actual_qty", "name"])
    print("\n--- Bin Data ---")
    print(json.dumps(bins, indent=2))

    # 4. Check Batch Master
    batch_no = 'C_6122/26/03/03/001'
    batch = frappe.get_all('Batch', filters={'name': batch_no}, fields=['name', 'barcode_text', 'barcode', 'spp_batch_no'])
    print("\n--- Batch Master ---")
    print(json.dumps(batch, indent=2))
    
    # 5. Check Stock Entry Detail
    sed = frappe.db.sql(f"SELECT parent, mix_barcode, spp_batch_number, batch_no FROM `tabStock Entry Detail` WHERE batch_no='{batch_no}' AND docstatus=1", as_dict=True)
    print("\n--- Stock Entry Detail ---")
    print(json.dumps(sed, indent=2))

if __name__ == "__main__":
    run_audit()
