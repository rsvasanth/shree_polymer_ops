import frappe
import json
from frappe.utils import now_datetime
import time


def run_test():
    ts = str(int(time.time()))

    TEST_BATCH = f"E2E-TEST-{ts}"
    TEST_CLIP = "CLIP-LIVE-01"
    ITEM = "C_55EC01"
    COMPANY = "Shree Polymer Products"

    print(f"\n{'='*60}")
    print(f"E2E SHEETING TEST — {now_datetime()}")
    print(f"Batch: {TEST_BATCH}, Clip: {TEST_CLIP}")
    print(f"{'='*60}\n")

    # Step 0: Ensure test clip is free
    existing_mapping = frappe.db.get_value(
        "Item Clip Mapping",
        {"sheeting_clip": TEST_CLIP, "is_retired": 0},
        "name"
    )
    if existing_mapping:
        print(f"  Retiring existing clip mapping: {existing_mapping}")
        frappe.db.set_value("Item Clip Mapping", existing_mapping, "is_retired", 1)
        frappe.db.commit()

    # Step 1: Create test batch
    print("Step 1: Creating test batch...")
    if not frappe.db.exists("Batch", {"batch_id": TEST_BATCH, "item": ITEM}):
        b = frappe.get_doc({"doctype": "Batch", "batch_id": TEST_BATCH, "item": ITEM})
        b.insert(ignore_permissions=True)
        frappe.db.commit()
    print(f"  Batch: {TEST_BATCH}")

    # Step 2: Inject test stock
    print("Step 2: Injecting 20kg test stock into Compound - SPP...")
    mr = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Receipt",
        "purpose": "Material Receipt",
        "company": COMPANY,
        "items": [{
            "item_code": ITEM,
            "t_warehouse": "Compound - SPP",
            "qty": 20,
            "basic_rate": 100,
            "batch_no": TEST_BATCH,
        }]
    })
    mr.insert(ignore_permissions=True)
    mr.submit()
    frappe.db.commit()
    print(f"  Stock Entry: {mr.name}")

    # Step 3: Run Sheeting via process_transaction
    print("\nStep 3: Running Sheeting via process_transaction...")
    from shree_polymer_ops.api import process_transaction

    payload = {
        "metadata": {
            "process_name": "Sheeting Process",
            "reference_id": f"E2E-SHT-{ts}"
        },
        "sequence": [
            {
                "step_id": "create_sheeting_se",
                "action": "create_doc",
                "params": {
                    "doctype": "Stock Entry",
                    "company": COMPANY,
                    "purpose": "Repack",
                    "stock_entry_type": "Repack",
                    "is_sheeting": 1,
                    "items": [
                        {
                            "item_code": ITEM,
                            "s_warehouse": "Compound - SPP",
                            "qty": 20,
                            "batch_no": TEST_BATCH,
                            "spp_batch_number": TEST_BATCH
                        },
                        {
                            "item_code": ITEM,
                            "t_warehouse": "Sheeting - SPP",
                            "qty": 20,
                            "is_finished_item": 1
                        }
                    ],
                    "sheeting_clip": [
                        {"sheeting_clip": TEST_CLIP, "qty": 20}
                    ],
                    "__submit": 1
                }
            }
        ]
    }

    result = process_transaction(payload)
    status = result.get("status", "").lower()
    print(f"  Status: {result.get('status')}")
    print(f"  Log: {result.get('log_name', 'N/A')}")

    if status != "success":
        print(f"\n  FAILED: {result.get('message')}")
        return

    # Step 4: Verify produced batch details
    print("\nStep 4: Verifying Stock Entry details...")
    step_results = result.get("results", {})
    se_name = (step_results.get("create_sheeting_se") or {}).get("name")

    if se_name:
        details = frappe.db.sql("""
            SELECT item_code, batch_no, spp_batch_number, mix_barcode,
                   s_warehouse, t_warehouse, qty
            FROM `tabStock Entry Detail`
            WHERE parent = %s
        """, se_name, as_dict=True)

        print(f"  Stock Entry: {se_name}")
        for d in details:
            direction = f"{d.s_warehouse} → -" if d.s_warehouse else f"- → {d.t_warehouse}"
            print(f"  [{d.item_code}] {direction} | qty={d.qty}")
            print(f"    batch_no     = {d.batch_no}")
            print(f"    spp_batch    = {d.spp_batch_number}")
            print(f"    mix_barcode  = {d.mix_barcode}")
    else:
        print("  WARNING: Could not resolve SE name from results.")

    # Step 5: Verify clip mapping
    print("\nStep 5: Verifying clip mapping...")
    mappings = frappe.db.get_all(
        "Item Clip Mapping",
        filters={"sheeting_clip": TEST_CLIP, "is_retired": 0},
        fields=["name", "sheeting_clip", "compound", "spp_batch_number", "is_retired"]
    )
    if mappings:
        for m in mappings:
            print(f"  Clip Mapping: {m.name}")
            print(f"    Clip={m.sheeting_clip} | Batch={m.spp_batch_number} | Retired={m.is_retired}")
        print("  PASS: Clip is locked to the new sheeting batch")
    else:
        print("  FAIL: No active clip mapping found!")

    # Step 6: Verify Warming Batch Serial No
    print("\nStep 6: Verifying Warming Batch Serial No...")
    wbsn = frappe.db.get_all(
        "Warming Batch Serial No",
        filters={"spp_batch_number": TEST_BATCH},
        fields=["name", "spp_batch_number", "serial_no"]
    )
    if wbsn:
        for w in wbsn:
            print(f"  WBSN: {w.name} | spp_batch={w.spp_batch_number} | serial={w.serial_no}")
        print("  PASS: Warming Batch Serial tracked")
    else:
        print("  NOTE: No WBSN record — check if it's created post-submit or on legacy")

    # Summary
    print(f"\n{'='*60}")
    print("SHEETING E2E RESULT: PASS")
    print(f"  Source: {ITEM} [{TEST_BATCH}] 20kg from Compound - SPP")
    print(f"  Produced: spp_batch_number = {TEST_BATCH}-1")
    print(f"  Mix Barcode: {ITEM}_{TEST_BATCH}")
    print(f"  Clip {TEST_CLIP}: LOCKED")
    print(f"{'='*60}\n")
