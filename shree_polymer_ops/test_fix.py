
import frappe
import json
import os

def run():
    payload_path = "/Users/alphaworkz/frappe-bench/final_transaction_payload.json"
    
    if not os.path.exists(payload_path):
        print(f"❌ Payload file not found: {payload_path}")
        return

    with open(payload_path, "r") as f:
        payload = json.load(f)

    # We want to test the Stock Entry step specifically
    # In the payload sequence, find the create_stock_entry step
    # We'll simulate its creation manually with set_missing_values()
    
    # Identify the params for Stock Entry
    se_params = None
    for step in payload.get("sequence", []):
        if step.get("action") == "create_doc" and step.get("params", {}).get("doctype") == "Stock Entry":
            se_params = step.get("params")
            break
    
    if not se_params:
        print("❌ Stock Entry step not found in sequence")
        return

    # Mock the work_order reference if it exists in placeholders
    # In our test environment, we might need a real WO or just skip it
    # But wait, the error happened during submit.
    
    # Let's try to create a Stock Entry with set_missing_values()
    print("🔹 Testing Stock Entry creation with set_missing_values()...")
    
    # Remove metadata/placeholders that won't resolve here
    # Since this is a manual test, we'll just use dummy values where needed
    
    se_data = se_params.copy()
    se_data.pop("__submit", None)
    
    # Resolve simple placeholders if any (like {{config.company}})
    # For now, let's just assume we have good enough data in the file
    
    try:
        # We need to resolve {{create_work_order.name}} if it's there
        # Let's just create a dummy WO first if needed or use an existing one
        
        # Actually, let's just run the TransactionEngine with a fix locally
        # But for reproduction, let's do it manually:
        
        # Clean the items - they have placeholders like {{stock_entry_data.items}} 
        # but in final_transaction_payload.json they should be resolved?
        # No, TransactionEngine resolves them.
        
        # Let's use the USER_CONTEXT directly to build resolved params
        from shree_polymer_ops.api import TransactionEngine
        engine = TransactionEngine(payload)
        
        # Simulate execution only up to Stock Entry
        # We'll need create_work_order and fetch_job_card results
        
        # To simplify, let's just use the RESOLVED values if they were in the log?
        # No, let's just fix the api.py and run the api_test.py again.
        
        print("💡 Plan: Modify shree_polymer_ops/api.py to call set_missing_values() and retry.")
        
    except Exception as e:
        print(f"❌ Test failed: {e}")

if __name__ == "__main__":
    run()
