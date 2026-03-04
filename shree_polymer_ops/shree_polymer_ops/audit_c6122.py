import frappe
import json

def audit_c6122():
    frappe.connect()
    item_code = "C_6122"
    warehouse = "Compound Inspection - SPP INDIA"
    
    output = []
    output.append(f"Audit for {item_code} in {warehouse}")
    
    # 1. Total Bin Qty
    bin_data = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, ["actual_qty", "name"], as_dict=True)
    output.append(f"Bin: {bin_data}")
    
    # 2. SLEs with Batch
    sle_batched = frappe.db.sql(f"""
        SELECT batch_no, SUM(actual_qty) as qty, COUNT(*) as count
        FROM `tabStock Ledger Entry`
        WHERE item_code = '{item_code}' AND warehouse = '{warehouse}'
          AND is_cancelled = 0 AND batch_no IS NOT NULL AND batch_no != ''
        GROUP BY batch_no
    """, as_dict=True)
    output.append("\nSLE Batched:")
    output.append(json.dumps(sle_batched, indent=2))
    
    # 3. SLEs without Batch but with SABB
    sle_sabb = frappe.db.sql(f"""
        SELECT sle.name, sle.serial_and_batch_bundle, SUM(sle.actual_qty) as qty
        FROM `tabStock Ledger Entry` sle
        WHERE sle.item_code = '{item_code}' AND sle.warehouse = '{warehouse}'
          AND sle.is_cancelled = 0 AND (sle.batch_no IS NULL OR sle.batch_no = '')
          AND (sle.serial_and_batch_bundle IS NOT NULL AND sle.serial_and_batch_bundle != '')
        GROUP BY sle.name
    """, as_dict=True)
    output.append("\nSLE with SABB (should have no batch in SLE):")
    output.append(json.dumps(sle_sabb, indent=2))
    
    # 4. Check SABB Entries for those SLEs
    if sle_sabb:
        bundles = [s.serial_and_batch_bundle for s in sle_sabb]
        sabb_entries = frappe.db.sql(f"""
            SELECT parent, batch_no, qty
            FROM `tabSerial and Batch Entry`
            WHERE parent IN ({", ".join(["'"+b+"'" for b in bundles])})
        """, as_dict=True)
        output.append("\nSABB Entries:")
        output.append(json.dumps(sabb_entries, indent=2))
        
    # 5. Check for Batch records
    batch_names = [s.batch_no for s in sle_batched]
    batches = frappe.get_all("Batch", filters={"name": ["in", batch_names]}, fields=["name", "barcode_text", "spp_batch_no"])
    output.append("\nBatch Master Records:")
    output.append(json.dumps(batches, indent=2))

    with open("/tmp/audit_c6122.txt", "w") as f:
        f.write("\n".join(output))

if __name__ == "__main__":
    audit_c6122()
