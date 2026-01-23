
import frappe
import json

def run():
    # Use the most recent Work Order
    latest_wo = frappe.db.get_value("Work Order", {}, "name", order_by="creation desc")
    if not latest_wo:
        print("❌ No Work Orders found")
        return
        
    doc = frappe.get_doc("Work Order", latest_wo)
    print(f"🔹 Work Order: {doc.name}")
    print(f"🔹 Status: {doc.status}")
    print(f"🔹 Docstatus: {doc.docstatus}")
    print(f"🔹 BOM No: {doc.bom_no}")
    
    print("\n🔹 Operations:")
    for op in doc.operations:
        print(f"  - {op.operation} at {op.workstation} (Status: {op.status})")
        
    if not doc.operations:
        print("  (No operations found)")
        
    print("\n🔹 Checking for related Job Cards:")
    job_cards = frappe.get_all("Job Card", filters={"work_order": doc.name}, fields=["name", "operation", "status"])
    for jc in job_cards:
        print(f"  - Job Card: {jc.name}, Operation: {jc.operation}, Status: {jc.status}")
        
    if not job_cards:
        print("  (No job cards found)")

if __name__ == "__main__":
    run()
