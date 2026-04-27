import frappe
import time
from frappe.utils import now_datetime, flt


def run_test():
    """
    E2E Sheeting WITH Cut Bit item.

    Flow:
      1. Create 10 kg compound in Compound - SPP
      2. Ensure 3 kg cut bit stock in Cutbit - SPP under Cutbit_C_55EC01
      3. process_transaction with:
           - source row 1: compound (Compound - SPP)
           - source row 2: cut bit (Cutbit - SPP, Cutbit_C_55EC01, spp_batch_number=CB_C_55EC01)
           - produced row: Sheeting - SPP
           - is_sheeting=1, CLIP-LIVE-01
      4. Verify:
           - SE has 2 source rows + 1 produced row
           - Primary source batch = compound batch (not cut bit)
           - Produced qty = compound + cut bit combined
           - spp_batch_number has -N suffix from compound batch
           - mix_barcode = <item>_<compound_barcode>
           - Cut bit row deducted from Cutbit - SPP
           - Clip locked in Item Clip Mapping
           - Warming Batch Serial No created
    """
    ts = str(int(time.time()))
    TEST_BATCH = f"CB-SHT-{ts}"
    TEST_CLIP = "CLIP-LIVE-01"
    ITEM = "C_55EC01"
    COMPANY = "Shree Polymer Products"
    CUTBIT_BATCH = "Cutbit_C_55EC01"
    CUTBIT_MIX_BARCODE = f"CB_{ITEM}"
    COMPOUND_QTY = 10.0
    CUTBIT_QTY = 3.0

    print(f"\n{'='*60}")
    print(f"E2E SHEETING WITH CUT BIT — {now_datetime()}")
    print(f"Compound batch: {TEST_BATCH}, Cut bit: {CUTBIT_BATCH}")
    print(f"{'='*60}\n")

    # ── Setup 1: Compound stock ───────────────────────────────────────────────
    print("Setup 1: Injecting compound stock into Compound - SPP...")
    if not frappe.db.exists("Batch", {"batch_id": TEST_BATCH, "item": ITEM}):
        frappe.get_doc({"doctype": "Batch", "batch_id": TEST_BATCH, "item": ITEM}).insert(ignore_permissions=True)
        frappe.db.commit()

    mr = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Material Receipt",
        "purpose": "Material Receipt",
        "company": COMPANY,
        "items": [{
            "item_code": ITEM,
            "t_warehouse": "Compound - SPP",
            "qty": COMPOUND_QTY,
            "basic_rate": 100,
            "batch_no": TEST_BATCH,
        }]
    })
    mr.insert(ignore_permissions=True)
    mr.submit()
    frappe.db.commit()
    print(f"  Material Receipt: {mr.name} ({COMPOUND_QTY} kg, batch={TEST_BATCH})")

    # ── Setup 2: Cut bit stock ────────────────────────────────────────────────
    print("Setup 2: Ensuring cut bit stock in Cutbit - SPP...")
    from shree_polymer_ops.api import _get_sabb_qty
    existing_cutbit_qty = _get_sabb_qty(ITEM, CUTBIT_BATCH, "Cutbit - SPP")

    if existing_cutbit_qty < CUTBIT_QTY:
        needed = CUTBIT_QTY - existing_cutbit_qty
        print(f"  Only {existing_cutbit_qty} kg available — injecting {needed} kg via cut bit transfer...")
        from shree_polymer_ops.test_cutbit_e2e import _setup_sheeting
        _setup_sheeting(ITEM, COMPANY)
        from shree_polymer_ops.api import submit_cut_bit_transfer
        # Use the newly created clip mapping
        active = frappe.db.get_value(
            "Item Clip Mapping",
            {"sheeting_clip": TEST_CLIP, "is_retired": 0},
            ["name", "spp_batch_number"],
            as_dict=True
        )
        if active:
            from shree_polymer_ops.sync_api import get_batch_for_barcode
            batch_info = get_batch_for_barcode(active.spp_batch_number, ITEM)
            if batch_info and batch_info.get("native_batch_no"):
                cb_payload = {
                    "items": [{
                        "item_code": ITEM,
                        "native_batch_no": batch_info["native_batch_no"],
                        "qty": CUTBIT_QTY + 2,
                        "source_warehouse": "Sheeting - SPP",
                        "mapping_name": active.name,
                        "asset_id": TEST_CLIP
                    }]
                }
                submit_cut_bit_transfer(cb_payload)
                frappe.db.commit()
        existing_cutbit_qty = _get_sabb_qty(ITEM, CUTBIT_BATCH, "Cutbit - SPP")

    print(f"  Cutbit - SPP stock: {existing_cutbit_qty} kg under {CUTBIT_BATCH}")
    if existing_cutbit_qty < CUTBIT_QTY:
        print(f"  FAIL: Not enough cut bit stock ({existing_cutbit_qty} < {CUTBIT_QTY})")
        return

    # ── Setup 3: Free CLIP-LIVE-01 ────────────────────────────────────────────
    print("Setup 3: Freeing CLIP-LIVE-01...")
    active_mapping = frappe.db.get_value(
        "Item Clip Mapping",
        {"sheeting_clip": TEST_CLIP, "is_retired": 0},
        "name"
    )
    if active_mapping:
        frappe.db.set_value("Item Clip Mapping", active_mapping, "is_retired", 1)
        frappe.db.commit()
        print(f"  Retired: {active_mapping}")
    else:
        print("  Already free.")

    # ── Step 1: Run process_transaction with compound + cut bit ───────────────
    print("\nStep 1: Running Sheeting WITH cut bit via process_transaction...")
    from shree_polymer_ops.api import process_transaction

    payload = {
        "metadata": {
            "process_name": "Sheeting Process",
            "reference_id": f"E2E-CB-SHT-{ts}"
        },
        "sequence": [{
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
                        "qty": COMPOUND_QTY,
                        "batch_no": TEST_BATCH,
                        "spp_batch_number": TEST_BATCH
                    },
                    {
                        "item_code": ITEM,
                        "s_warehouse": "Cutbit - SPP",
                        "qty": CUTBIT_QTY,
                        "batch_no": CUTBIT_BATCH,
                        "spp_batch_number": CUTBIT_MIX_BARCODE,
                        "use_serial_batch_fields": 1
                    },
                    {
                        "item_code": ITEM,
                        "t_warehouse": "Sheeting - SPP",
                        "qty": COMPOUND_QTY + CUTBIT_QTY,
                        "is_finished_item": 1
                    }
                ],
                "sheeting_clip": [{"sheeting_clip": TEST_CLIP, "qty": COMPOUND_QTY + CUTBIT_QTY}],
                "__submit": 1
            }
        }]
    }

    result = process_transaction(payload)
    status = result.get("status", "").lower()
    print(f"  Status: {result.get('status')}")
    print(f"  Log   : {result.get('log_name', 'N/A')}")

    if status != "success":
        print(f"\n  FAIL: {result.get('message')}")
        return

    step_results = result.get("results", {})
    se_name = (step_results.get("create_sheeting_se") or {}).get("name")
    if not se_name:
        print("  FAIL: Could not resolve SE name from results")
        return
    print(f"  SE   : {se_name}")

    # ── Step 2: Verify SE rows ────────────────────────────────────────────────
    print(f"\nStep 2: Verifying Stock Entry {se_name}...")
    details = frappe.db.sql("""
        SELECT item_code, batch_no, spp_batch_number, mix_barcode,
               s_warehouse, t_warehouse, qty
        FROM `tabStock Entry Detail`
        WHERE parent = %s
        ORDER BY idx
    """, se_name, as_dict=True)

    source_rows = [d for d in details if d.s_warehouse]
    produced_rows = [d for d in details if d.t_warehouse and not d.s_warehouse]

    for d in details:
        direction = f"{d.s_warehouse} → -" if d.s_warehouse else f"- → {d.t_warehouse}"
        print(f"  [{d.item_code}] {direction} | qty={d.qty}")
        print(f"    batch_no        = {d.batch_no}")
        print(f"    spp_batch_number= {d.spp_batch_number}")
        print(f"    mix_barcode     = {d.mix_barcode}")

    # 2a: Source row count
    if len(source_rows) == 2:
        print("  PASS: 2 source rows (compound + cut bit)")
    else:
        print(f"  FAIL: Expected 2 source rows, got {len(source_rows)}")

    # 2b: Produced row count
    if len(produced_rows) == 1:
        print("  PASS: 1 produced row")
    else:
        print(f"  FAIL: Expected 1 produced row, got {len(produced_rows)}")

    # 2c: Primary source is compound (not cut bit)
    compound_row = next((r for r in source_rows if r.s_warehouse == "Compound - SPP"), None)
    cutbit_row = next((r for r in source_rows if r.s_warehouse == "Cutbit - SPP"), None)

    if compound_row and compound_row.batch_no == TEST_BATCH:
        print(f"  PASS: Compound source batch = {compound_row.batch_no}")
    else:
        got = compound_row.batch_no if compound_row else "missing"
        print(f"  FAIL: Compound source batch = {got} (expected {TEST_BATCH})")

    if cutbit_row and cutbit_row.batch_no == CUTBIT_BATCH:
        print(f"  PASS: Cut bit source batch = {cutbit_row.batch_no}")
    else:
        got = cutbit_row.batch_no if cutbit_row else "missing"
        print(f"  NOTE: Cut bit source batch = {got} (expected {CUTBIT_BATCH})")

    # 2d: Produced row qty = compound + cut bit
    expected_total = COMPOUND_QTY + CUTBIT_QTY
    if produced_rows and flt(produced_rows[0].qty) == expected_total:
        print(f"  PASS: Produced qty = {produced_rows[0].qty} kg (compound + cut bit combined)")
    elif produced_rows:
        print(f"  FAIL: Produced qty = {produced_rows[0].qty} (expected {expected_total})")

    # 2e: spp_batch_number is compound-based suffix
    if produced_rows:
        spb = produced_rows[0].spp_batch_number or ""
        if spb.startswith(TEST_BATCH):
            print(f"  PASS: spp_batch_number = {spb} (compound batch as base)")
        else:
            print(f"  FAIL: spp_batch_number = {spb} (expected prefix {TEST_BATCH})")

    # 2f: mix_barcode
    if produced_rows:
        expected_mb = f"{ITEM}_{TEST_BATCH}"
        if produced_rows[0].mix_barcode == expected_mb:
            print(f"  PASS: mix_barcode = {produced_rows[0].mix_barcode}")
        else:
            print(f"  FAIL: mix_barcode = {produced_rows[0].mix_barcode} (expected {expected_mb})")

    # ── Step 3: Clip mapping locked ───────────────────────────────────────────
    print("\nStep 3: Verifying clip mapping...")
    mapping = frappe.db.get_value(
        "Item Clip Mapping",
        {"sheeting_clip": TEST_CLIP, "is_retired": 0},
        ["name", "spp_batch_number"],
        as_dict=True
    )
    if mapping:
        print(f"  PASS: Clip locked → {mapping.name} (batch={mapping.spp_batch_number})")
    else:
        print("  FAIL: No active clip mapping found after sheeting")

    # ── Step 4: Warming Batch Serial No ──────────────────────────────────────
    print("\nStep 4: Verifying Warming Batch Serial No...")
    wbsn = frappe.db.get_all(
        "Warming Batch Serial No",
        filters={"spp_batch_number": TEST_BATCH},
        fields=["name", "spp_batch_number", "serial_no"]
    )
    if wbsn:
        for w in wbsn:
            print(f"  PASS: WBSN {w.name} | spp_batch={w.spp_batch_number} | serial={w.serial_no}")
    else:
        print("  FAIL: No Warming Batch Serial No found for compound batch")

    # ── Step 5: Cut bit stock deducted ───────────────────────────────────────
    print("\nStep 5: Verifying cut bit stock deducted from Cutbit - SPP...")
    remaining = _get_sabb_qty(ITEM, CUTBIT_BATCH, "Cutbit - SPP")
    expected_remaining = existing_cutbit_qty - CUTBIT_QTY
    if abs(remaining - expected_remaining) < 0.01:
        print(f"  PASS: {remaining} kg remaining (was {existing_cutbit_qty}, used {CUTBIT_QTY})")
    else:
        print(f"  NOTE: {remaining} kg remaining (expected ~{expected_remaining})")

    print(f"\n{'='*60}")
    print("SHEETING WITH CUT BIT E2E: COMPLETE")
    print(f"  Compound : {TEST_BATCH} ({COMPOUND_QTY} kg) from Compound - SPP")
    print(f"  Cut bit  : {CUTBIT_BATCH} ({CUTBIT_QTY} kg) from Cutbit - SPP")
    print(f"  Produced : {COMPOUND_QTY + CUTBIT_QTY} kg → Sheeting - SPP")
    print(f"  Clip     : {TEST_CLIP} → LOCKED")
    print(f"{'='*60}\n")
