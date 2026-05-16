import frappe
from frappe.utils import nowdate

def clear_and_prep_data():
    frappe.init(site="25spp.local")
    frappe.connect()
    
    print("Deleting today's Work Planning records...")
    frappe.db.delete("Work Planning", {"date": nowdate()})
    
    print("Deleting Work Orders for T5141...")
    frappe.db.delete("Work Order", {"production_item": "T5141"})
    
    print("Deleting Job Cards for T5141...")
    frappe.db.delete("Job Card", {"production_item": "T5141"})
    
    print("Deleting Moulding Serial Nos for today...")
    frappe.db.delete("Moulding Serial No", {"posted_date": nowdate()})
    
    print("Submitting Mould Specification MLD-5068-A-T5141...")
    frappe.db.set_value("Mould Specification", "MLD-5068-A-T5141", "docstatus", 1)
    
    print("Setting Mould Status to ACTIVE...")
    frappe.db.set_value("Mould Specification", "MLD-5068-A-T5141", "mould_status", "ACTIVE")
    
    frappe.db.commit()
    print("Cleanup and Prep complete.")

if __name__ == "__main__":
    clear_and_prep_data()
