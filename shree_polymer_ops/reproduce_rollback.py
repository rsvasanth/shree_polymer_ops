
import frappe
import json

def run():
    print("🔹 Testing Transaction Engine Rollback...")
    
    # Payload that will fail at the second step
    payload = {
        "metadata": {
            "process_name": "Rollback Test",
            "reference_doctype": "User",
            "reference_name": "Administrator" 
        },
        "context": {"test_val": "initial"},
        "sequence": [
            {
                "step_id": "step_1",
                "action": "create_doc",
                "params": {
                    "doctype": "Note",
                    "title": "Rollback Test Mark",
                    "content": "This should be rolled back"
                }
            },
            {
                "step_id": "step_2",
                "action": "call_method",
                "params": {
                    "doctype": "User",
                    "name": "Administrator",
                    "method": "non_existent_method" # This will fail
                }
            }
        ]
    }
    
    from shree_polymer_ops.api import TransactionEngine
    engine = TransactionEngine(payload)
    
    try:
        engine.execute()
    except Exception as e:
        print(f"✅ Caught expected error: {e}")
    
    # Verify if step_1 was rolled back
    if frappe.db.exists("Note", {"title": "Rollback Test Mark"}):
        print("❌ FLAW CONFIRMED: Step 1 Note was NOT rolled back!")
    else:
        print("✅ SUCCESS: Step 1 Note was rolled back.")

if __name__ == "__main__":
    run()
