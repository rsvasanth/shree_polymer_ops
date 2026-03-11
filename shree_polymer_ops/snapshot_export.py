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

RELEVANT_WAREHOUSES = [
    "U3-Store - SPP INDIA",
    "U3-WIP - SPP INDIA",
    "Compound Inspection - SPP INDIA",
    "Deflashing - SPP INDIA",
]

RELEVANT_ITEM_GROUPS = [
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

    if not RELEVANT_WAREHOUSES or not RELEVANT_ITEM_GROUPS:
        return {"meta": {"record_count": 0}, "batch_records": [], "bin_records": []}

    wh_ph = ", ".join(["%s"] * len(RELEVANT_WAREHOUSES))
    ig_ph = ", ".join(["%s"] * len(RELEVANT_ITEM_GROUPS))
    params = tuple(RELEVANT_WAREHOUSES + RELEVANT_ITEM_GROUPS)

    # 1. Batch-level balances from SLE
    batch_records = frappe.db.sql(f"""
        SELECT
            sle.item_code,
            sle.warehouse,
            sle.batch_no,
            SUM(sle.actual_qty) AS available_qty,
            i.item_name,
            i.item_group,
            i.stock_uom
        FROM `tabStock Ledger Entry` sle
        INNER JOIN `tabItem` i ON i.name = sle.item_code
        WHERE sle.warehouse IN ({wh_ph})
          AND i.item_group IN ({ig_ph})
          AND i.disabled = 0
          AND sle.is_cancelled = 0
          AND sle.batch_no IS NOT NULL AND sle.batch_no != ''
        GROUP BY sle.item_code, sle.warehouse, sle.batch_no
        HAVING SUM(sle.actual_qty) != 0
        ORDER BY sle.item_code, sle.warehouse
    """, params, as_dict=True)

    # 2. SPP / barcode enrichment from Batch master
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

    # 3. Mix barcode from Stock Entry Detail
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

    # 4. Assemble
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

    # 5. Bin summary (no-batch items)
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
    """, params, as_dict=True)

    return {
        "meta": {
            "exported_at":    ts,
            "site":           frappe.local.site,
            "record_count":   len(final),
            "bin_count":      len(bin_records),
            "schema_version": "1.1",
        },
        "batch_records": final,
        "bin_records": [
            {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in r.items()}
            for r in bin_records
        ],
    }
