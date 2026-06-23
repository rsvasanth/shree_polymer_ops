# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt

"""Finishing (P -> F) Ops-side helpers.

PDIR is the terminal finishing step and the only P -> F conversion. Besides the
stock movement, the factory wants the manufacturing record closed: a Work Order
for the finished item with its BOM operations, and dummy (zero-time) job-card
completions for the operations that were tracked via the Console finishing
screens rather than as Ops job cards (mirrors the legacy Lot Resource Tagging
'update_job_cards' pattern).

Invoked from the PDIR_ENTRY process template via the engine's call_function
action (see ALLOWED_FUNCTIONS / _call_function in api.py).
"""

import frappe
from frappe.utils import flt, now


@frappe.whitelist()
def pdir_manufacture(item, good_qty, p_batch, f_batch, source_warehouse, fg_warehouse,
                     company=None, lot=None):
    """Create the PDIR Work Order + dummy job cards + Manufacture stock entry.

    Good qty: consume p_batch from source_warehouse (F1-Inspection), produce
    f_batch into fg_warehouse (F1-Store), against a Work Order whose BOM-operation
    job cards are dummy-completed so the order can close.

    Idempotent on f_batch: if a submitted Manufacture SE already produced f_batch,
    returns it without re-running.
    """
    good_qty = flt(good_qty, 3)
    if not item or good_qty <= 0:
        return {"status": "skipped", "reason": "no good qty"}

    # Idempotency: already manufactured this F-batch?
    existing_se = frappe.db.sql(
        """SELECT sed.parent FROM `tabStock Entry Detail` sed
           JOIN `tabStock Entry` se ON se.name = sed.parent
           WHERE sed.batch_no = %s AND sed.is_finished_item = 1
             AND se.docstatus = 1 AND se.purpose = 'Manufacture' LIMIT 1""",
        (f_batch,),
    )
    if existing_se:
        return {"status": "success", "stock_entry": existing_se[0][0], "was_idempotent": True}

    company = company or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")

    # 1. Default active BOM for the finished item
    bom_no = frappe.db.get_value("BOM", {"item": item, "is_active": 1, "is_default": 1}, "name")

    work_order = None
    if bom_no:
        try:
            wo = frappe.get_doc({
                "doctype": "Work Order",
                "production_item": item,
                "qty": good_qty,
                "bom_no": bom_no,
                "company": company,
                "fg_warehouse": fg_warehouse,
                "wip_warehouse": source_warehouse,
                "use_multi_level_bom": 0,
                "skip_transfer": 1,
            })
            if hasattr(wo, "set_work_order_operations"):
                wo.set_work_order_operations()
            wo.insert(ignore_permissions=True)
            wo.submit()  # creates job cards (one per BOM operation)
            work_order = wo.name
            _dummy_complete_job_cards(wo.name, good_qty, lot or p_batch)
        except Exception:
            # WO/job-card setup is for traceability — never let it block the
            # P->F stock movement. The Manufacture SE still runs below.
            frappe.log_error(title="PDIR Work Order setup failed", message=frappe.get_traceback())
            work_order = None

    # 2. Manufacture stock entry (consume P, produce F)
    se = frappe.get_doc({
        "doctype": "Stock Entry",
        "stock_entry_type": "Manufacture",
        "purpose": "Manufacture",
        "company": company,
        "work_order": work_order,
        "fg_completed_qty": good_qty,
        "items": [
            {
                "item_code": item, "s_warehouse": source_warehouse, "t_warehouse": None,
                "qty": good_qty, "transfer_qty": good_qty, "uom": "Kg", "stock_uom": "Kg",
                "conversion_factor": 1, "is_finished_item": 0, "allow_zero_valuation_rate": 1,
                "use_serial_batch_fields": 1, "batch_no": p_batch,
            },
            {
                "item_code": item, "s_warehouse": None, "t_warehouse": fg_warehouse,
                "qty": good_qty, "transfer_qty": good_qty, "uom": "Kg", "stock_uom": "Kg",
                "conversion_factor": 1, "is_finished_item": 1, "allow_zero_valuation_rate": 1,
                "use_serial_batch_fields": 1, "batch_no": f_batch,
            },
        ],
    })
    se.insert(ignore_permissions=True)
    se.submit()
    return {"status": "success", "stock_entry": se.name, "work_order": work_order}


def _dummy_complete_job_cards(work_order, qty, batch_code):
    """Dummy-complete every job card of the work order (zero elapsed time).

    Mirrors legacy update_job_cards: sets a from==to time log and forces
    docstatus=1, bypassing the normal job-card validation (the real work was
    tracked on the Console finishing screens, not as Ops job cards).
    """
    rounded = round(flt(qty))
    for jc_name in frappe.get_all("Job Card", filters={"work_order": work_order}, pluck="name"):
        try:
            jc = frappe.get_doc("Job Card", jc_name)
            ts = now()
            jc.append("time_logs", {"from_time": ts, "to_time": ts, "completed_qty": rounded})
            jc.total_completed_qty = rounded
            if hasattr(jc, "batch_code"):
                jc.batch_code = batch_code
            jc.docstatus = 1
            jc.save(ignore_permissions=True)
        except Exception:
            frappe.log_error(title=f"PDIR dummy job card {jc_name} failed", message=frappe.get_traceback())


