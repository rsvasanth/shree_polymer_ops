"""
Offline Snapshot Export — Shree Polymer Ops
============================================
Provides both:
  1. Web API endpoint (browser download) — @frappe.whitelist
  2. bench execute command — run()

Web usage:
  GET /api/method/shree_polymer_ops.snapshot_export.generate_web_snapshot
  → Browser downloads console_snapshot_<timestamp>.json.gz

bench usage:
  bench --site sppmaster.local execute shree_polymer_ops.snapshot_export.run
"""

import frappe
import json
import gzip
import os
from frappe.utils import now_datetime

from shree_polymer_ops.sync_api import get_relevant_warehouses

DEFAULT_ITEM_GROUPS = [
    "Compound", "Master Batch", "Batch", "Finished Product",
    "Plastisizer", "Rubber", "Carbon", "Chemicals",
    "Pre-Form", "Chemical", "Products", "Mat",
]


@frappe.whitelist()
def generate_web_snapshot():
    """
    Web endpoint — returns the snapshot as a browser-downloadable .json.gz file.

    Usage: Open in browser / trigger via fetch():
        GET /api/method/shree_polymer_ops.snapshot_export.generate_web_snapshot

    The Console dashboard can link to this URL directly for a one-click download.
    """
    ts = now_datetime().strftime("%Y%m%d_%H%M%S")
    snapshot = _build_snapshot(ts)

    payload_bytes = json.dumps(snapshot, default=str).encode("utf-8")
    compressed = gzip.compress(payload_bytes)

    filename = f"console_snapshot_{ts}.json.gz"

    frappe.response["filename"] = filename
    frappe.response["filecontent"] = compressed
    frappe.response["type"] = "download"
    frappe.response["content_type"] = "application/gzip"


@frappe.whitelist()
def get_snapshot_info():
    """
    Returns metadata about what the snapshot would contain (record counts, size estimate).
    Used by the Frappe page to show a preview before the user downloads.
    Does NOT stream the file — just queries counts.
    """
    import sys

    ts = now_datetime().strftime("%Y%m%d_%H%M%S")
    snapshot = _build_snapshot(ts)

    # Estimate compressed size
    payload_bytes = json.dumps(snapshot, default=str).encode("utf-8")
    compressed = gzip.compress(payload_bytes)
    size_kb = round(len(compressed) / 1024, 1)

    return {
        "meta": snapshot["meta"],
        "size_kb": size_kb,
        "filename": f"console_snapshot_{ts}.json.gz",
    }


def run(output_path=None):

    """
    bench execute entry point — writes to a local file.

    bench --site sppmaster.local execute shree_polymer_ops.snapshot_export.run
    bench --site sppmaster.local execute shree_polymer_ops.snapshot_export.run \\
        --kwargs '{"output_path": "/tmp/snapshot.json.gz"}'
    """
    ts = now_datetime().strftime("%Y%m%d_%H%M%S")
    output_path = output_path or f"/tmp/console_snapshot_{ts}.json.gz"

    print(f"\n{'='*60}")
    print(f"Console Offline Snapshot Export")
    print(f"Site   : {frappe.local.site}")
    print(f"Output : {output_path}")
    print(f"{'='*60}\n")

    snapshot = _build_snapshot(ts)

    payload_bytes = json.dumps(snapshot, default=str).encode("utf-8")
    with gzip.open(output_path, "wb") as f:
        f.write(payload_bytes)

    size_kb = os.path.getsize(output_path) / 1024
    print(f"\n✅ Snapshot exported!")
    print(f"   Records : {snapshot['meta']['record_count']}")
    print(f"   File    : {output_path}")
    print(f"   Size    : {size_kb:.1f} KB compressed")
    print(f"\n📋 Web import URL on Console:")
    print(f"   POST /api/method/shree_polymer_console.snapshot_import.import_web_snapshot")
    print(f"   (attach this file as multipart field 'snapshot_file')")
    print(f"{'='*60}\n")
    return output_path


# ─────────────────────────────────────────────────────────────────────────────
# Core data builder (shared by both web and bench paths)
# ─────────────────────────────────────────────────────────────────────────────

