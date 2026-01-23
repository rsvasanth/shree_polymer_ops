
import frappe
import json
import os

def run():
    payload_path = "/Users/alphaworkz/frappe-bench/final_transaction_payload.json"
    
    if not os.path.exists(payload_path):
        print(f"❌ Payload file not found: {payload_path}")
        return

    print(f"🔹 Loading payload from {payload_path}...")
    with open(payload_path, "r") as f:
        payload = json.load(f)

    # Ensure Employee exists
    emp_id = "HR-EMP-00611"
    if not frappe.db.exists("Employee", emp_id):
        print(f"🔹 Creating missing employee {emp_id}...")
        frappe.get_doc({
            "doctype": "Employee",
            "employee": emp_id,
            "employee_name": "Test Operator",
            "status": "Active",
            "company": "SPP"
        }).insert(ignore_permissions=True)
        frappe.db.commit()

    print("🔹 Executing process_transaction directly...")
    try:
        from shree_polymer_ops.api import process_transaction
        result = process_transaction(payload)
        
        print("\n✅ Transaction executed successfully!")
        print(json.dumps(result, indent=2))
        
        # Save response
        with open("/Users/alphaworkz/frappe-bench/ops_direct_response.json", "w") as f:
            json.dump(result, f, indent=2)
            
    except Exception as e:
        print(f"\n❌ Execution failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run()
