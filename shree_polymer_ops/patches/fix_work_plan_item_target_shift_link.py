"""Migrate Work Plan Item Target.shift_type from time-string values to Shift Type links.

Before this fix:
  - `shift_type` was a Select field storing free text such as "08:00:00",
    "12:00:00", "8:30:00". Production data contained ~688 rows like this.
  - `shift_series` declared `fetch_from: shift_type.job_card_naming_series`
    which only works when `shift_type` is a Link — so the fetch was silently
    broken and shift_series was either NULL or stale.
  - The Work Planning controller compensated with
    `WHERE shift_type = X OR shift_type = self.shift_time` — a workaround
    for the schema bug.

After:
  - `shift_type` is a Link to "Shift Type".
  - This patch maps each stored time-string to a Shift Type whose `start_time`
    matches (HH:MM:SS). When multiple Shift Types share the same start_time
    the patch picks the first by name and logs the others for manual review.
  - Rows whose stored value cannot be matched are blanked and logged so the
    operator can fix them by hand — preferable to wrongly mapping data.
"""

import frappe


def execute():
    if not frappe.db.exists("DocType", "Work Plan Item Target"):
        return
    if not frappe.db.exists("DocType", "Shift Type"):
        return

    rows = frappe.db.sql(
        """SELECT name, shift_type
           FROM `tabWork Plan Item Target`
           WHERE shift_type IS NOT NULL AND shift_type <> ''""",
        as_dict=True,
    )
    if not rows:
        return

    # Build a {start_time_str -> [Shift Type name]} index.
    shift_index = {}
    for st in frappe.db.sql(
        """SELECT name, start_time FROM `tabShift Type`""", as_dict=True
    ):
        key = _normalise_time(st.get("start_time"))
        if not key:
            continue
        shift_index.setdefault(key, []).append(st.name)

    mapped = 0
    blanked = 0
    ambiguous = []
    unmatched = []

    for row in rows:
        key = _normalise_time(row.shift_type)
        if not key:
            unmatched.append(row.name)
            blanked += 1
            frappe.db.set_value(
                "Work Plan Item Target", row.name, "shift_type", None,
                update_modified=False,
            )
            continue

        candidates = shift_index.get(key) or []
        if not candidates:
            unmatched.append((row.name, row.shift_type))
            blanked += 1
            frappe.db.set_value(
                "Work Plan Item Target", row.name, "shift_type", None,
                update_modified=False,
            )
            continue

        pick = sorted(candidates)[0]
        if len(candidates) > 1:
            ambiguous.append((row.name, row.shift_type, candidates, pick))

        frappe.db.set_value(
            "Work Plan Item Target", row.name, "shift_type", pick,
            update_modified=False,
        )
        mapped += 1

    frappe.db.commit()

    summary = (
        f"Work Plan Item Target shift_type migration: "
        f"mapped={mapped}, blanked={blanked}, ambiguous_picks={len(ambiguous)}"
    )
    if ambiguous:
        summary += "\n\nAmbiguous picks (same start_time on multiple Shift Types):\n"
        for name, old, options, pick in ambiguous[:50]:
            summary += f"  {name}: {old!r} -> {pick} (also matched: {options})\n"
    if unmatched:
        summary += "\n\nUnmatched rows (shift_type blanked, needs manual entry):\n"
        for entry in unmatched[:50]:
            summary += f"  {entry}\n"

    frappe.log_error(
        title="fix_work_plan_item_target_shift_link summary",
        message=summary,
    )


def _normalise_time(value):
    """Return HH:MM:SS string regardless of whether value is timedelta/time/str."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    # Drop microseconds, normalise leading zeros: "8:00:00" -> "08:00:00"
    s = s.split(".")[0]
    parts = s.split(":")
    if len(parts) == 2:
        parts.append("00")
    if len(parts) != 3:
        return None
    try:
        h, m, sec = (int(p) for p in parts)
    except ValueError:
        return None
    return f"{h:02d}:{m:02d}:{sec:02d}"
