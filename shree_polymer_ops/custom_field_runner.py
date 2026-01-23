
import frappe

def run():
    print("🔹 Creating Custom Field 'reference_id' for Work Order...")
    
    if not frappe.db.exists("Custom Field", {"dt": "Work Order", "fieldname": "reference_id"}):
        frappe.get_doc({
            "doctype": "Custom Field",
            "dt": "Work Order",
            "fieldname": "reference_id",
            "label": "Reference ID",
            "fieldtype": "Data",
            "insert_after": "naming_series",
            "permlevel": 0,
            "owner": "Administrator"
        }).insert(ignore_permissions=True)
        frappe.db.commit()
        print("✅ Custom Field 'reference_id' created successfully.")
    else:
        print("ℹ️ Custom Field 'reference_id' already exists.")

if __name__ == "__main__":
    run()
