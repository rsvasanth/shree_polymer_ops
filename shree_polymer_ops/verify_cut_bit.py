import frappe
import json
from shree_polymer_ops.api import validate_cut_bit_asset, submit_cut_bit_transfer

def verify():
    print("--- STARTING MANUAL VERIFICATION ---")
    
    # 1. Check existing assets
    print("Checking for assets...")
    clip = frappe.db.get_value("Sheeting Clip", "CLIP-001", "name")
    bin_asset = frappe.db.get_value("Asset", "BIN-001", "name")
    
    if not clip or not bin_asset:
        print("Fixtures not found. Please run the test suite fixtures first or create them.")
        # Try to run create_fixtures from the test class
        from shree_polymer_ops.tests.test_cut_bit import TestCutBitTransfer
        t = TestCutBitTransfer()
        t.create_fixtures()
        frappe.db.commit()
        print("Fixtures created.")
        clip = "CLIP-001"
        bin_asset = "BIN-001"

    # 2. Test Validation
    print(f"Validating Clip: {clip}")
    res_clip = validate_cut_bit_asset(clip)
    print(f"Clip Validation Result: {json.dumps(res_clip, indent=2)}")

    print(f"Validating Bin: {bin_asset}")
    res_bin = validate_cut_bit_asset(bin_asset)
    print(f"Bin Validation Result: {json.dumps(res_bin, indent=2)}")

    # 3. Test Submission
    if res_clip["status"] == "Success" and res_bin["status"] == "Success":
        payload = {
            "items": [
                {
                    "item_code": res_clip["item_code"],
                    "native_batch_no": res_clip["native_batch_no"],
                    "qty": 1,
                    "asset_id": clip,
                    "mapping_name": res_clip["mapping_name"],
                    "source_warehouse": res_clip["source_warehouse"]
                }
            ]
        }
        print("Submitting transfer for Clip...")
        res_submit = submit_cut_bit_transfer(json.dumps(payload))
        print(f"Submission Result: {json.dumps(res_submit, indent=2)}")
        
        # Verify retirement
        is_retired = frappe.db.get_value("Item Clip Mapping", res_clip["mapping_name"], "is_retired")
        print(f"Mapping {res_clip['mapping_name']} retired: {is_retired}")
    
    print("--- VERIFICATION COMPLETE ---")

if __name__ == "__main__":
    verify()
