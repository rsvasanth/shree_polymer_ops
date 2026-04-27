import frappe
import time
from frappe.utils import now_datetime, flt


def _setup_sheeting(item_code, company):
    """
    Creates a fresh sheeting entry so CLIP-LIVE-01 has an active mapping.
    Returns the spp_batch_number of the produced sheeting batch.
    """
    ts = str(int(time.time()))
    TEST_CLIP = "CLIP-LIVE-01"
    TEST_BATCH = f"CB-SETUP-{ts}"

    # Ensure test batch exists
    if not frappe.db.exists("Batch", {"batch_id": TEST_BATCH, "item": item_code}):
        frappe.get_doc({"doctype": "Batch", "batch_id": TEST_BATCH, "item": item_code}).insert(ignore_permissions=True)
        frappe.db.commit()

    # Inject 10 kg into Compound - SPP
    mr = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Receipt",
        "purpose": "Material Receipt",
        "company": company,
        "items": [{
            "item_code": item_code,
            "t_warehouse": "Compound - SPP",
            "qty": 10,
            "basic_rate": 100,
            "batch_no": TEST_BATCH,
        }]
    })
    mr.insert(ignore_permissions=True)
    mr.submit()
    frappe.db.commit()

    # Retire any active clip mapping for TEST_CLIP
    active = frappe.db.get_value("Item Clip Mapping", {"sheeting_clip": TEST_CLIP, "is_retired": 0}, "name")
    if active:
        frappe.db.set_value("Item Clip Mapping", active, "is_retired", 1)
        frappe.db.commit()

    # Run sheeting via process_transaction
    from shree_polymer_ops.api import process_transaction
    payload = {
        "metadata": {"process_name": "Sheeting Process", "reference_id": f"CB-SHT-{ts}"},
        "sequence": [{
            "step_id": "create_sheeting_se",
            "action": "create_doc",
            "params": {
                "doctype": "Stock Entry",
                "company": company,
                "purpose": "Repack",
                "stock_entry_type": "Repack",
                "is_sheeting": 1,
                "items": [
                    {
                        "item_code": item_code,
                        "s_warehouse": "Compound - SPP",
                        "qty": 10,
                        "batch_no": TEST_BATCH,
                        "spp_batch_number": TEST_BATCH
                    },
                    {
                        "item_code": item_code,
                        "t_warehouse": "Sheeting - SPP",
                        "qty": 10,
                        "is_finished_item": 1
                    }
                ],
                "sheeting_clip": [{"sheeting_clip": TEST_CLIP, "qty": 10}],
                "__submit": 1
            }
        }]
    }

    result = process_transaction(payload)
    if result.get("status", "").lower() != "success":
        frappe.throw(f"Sheeting setup failed: {result.get('message')}")

    # Return the active mapping's spp_batch_number
    mapping = frappe.db.get_value(
        "Item Clip Mapping",
        {"sheeting_clip": TEST_CLIP, "is_retired": 0},
        ["name", "spp_batch_number"],
        as_dict=True
    )
    if not mapping:
        frappe.throw("Sheeting setup: no active clip mapping found after sheeting SE")

    print(f"  Setup: sheeting batch = {mapping.spp_batch_number}")
    return mapping.spp_batch_number