# ---------------------------------------------------------------------------
# Product Mould Definition seeder
# ---------------------------------------------------------------------------
#
# Bulk-creates Ops Product Mould Definition records from Ops Mould Specification
# + native BOMs. Console's finishing_pmd_seeder uses an extracted JSON because
# Console doesn't host BOMs natively; on Ops we have both Mould Specification
# and BOM as native data, so the lookup is direct.
#
# Idempotent: skips a mould that already has a PMD.

# Mould Spec scalar fields copied verbatim into the PMD superset.
_PMD_PHYSICS_FIELDS = [
    "naming_id", "mould_ref", "spp_ref", "compound_code", "mould_status",
    "part_no", "is_active",
    "noof_cavities", "cure_time", "no_of_piece", "no_of_cavity_per_blank",
    "low_pressure_setting", "high_pressure_setting",
    "top_plate_temp", "bottom_plate_temp", "shell_weight", "pot_residue",
    "avg_blank_wtproduct_gms",
    "wtpiece_max_gms", "wtpiece_avg_gms", "wtpiece_min_gms", "wtlift_avg_gms",
    "blank_length", "blank_width", "blank_type", "blank_thickness",
]

# Child rows have framework-managed names we must NOT copy.
_PMD_CHILD_STRIP = {
    "name", "parent", "parentfield", "parenttype", "idx", "creation",
    "modified", "modified_by", "owner", "docstatus",
}

# Operations excluded from a PMD: terminal steps (always-appended by the
# finishing flow) + non-finishing legacy ops that sometimes appear on F-BOMs.
_PMD_DENY_OPS = {
    "final visual inspection", "pdir",
    "batch", "master batch mixing", "final batch mixing",
    "moulding", "deflashing", "packing", "sheet", "sheeting",
    "test operation",
}


def _resolve_f_item_via_bom_ops(spp_ref):
    """Reverse-BOM lookup on Ops: given a Mould Spec spp_ref (a T-item), find
    the F-item BOM via a two-hop chain.

    Ops master data threads:
        T-item   (Mould Spec.spp_ref — moulded output)
          │  consumed by
          ▼
        P-BOM   (active+default, parent = P-item)
          │  P-item parent
          ▼
        F-BOM   (active+default, parent LIKE 'F%')
                 — its operations are what the PMD lists

    Implemented as one SQL: join BOM Item rows where item_code = spp_ref to
    their parent P-BOM, then join that P-item to any F-BOM that consumes it.
    Returns (f_item, f_bom) or (None, None).
    """
    if not spp_ref:
        return None, None
    rows = frappe.db.sql(
        """SELECT BF.item AS f_item, BF.name AS f_bom
           FROM `tabBOM` BP
           JOIN `tabBOM Item` BIP ON BIP.parent = BP.name
           JOIN `tabBOM Item` BIF ON BIF.item_code = BP.item
           JOIN `tabBOM` BF       ON BF.name = BIF.parent
           WHERE BIP.item_code = %s
             AND COALESCE(BP.is_active, 0) = 1
             AND COALESCE(BP.is_default, 0) = 1
             AND COALESCE(BF.is_active, 0) = 1
             AND COALESCE(BF.is_default, 0) = 1
             AND BF.item LIKE 'F%%'
           ORDER BY BF.modified DESC
           LIMIT 1""",
        (spp_ref,),
        as_dict=True,
    )
    if not rows:
        return None, None
    return rows[0].f_item, rows[0].f_bom


def _resolve_compound_from_bom(spp_ref):
    """Walk the T-item's active+default BOM children for a Compound-group Item.

    T-BOMs carry exactly one Compound child (the rubber the product is moulded
    from) plus zero or one Shell child. Returns (compound_item, t_bom) or
    (None, None) if there's no active T-BOM or no Compound child.
    """
    if not spp_ref:
        return None, None
    row = frappe.db.sql(
        """SELECT BI.item_code AS compound_item, B.name AS t_bom
           FROM `tabBOM` B
           JOIN `tabBOM Item` BI ON BI.parent = B.name
           JOIN `tabItem` I      ON I.name = BI.item_code
           WHERE B.item = %s
             AND COALESCE(B.is_active, 0) = 1
             AND COALESCE(B.is_default, 0) = 1
             AND I.item_group = 'Compound'
           ORDER BY BI.idx ASC
           LIMIT 1""",
        (spp_ref,),
        as_dict=True,
    )
    if not row:
        return None, None
    return row[0].compound_item, row[0].t_bom


