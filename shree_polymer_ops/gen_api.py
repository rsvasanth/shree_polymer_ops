
import frappe
from frappe.utils.password import update_password

def run():
    user = frappe.get_doc("User", "Administrator")
    api_key = frappe.generate_hash(length=15)
    api_secret = frappe.generate_hash(length=15)
    
    user.api_key = api_key
    user.api_secret = api_secret
    user.save(ignore_permissions=True)
    frappe.db.commit()
    
    print(f"API_KEY:{api_key}")
    print(f"API_SECRET:{api_secret}")

if __name__ == "__main__":
    run()