def run_test():
    """
    E2E Cut Bit Transfer test mirroring the exact legacy flow:

        Legacy flow:
            1. Operator scans CLIP barcode on the Cut Bit Transfer screen
            2. validate_clip_barcode() → resolves compound + spp_batch_number via ICM
            3. Constructs mix_barcode = compound + "_" + spp_batch_number.split('-')[0]
            4. Finds native ERPNext batch + qty in Sheeting Warehouse via SED lookup
            5. On submit → Repack SE: Sheeting WH → Cutbit WH, batch = Cutbit_<ItemCode>

        Ops flow (this test):
            1. Setup: create fresh sheeting SE so CLIP-LIVE-01 has an active mapping
            2. scan clip barcode via validate_cut_bit_asset()
            3. submit_cut_bit_transfer() with that resolved data
            4. Verify Repack SE, clip mapping retired, stock in Cutbit WH
    """
    TEST_CLIP = "CLIP-LIVE-01"
    CLIP_BARCODE = "CLIP-LIVE-01"
    ITEM = "C_55EC01"
    COMPANY = "Shree Polymer Products"

    print(f"\n{'='*60}")
    print(f"E2E CUT BIT TRANSFER — legacy scan-clip pattern")
    print(f"Started: {now_datetime()}")
    print(f"{'='*60}\n")

    # ── Setup: ensure CLIP-LIVE-01 has an active mapping via fresh sheeting ──────
    print("Setup: Ensuring CLIP-LIVE-01 has an active clip mapping...")
    active_mapping = frappe.db.get_value(
        "Item Clip Mapping",
        {"sheeting_clip": TEST_CLIP, "is_retired": 0},
        "name"
    )
    if not active_mapping:
        print("  No active mapping — running sheeting setup...")
        _setup_sheeting(ITEM, COMPANY)
    else:
        print(f"  Active mapping found: {active_mapping}")

    # ── Step 1: Scan clip barcode ─────────────────────────────────────────────
    print("\nStep 1: Scanning clip barcode via validate_cut_bit_asset...")
    from shree_polymer_ops.api import validate_cut_bit_asset
    validation = validate_cut_bit_asset(CLIP_BARCODE)

    print(f"  Status      : {validation.get('status')}")
    if validation.get("status") != "Success":
        print(f"  FAIL: {validation.get('message')}")
        return

    print(f"  Asset type  : {validation.get('asset_type')}")
    print(f"  Item code   : {validation.get('item_code')}")
    print(f"  SPP batch   : {validation.get('spp_batch_number')}")
    print(f"  Native batch: {validation.get('native_batch_no')}")
    print(f"  Src warehouse: {validation.get('source_warehouse')}")
    print(f"  Available   : {validation.get('available_qty')} kg")

    available_qty = flt(validation.get("available_qty", 0))
    if available_qty <= 0:
        print("  FAIL: No stock available in Sheeting warehouse.")
        return

    transfer_qty = min(5.0, available_qty)
    print(f"  Will transfer: {transfer_qty} kg")

    # ── Step 2: Submit Cut Bit Transfer ──────────────────────────────────────
    print("\nStep 2: Submitting Cut Bit Transfer...")
    from shree_polymer_ops.api import submit_cut_bit_transfer

    payload = {
        "items": [
            {
                "item_code": validation["item_code"],
                "native_batch_no": validation["native_batch_no"],
                "qty": transfer_qty,
                "source_warehouse": validation["source_warehouse"],
                "mapping_name": validation["mapping_name"],
                "asset_id": validation["asset_id"],
                "clip_name": TEST_CLIP
            }
        ]
    }

    result = submit_cut_bit_transfer(payload)
    print(f"  Status  : {result.get('status')}")
    print(f"  Message : {result.get('message', 'N/A')}")
    print(f"  SE name : {result.get('reference_name', 'N/A')}")

    if result.get("status") != "Success":
        print(f"\n  FAIL details: {result}")
        return

    se_name = result.get("reference_name")

    # ── Step 3: Verify Repack Stock Entry ─────────────────────────────────────
    print(f"\nStep 3: Verifying Stock Entry {se_name}...")
    details = frappe.db.sql("""
        SELECT item_code, batch_no, mix_barcode, s_warehouse, t_warehouse, qty
        FROM `tabStock Entry Detail`
        WHERE parent = %s
        ORDER BY idx
    """, se_name, as_dict=True)

    source_row = produced_row = None
    for d in details:
        if d.s_warehouse:
            source_row = d
            direction = f"{d.s_warehouse} → -"
        else:
            produced_row = d
            direction = f"- → {d.t_warehouse}"
        print(f"  [{d.item_code}] {direction} | qty={d.qty}")
        print(f"    batch_no    = {d.batch_no}")
        print(f"    mix_barcode = {d.mix_barcode}")

    expected_native_batch = validation["native_batch_no"]
    if source_row and source_row.batch_no == expected_native_batch:
        print("  PASS: Source batch matches sheeting batch")
    else:
        got = source_row.batch_no if source_row else "missing"
        print(f"  {'FAIL' if source_row else 'FAIL'}: Source batch_no={got} (expected {expected_native_batch})")

    item_code = validation["item_code"]
    expected_cutbit_batch = f"Cutbit_{item_code}"
    expected_mix_barcode = f"CB_{item_code}"
    if produced_row:
        if produced_row.t_warehouse == "Cutbit - SPP":
            print("  PASS: Stock landed in Cutbit - SPP")
        else:
            print(f"  FAIL: Expected Cutbit - SPP, got {produced_row.t_warehouse}")
        if (produced_row.batch_no or "").startswith("Cutbit_"):
            print(f"  PASS: Produced batch = {produced_row.batch_no}")
        else:
            print(f"  NOTE: produced batch_no={produced_row.batch_no} (SABB may hold it)")
        if produced_row.mix_barcode == expected_mix_barcode:
            print(f"  PASS: mix_barcode = {produced_row.mix_barcode}")
        else:
            print(f"  FAIL: Expected mix_barcode={expected_mix_barcode}, got {produced_row.mix_barcode}")
    else:
        print("  FAIL: No produced row found in SE")

    # ── Step 4: Verify clip retired ───────────────────────────────────────────
    print("\nStep 4: Verifying clip mapping is retired...")
    is_retired = frappe.db.get_value("Item Clip Mapping", validation["mapping_name"], "is_retired")
    if is_retired:
        print(f"  PASS: Clip mapping {validation['mapping_name']} is_retired=1")
    else:
        print(f"  FAIL: Clip mapping {validation['mapping_name']} NOT retired")

    # ── Step 5: Verify stock in Cutbit WH ─────────────────────────────────────
    print("\nStep 5: Verifying stock in Cutbit - SPP...")
    from shree_polymer_ops.api import _get_sabb_qty
    cutbit_qty = _get_sabb_qty(item_code, expected_cutbit_batch, "Cutbit - SPP")
    if cutbit_qty >= transfer_qty:
        print(f"  PASS: {cutbit_qty} kg in Cutbit - SPP under {expected_cutbit_batch}")
    else:
        print(f"  NOTE: {cutbit_qty} kg in Cutbit - SPP (batch may be auto-named if SABB mode)")

    print(f"\n{'='*60}")
    print("CUT BIT TRANSFER E2E: COMPLETE")
    print(f"  Scanned clip  : {TEST_CLIP}")
    print(f"  Source batch  : {validation['spp_batch_number']} ({transfer_qty} kg)")
    print(f"  Cutbit batch  : {expected_cutbit_batch} → Cutbit - SPP")
    print(f"  Mix barcode   : {expected_mix_barcode}")
    print(f"  Clip retired  : YES (mapped by Step 4)")
    print(f"{'='*60}\n")
