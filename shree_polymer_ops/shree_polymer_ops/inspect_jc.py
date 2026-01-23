
import frappe
import json

def run():
    name = "PO-JOB289982"
    if not frappe.db.exists("Job Card", name):
        print(f"❌ Job Card {name} not found")
        return
        
    doc = frappe.get_doc("Job Card", name)
    print(f"🔹 Job Card: {doc.name}")
    
    for field in doc.meta.get_table_fields():
        fieldname = field.fieldname
        print(f"\n🔹 Child Table: {fieldname}")
        children = doc.get(fieldname)
        if not children:
            print("  (Empty)")
            continue
            
        for idx, d in enumerate(children):
            print(f"  [{idx}] Type: {type(d)}")
            if isinstance(d, str):
                print(f"  !!! STRING DETECTED: {d}")
            else:
                print(f"  [{idx}] Docname: {d.name if hasattr(d, 'name') else 'N/A'}")

if __name__ == "__main__":
    run()