def _build_snapshot(ts=None):
    ts = ts or now_datetime().strftime("%Y%m%d_%H%M%S")

    # Step 1: Discover and expand warehouses (same as sync_api.get_full_stock_snapshot)
    warehouses = get_relevant_warehouses()
    item_groups = DEFAULT_ITEM_GROUPS

    if not warehouses:
        return {"meta": {"record_count": 0}, "batch_records": [], "bin_records": []}

    # Expand group warehouses to leaf children
    wh_placeholders = ", ".join(["%s"] * len(warehouses))
    group_check = frappe.db.sql(f"""
        SELECT name FROM `tabWarehouse`
        WHERE name IN ({wh_placeholders}) AND is_group = 1
    """, tuple(warehouses), as_dict=True)
    group_names = {row.name for row in group_check}

    if group_names:
        non_group = [w for w in warehouses if w not in group_names]
        gp_placeholders = ", ".join(["%s"] * len(group_names))
        children = frappe.db.sql(f"""
            SELECT name FROM `tabWarehouse`
            WHERE parent_warehouse IN ({gp_placeholders})
              AND is_group = 0 AND disabled = 0
        """, tuple(group_names), as_dict=True)
        warehouses = non_group + [c.name for c in children]

    if not warehouses:
         return {"meta": {"record_count": 0}, "batch_records": [], "bin_records": []}

    wh_ph = ", ".join(["%s"] * len(warehouses))
    ig_ph = ", ".join(["%s"] * len(item_groups))
    wh_list = list(warehouses)
    ig_list = list(item_groups)
    hybrid_params = tuple(wh_list + ig_list + wh_list + ig_list)
    single_params = tuple(wh_list + ig_list)

    # 2. Hybrid Batch-level balances (Aggregates from both Legacy SLE and v15 SABB tables)
    query = f"""
        SELECT 
            data.item_code,
            data.warehouse,
            data.batch_no,
            SUM(data.actual_qty) AS available_qty,
            data.item_name,
            data.item_group,
            data.stock_uom
        FROM (
            -- A. Modern v15 SABB Entries
            SELECT 
                sle.item_code,
                sle.warehouse,
                sbe.batch_no,
                sbe.qty as actual_qty,
                i.item_name,
                i.item_group,
                i.stock_uom
            FROM `tabStock Ledger Entry` sle
            INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sle.serial_and_batch_bundle
            INNER JOIN `tabItem` i ON i.name = sle.item_code
            WHERE sle.warehouse IN ({wh_ph})
              AND i.item_group IN ({ig_ph})
              AND i.disabled = 0
              AND sle.docstatus = 1 AND sle.is_cancelled = 0
              AND sle.has_batch_no = 1

            UNION ALL

            -- B. Legacy SLE Entries
            SELECT 
                sle.item_code,
                sle.warehouse,
                sle.batch_no,
                sle.actual_qty as actual_qty,
                i.item_name,
                i.item_group,
                i.stock_uom
            FROM `tabStock Ledger Entry` sle
            INNER JOIN `tabItem` i ON i.name = sle.item_code
            WHERE sle.warehouse IN ({wh_ph})
              AND i.item_group IN ({ig_ph})
              AND i.disabled = 0
              AND sle.docstatus = 1 AND sle.is_cancelled = 0
              AND sle.batch_no IS NOT NULL AND sle.batch_no != ''
        ) data
        GROUP BY data.item_code, data.warehouse, data.batch_no
        HAVING SUM(data.actual_qty) != 0
        ORDER BY data.item_code, data.warehouse
    """
    batch_records = frappe.db.sql(query, hybrid_params, as_dict=True)

    # 3. SPP / barcode enrichment from Batch master
    batch_meta = frappe.get_meta("Batch")
    has_spp = batch_meta.has_field("spp_batch_no")
    has_bar = batch_meta.has_field("barcode")

    batch_map = {}
    if batch_records:
        batch_names = list({r.batch_no for r in batch_records})
        if batch_names:
            bn_ph = ", ".join(["%s"] * len(batch_names))
            spp_sel = ("spp_batch_no," if has_spp else "") + ("barcode," if has_bar else "")
            rows = frappe.db.sql(
                f"SELECT name, {spp_sel} name as _name FROM `tabBatch` WHERE name IN ({bn_ph})",
                tuple(batch_names), as_dict=True
            )
            for r in rows:
                batch_map[r.name] = r

    # 4. Mix barcode from Stock Entry Detail
    sed_meta = frappe.get_meta("Stock Entry Detail")
    has_mix = sed_meta.has_field("mix_barcode")
    has_spp_num = sed_meta.has_field("spp_batch_number")
    mix_map = {}
    if batch_records and has_mix:
        batch_names = list({r.batch_no for r in batch_records})
        if batch_names:
            bn_ph = ", ".join(["%s"] * len(batch_names))
            extra = "spp_batch_number," if has_spp_num else ""
            mix_rows = frappe.db.sql(f"""
                SELECT batch_no, mix_barcode, {extra} item_code
                FROM `tabStock Entry Detail`
                WHERE batch_no IN ({bn_ph})
                  AND mix_barcode IS NOT NULL AND mix_barcode != ''
                  AND docstatus = 1
                ORDER BY creation DESC
            """, tuple(batch_names), as_dict=True)
            seen = set()
            for r in mix_rows:
                if r.batch_no not in seen:
                    mix_map[r.batch_no] = r
                    seen.add(r.batch_no)

    # 5. Assemble
    final = []
    for r in batch_records:
        b = batch_map.get(r.batch_no, {})
        m = mix_map.get(r.batch_no, {})
        spp_batch_no = b.get("spp_batch_no") or m.get("spp_batch_number") or r.batch_no
        mix_barcode  = m.get("mix_barcode") or b.get("barcode") or spp_batch_no
        final.append({
            "item_code":     r.item_code,
            "item_name":     r.item_name,
            "item_group":    r.item_group,
            "stock_uom":     r.stock_uom,
            "warehouse":     r.warehouse,
            "batch_no":      r.batch_no,
            "spp_batch_no":  spp_batch_no,
            "mix_barcode":   mix_barcode,
            "available_qty": float(r.available_qty or 0),
        })

    # 6. Bin summary (no-batch items)
    bin_records = frappe.db.sql(f"""
        SELECT bin.item_code, bin.warehouse,
               bin.actual_qty, bin.reserved_qty, bin.projected_qty, bin.valuation_rate,
               i.item_name, i.item_group, i.stock_uom
        FROM `tabBin` bin
        INNER JOIN `tabItem` i ON i.name = bin.item_code
        WHERE bin.warehouse IN ({wh_ph})
          AND i.item_group IN ({ig_ph})
          AND i.disabled = 0
          AND bin.actual_qty != 0
        ORDER BY bin.item_code, bin.warehouse
    """, single_params, as_dict=True)

    return {
        "meta": {
            "exported_at":    ts,
            "site":           frappe.local.site,
            "record_count":   len(final),
            "bin_count":      len(bin_records),
            "schema_version": "1.2",
        },
        "batch_records": final,
        "bin_records": [
            {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in r.items()}
            for r in bin_records
        ],
    }