def _resolve_shell_from_bom(spp_ref):
    """Walk the T-item's active+default BOM children for a Shell-group Item.

    Legacy parity: a product "has a shell" iff its active BOM has a child
    item with `Item.item_group = 'Shell'`. Returns (shell_item, t_bom) or
    (None, None) if there's no active T-BOM or no Shell child.
    """
    if not spp_ref:
        return None, None
    row = frappe.db.sql(
        """SELECT BI.item_code AS shell_item, B.name AS t_bom
           FROM `tabBOM` B
           JOIN `tabBOM Item` BI ON BI.parent = B.name
           JOIN `tabItem` I      ON I.name = BI.item_code
           WHERE B.item = %s
             AND COALESCE(B.is_active, 0) = 1
             AND COALESCE(B.is_default, 0) = 1
             AND I.item_group = 'Shell'
           ORDER BY B.modified DESC
           LIMIT 1""",
        (spp_ref,),
        as_dict=True,
    )
    if not row:
        return None, None
    return row[0].shell_item, row[0].t_bom


def _pmd_material_rows(spp_ref, shell_weight=0):
    """Build the Section C (Production Items) + Section E (Insert Specification)
    rows for a PMD from the T-item's active BOM.

    - Production Items = compound row + shell row (item + item_group), the raw
      materials consumed at moulding. item_group is set explicitly (fetch_from
      only fires in the form UI, not on programmatic insert).
    - Insert Specification = the shell row (item_code, weight gms/piece,
      no_of_piece=1) — this is where the shell's per-piece weight now lives
      (the value MPE multiplies by lifts x cavities).

    Returns (production_items, insert_specs) as lists of dicts.
    """
    from frappe.utils import flt

    production_items, insert_specs = [], []
    compound_item, _ = _resolve_compound_from_bom(spp_ref)
    shell_item, _ = _resolve_shell_from_bom(spp_ref)

    if compound_item:
        production_items.append({
            "item": compound_item,
            "item_group": frappe.db.get_value("Item", compound_item, "item_group"),
        })
    if shell_item:
        production_items.append({
            "item": shell_item,
            "item_group": frappe.db.get_value("Item", shell_item, "item_group"),
        })
        insert_specs.append({
            "item_code": shell_item,
            "item_group": frappe.db.get_value("Item", shell_item, "item_group"),
            "weight": flt(shell_weight),
            "no_of_piece": 1,
        })
    return production_items, insert_specs


def _f_bom_operations_ordered(bom_name):
    """Ordered finishing operations from a BOM's `tabBOM Operation` child table,
    filtered to remove terminal + non-finishing ops."""
    if not bom_name:
        return []
    rows = frappe.db.sql(
        """SELECT operation
           FROM `tabBOM Operation`
           WHERE parent = %s
           ORDER BY idx""",
        (bom_name,),
        as_dict=True,
    )
    out = []
    seen = set()
    for r in rows:
        op = (r.operation or "").strip()
        if not op:
            continue
        if op.lower() in _PMD_DENY_OPS:
            continue
        if op.lower().endswith("inspection") or op.lower().endswith("mixing"):
            continue
        if op in seen:
            continue
        out.append(op)
        seen.add(op)
    return out


