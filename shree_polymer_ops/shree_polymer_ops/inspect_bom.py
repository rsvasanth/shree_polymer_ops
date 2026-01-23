
import frappe

def run():
    bom_no = "BOM-C_EH0039-009"
    if not frappe.db.exists("BOM", bom_no):
        print(f"❌ BOM {bom_no} not found")
        return
        
    print(f"🔹 BOM: {bom_no}")
    ops = frappe.get_all("BOM Operation", filters={"parent": bom_no}, fields=["operation", "workstation"])
    for op in ops:
        print(f"  - Operation: {op.operation}, Workstation: {op.workstation}")
        
    if not ops:
        print("  (No operations found in BOM)")

if __name__ == "__main__":
    run()
