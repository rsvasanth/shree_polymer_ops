
import frappe
from frappe.utils import generate_hash

def generate_keys():
    user = frappe.get_doc("User", "Administrator")
    
    if not user.api_key:
        user.api_key = generate_hash(length=15)
    
    api_secret = generate_hash(length=15)
    user.api_secret = api_secret
    user.save(ignore_permissions=True)
    frappe.db.commit()
    
    print(f"API_KEY:{user.api_key}")
    print(f"API_SECRET:{api_secret}")

if __name__ == "__main__":
    generate_keys()
