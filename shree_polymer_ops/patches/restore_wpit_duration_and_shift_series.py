# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt
"""Restore the legacy duration-based Work Plan Item Target model on Ops.

The earlier `fix_work_plan_item_target_shift_link` patch tried to convert
`shift_type` from a duration string ("8:00:00") into a Link to Shift Type, and
made `shift_series` a `fetch_from: shift_type.job_card_naming_series`. Two
problems followed on Ops:

  1. Ops's Shift Type never had the `job_card_naming_series` custom field, so the
     fetch crashed every get_doc/save with "Unknown column 'job_card_naming_series'".
  2. The conversion mapped each duration to a Shift Type by *start_time* — but a
     duration ("8:00:00") is not a start time, so it matched nothing and blanked
     all ~688 rows.

This restores the legacy design (matches the master site, sppmaster):
  - `Shift Type` keeps the series master field `job_card_naming_series`
    (X/Y/Z/U/V/W) — Ops owns the masters.
  - `Work Plan Item Target.shift_type` holds the shift DURATION (Select); the
    planned-qty lookup keys the target on it. The 688 production durations are
    restored from the bundled map.

Idempotent: re-running re-applies the same values.
"""

import json
import os

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def _load(filename):
    path = os.path.join(os.path.dirname(__file__), "data", filename)
    with open(path) as f:
        return json.load(f)


def execute():
    # 1. Shift Type series master field (Ops owns the series, like legacy).
    if frappe.db.exists("DocType", "Shift Type"):
        create_custom_fields(
            {
                "Shift Type": [
                    {
                        "fieldname": "job_card_naming_series",
                        "label": "Job Card Naming Series",
                        "fieldtype": "Select",
                        "options": "\nX\nY\nZ\nU\nV\nW",
                        "insert_after": "enable_auto_attendance",
                    }
                ]
            },
            ignore_validate=True,
        )
        for name, series in _load("shift_series_map.json").items():
            if frappe.db.exists("Shift Type", name):
                frappe.db.set_value(
                    "Shift Type", name, "job_card_naming_series", series, update_modified=False
                )

    # 2. Restore Work Plan Item Target durations (shift_type = the duration).
    if frappe.db.exists("DocType", "Work Plan Item Target"):
        durations = _load("wpit_durations.json")
        restored = 0
        for name, duration in durations.items():
            if frappe.db.exists("Work Plan Item Target", name):
                # db.set_value = direct UPDATE (no get_doc), so it is safe even
                # before the doctype change is fully reconciled.
                frappe.db.set_value(
                    "Work Plan Item Target", name, "shift_type", duration, update_modified=False
                )
                restored += 1
        frappe.db.commit()
        print(f"Work Plan Item Target durations restored: {restored}/{len(durations)}")
