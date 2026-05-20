# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt
"""Seed the canonical SPP Defect Type master and 5 stage-default Inspection
Templates on the Ops site.

Ops is the master of truth — Console syncs these down via sync_handler.
Source list mirrors smart_screens/quality_inspection_entry/quality_inspection_entry.js
with the two known legacy typos corrected (DIPRESSION → DEPRESSION,
BONDING FALUIRE → BONDING FAILURE).

Idempotent: re-running is a no-op for existing defect codes / template names.
"""

import frappe

# (defect_code, defect_label, defect_alias, defect_category)
DEFECT_TYPES = [
    # The 13 defaults — apply to Line / Patrol / Lot / Incoming
    ("FLOW",                "Flow Mark",              "FL",   "Visual"),
    ("BUBBLE",              "Bubble / Blister",       "BU/BL","Visual"),
    ("CUTMARK",             "Cut Mark",               "CU",   "Visual"),
    ("DEFLASH",             "Deflash",                "DF",   "Visual"),
    ("RIB",                 "Rib",                    "",     "Visual"),
    ("FOREIGN_PARTICLE",    "Foreign Particle",       "FP",   "Visual"),
    ("UNDER_FILL",          "Under Fill",             "UF",   "Visual"),
    ("DEPRESSION",          "Depression",             "DP",   "Visual"),
    ("UNDER_CURE",          "Under Cure",             "UC",   "Functional"),
    ("SURFACE_DEFECT",      "Surface Defect",         "SD",   "Visual"),
    ("OVER_CURE",           "Over Cure / Fast Cure",  "OC",   "Functional"),
    ("BURST_TEAR",          "Burst / Tear",           "",     "Visual"),
    ("BLACK_MARK",          "Black Mark",             "",     "Visual"),

    # 24 additional — Final Visual + per-item override use
    ("TOOL_MARK",           "Tool Mark",              "TL",   "Visual"),
    ("BONDING_FAILURE",     "Bonding Failure",        "BF",   "Functional"),
    ("THREAD",              "Thread",                 "",     "Material"),
    ("OVER_TRIM",           "Over Trim",              "OT",   "Visual"),
    ("MOULD_DAMAGE",        "Mould Damage",           "MD",   "Material"),
    ("WOOD_PARTICLE",       "Wood Particle",          "",     "Material"),
    ("WASHER_VISIBLE",      "Washer Visible",         "WV",   "Visual"),
    ("DISPERS_PROBLEM",     "Dispersion Problem",     "DP2",  "Material"),
    ("THK_UNDERSIZE",       "Thickness Undersize",    "",     "Dimensional"),
    ("THK_OVERSIZE",        "Thickness Oversize",     "",     "Dimensional"),
    ("ID_UNDERSIZE",        "ID Undersize",           "",     "Dimensional"),
    ("ID_OVERSIZE",         "ID Oversize",            "",     "Dimensional"),
    ("OD_UNDERSIZE",        "OD Undersize",           "",     "Dimensional"),
    ("OD_OVERSIZE",         "OD Oversize",            "",     "Dimensional"),
    ("IMPRESSION_MARK",     "Impression Mark",        "IM",   "Visual"),
    ("WELD_LINE",           "Weld Line",              "",     "Visual"),
    ("BEND",                "Bend",                   "",     "Dimensional"),
    ("PIN_HOLE",            "Pin Hole",               "",     "Visual"),
    ("BACKRIND",            "Backrind",               "",     "Visual"),
    ("BONDING_BUBBLE",      "Bonding Bubble",         "",     "Functional"),
    ("PARTING_LINE_CUTMARK","Parting Line Cut Mark",  "",     "Visual"),
    ("MOULD_RUST",          "Mould Rust",             "",     "Material"),
    ("STAIN",               "Stain Issue",            "",     "Visual"),
    ("STRETCH_TEST",        "Stretch Test",           "",     "Functional"),
]

DEFAULT_MOULDING_DEFECTS = [
    "FLOW", "BUBBLE", "CUTMARK", "DEFLASH", "RIB", "FOREIGN_PARTICLE",
    "UNDER_FILL", "DEPRESSION", "UNDER_CURE", "SURFACE_DEFECT",
    "OVER_CURE", "BURST_TEAR", "BLACK_MARK",
]

FINAL_VISUAL_DEFECTS = DEFAULT_MOULDING_DEFECTS + [
    "BONDING_FAILURE", "MOULD_DAMAGE", "OVER_TRIM", "PIN_HOLE", "BEND",
    "MOULD_RUST", "BACKRIND", "BONDING_BUBBLE", "STAIN", "STRETCH_TEST",
    "WELD_LINE", "THREAD", "PARTING_LINE_CUTMARK", "IMPRESSION_MARK",
]

STAGE_TEMPLATES = [
    ("Line Inspection — Default",         "Line Inspection",         DEFAULT_MOULDING_DEFECTS),
    ("Patrol Inspection — Default",       "Patrol Inspection",       DEFAULT_MOULDING_DEFECTS),
    ("Lot Inspection — Default",          "Lot Inspection",          DEFAULT_MOULDING_DEFECTS),
    ("Incoming Inspection — Default",     "Incoming Inspection",     DEFAULT_MOULDING_DEFECTS),
    ("Final Visual Inspection — Default", "Final Visual Inspection", FINAL_VISUAL_DEFECTS),
]


def execute():
    if not frappe.db.table_exists("SPP Defect Type"):
        print("  [seed_spp_defect_types_and_templates] DocType tables missing — skipping.")
        return

    # 1. Seed defect type masters
    created_d, skipped_d = 0, 0
    for code, label, alias, category in DEFECT_TYPES:
        if frappe.db.exists("SPP Defect Type", code):
            skipped_d += 1
            continue
        frappe.get_doc({
            "doctype": "SPP Defect Type",
            "defect_code": code,
            "defect_label": label,
            "defect_alias": alias,
            "defect_category": category,
            "is_active": 1,
        }).insert(ignore_permissions=True)
        created_d += 1

    # 2. Seed stage-default templates
    created_t, skipped_t = 0, 0
    for template_name, inspection_type, defect_codes in STAGE_TEMPLATES:
        if frappe.db.exists("SPP Inspection Template", template_name):
            skipped_t += 1
            continue

        existing = [d for d in defect_codes if frappe.db.exists("SPP Defect Type", d)]
        missing = set(defect_codes) - set(existing)
        if missing:
            print(f"  [seed_spp_defect_types_and_templates] WARN — template "
                  f"{template_name!r} missing defects: {sorted(missing)} (will skip those rows)")

        frappe.get_doc({
            "doctype": "SPP Inspection Template",
            "template_name": template_name,
            "inspection_type": inspection_type,
            "item_code": None,
            "is_active": 1,
            "is_default_for_inspection_type": 1,
            "defects": [{"defect_type": code} for code in existing],
        }).insert(ignore_permissions=True)
        created_t += 1

    frappe.db.commit()
    print(f"  [seed_spp_defect_types_and_templates] "
          f"defect_types: created={created_d} skipped={skipped_d} | "
          f"templates: created={created_t} skipped={skipped_t}")