@frappe.whitelist()
def seed_pmds_from_mould_specs(dry_run=0):
    """Bulk-create Ops Product Mould Definitions from Mould Specifications.

    For every Mould Specification:
      - Skip if a PMD already exists for the mould_ref (idempotent).
      - Build a new PMD copying the physics fields + blank_specifications.
      - Reverse-BOM lookup the F-item from spp_ref (active+default BOM whose
        parent item LIKE 'F%' AND has spp_ref as a BOM Item).
      - Read that F-BOM's ordered operations (filtered), append as PMD ops.
      - If ops were found: set seeded_from_bom=1, source_bom=<BOM name>.

    Pass dry_run=1 to see the summary without writing anything.

    Returns a dict summary; the per-mould detail is in `details` when dry_run.
    """
    dry = bool(int(dry_run))

    created = 0
    skipped_exists = 0
    with_ops = 0
    without_ops = 0
    details = []

    for ms_name in frappe.get_all("Mould Specification", pluck="name"):
        ms = frappe.get_doc("Mould Specification", ms_name)
        if not ms.mould_ref:
            continue

        existing = frappe.db.get_value(
            "Product Mould Definition", {"mould_ref": ms.mould_ref}, "name"
        )
        if existing:
            skipped_exists += 1
            continue

        f_item, source_bom = _resolve_f_item_via_bom_ops(ms.spp_ref)
        ops = _f_bom_operations_ordered(source_bom)
        production_items, insert_specs = _pmd_material_rows(ms.spp_ref, ms.shell_weight)

        if dry:
            details.append({
                "mould_ref": ms.mould_ref, "spp_ref": ms.spp_ref,
                "f_item": f_item, "source_bom": source_bom,
                "operations": ops, "blank_spec_rows": len(ms.blank_specifications or []),
                "production_items": [r["item"] for r in production_items],
                "insert_specs": [r["item_code"] for r in insert_specs],
            })
            if ops:
                with_ops += 1
            else:
                without_ops += 1
            created += 1
            continue

        pmd = frappe.new_doc("Product Mould Definition")
        for f in _PMD_PHYSICS_FIELDS:
            pmd.set(f, ms.get(f))

        for r in production_items:
            pmd.append("production_items", r)
        for r in insert_specs:
            pmd.append("insert_specifications", r)

        for row in (ms.get("blank_specifications") or []):
            data = {k: v for k, v in row.as_dict().items() if k not in _PMD_CHILD_STRIP}
            pmd.append("blank_specifications", data)

        for op in ops:
            pmd.append("operations", {"operation": op, "is_mandatory": 1})

        if ops:
            pmd.seeded_from_bom = 1
            pmd.source_bom = source_bom
            with_ops += 1
        else:
            without_ops += 1

        pmd.flags.ignore_links = True
        pmd.insert(ignore_permissions=True)
        created += 1

    if not dry:
        frappe.db.commit()

    summary = {
        "dry_run": dry,
        "created": created,
        "skipped_exists": skipped_exists,
        "with_operations": with_ops,
        "without_operations": without_ops,
    }
    if dry:
        summary["details"] = details
    print(f"[seed_pmds_from_mould_specs] {summary if not dry else {k: v for k, v in summary.items() if k != 'details'}}")
    return summary


@frappe.whitelist()
def resolve_f_bom_for_pmd(spp_ref):
    """Form helper: resolve the F-BOM + operations for a Mould Spec product.

    Same two-hop chain as the bulk seeder (T -> P-BOM -> P -> F-BOM -> F),
    same operation filter. Called by the "Pull from F-BOM" button on the
    Product Mould Definition form — returns the data the JS should fill into
    the operations grid, but does NOT mutate the document (the form does the
    fill so the user can review + Save explicitly).

    Returns:
        {ok: True, f_item, source_bom, operations: [op_name, ...]}
        or
        {ok: False, error: "..."}
    """
    if not spp_ref:
        return {"ok": False, "error": "Set Product (SPP Ref) first."}

    f_item, source_bom = _resolve_f_item_via_bom_ops(spp_ref)
    if not source_bom:
        return {
            "ok": False,
            "error": (
                f"No F-item BOM chain found for {spp_ref}. Expected an active default "
                f"BOM that consumes {spp_ref} whose parent (P-item) is itself consumed "
                f"by an active default BOM with an F-prefixed parent."
            ),
        }

    ops = _f_bom_operations_ordered(source_bom)
    if not ops:
        return {
            "ok": False, "f_item": f_item, "source_bom": source_bom,
            "error": (
                f"F-BOM {source_bom} has no finishing operations after filtering. "
                f"Check its BOM Operation rows."
            ),
        }

    return {
        "ok": True,
        "f_item": f_item,
        "source_bom": source_bom,
        "operations": ops,
    }


@frappe.whitelist()
def resolve_bom_defaults_for_pmd(spp_ref, shell_weight=0):
    """Form helper: resolve the Production Items + Insert Specification rows
    for a PMD from the T-item's active BOM.

    Called from the PMD form when the user picks/changes Product (SPP Ref),
    and by the "Pull from BOM" button. Returns the rows the JS should fill
    into the Section C / Section E grids; does NOT mutate the document.

    The shell insert's weight is taken from the shell_weight arg (whatever the
    user has already entered on the form) so re-resolving doesn't wipe it; the
    seeder passes Mould Spec.shell_weight instead.

    Returns:
        {ok: True, source_bom, production_items: [...], insert_specs: [...]}
        {ok: False, error: "..."}                — no usable T-BOM
    """
    from frappe.utils import flt

    if not spp_ref:
        return {"ok": False, "error": "Set Product (SPP Ref) first."}

    compound_item, t_bom = _resolve_compound_from_bom(spp_ref)
    shell_item, shell_bom = _resolve_shell_from_bom(spp_ref)

    if not t_bom and not shell_bom:
        return {
            "ok": False,
            "error": (
                f"No active default BOM found for {spp_ref}. Set up the T-item "
                f"BOM first, then try again."
            ),
        }

    production_items, insert_specs = _pmd_material_rows(spp_ref, flt(shell_weight))
    return {
        "ok": True,
        "source_bom": t_bom or shell_bom,
        "production_items": production_items,
        "insert_specs": insert_specs,
    }
