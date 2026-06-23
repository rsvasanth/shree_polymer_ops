# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import flt


class ProductMouldDefinition(Document):
    """Ops master — superset / evolution of Mould Specification, keyed by mould.

    Carries every Mould Specification parameter (Asset/Item links, cavities,
    pressures, plate temps, weights, blank/preform specifications) PLUS the
    Production Items table (raw materials incl. shell), Insert Specification
    (per-insert weights), finishing operations (P -> F route), and moulding
    specification (allowed workstations + required certifications). This is
    the master record; Console mirrors it as 'Console Product Mould
    Definition' via master sync.

    Naming: autoname = format:{spp_ref}{mould_item_name} (e.g. T5035MLD-5035-A).
    mould_item_name must be resolved in before_naming (which runs before the
    autoname expression is evaluated) — validate runs too late for naming.
    """

    def before_naming(self):
        self._autofill_mould_item_name()

    def validate(self):
        self._autofill_mould_item_name()
        self._guard_unique_mould()
        self._autofill_operations_from_f_bom_if_empty()
        self._guard_no_terminal_steps()
        self._calc_blank_weights()
        self._calc_avg_mat_wt()
        self._calc_one_no_qty_equal_kgs()

    def _calc_blank_weights(self):
        """Port of the legacy Mould Specification.validate() blank-weight calc,
        computed PMD-side so PMD is SELF-CONTAINED (no stale seed-copy from
        Mould Spec). Drives avg_blank_wtproduct_gms = COMPOUND weight per piece
        (shell excluded — that lives in Insert Specification).

        Per Preform (blank_specifications) row:
            wtlift_min  = wtpiece_min × parent.no_of_piece
            wtlift_max  = wtpiece_max × parent.no_of_piece
            wtpiece_avg = (wtpiece_min + wtpiece_max) / 2
            wtlift_avg  = (wtlift_min  + wtlift_max)  / 2
        Parent rollups: simple mean of the per-row averages.
        Headline:
            avg_blank = (Σ(row.wtpiece_avg × row.no_of_piece) − pot_residue)
                        / noof_cavities          (clamped ≥ 0)
        Fallback (noof_cavities = 0): wtpiece_avg / no_of_cavity_per_blank.
        """
        rows = self.blank_specifications or []
        # no_of_cavity_per_blank mirrors the Mould Spec derivation.
        if flt(self.no_of_piece):
            self.no_of_cavity_per_blank = round(
                flt(self.noof_cavities) / flt(self.no_of_piece), 3)
        elif flt(self.noof_cavities):
            self.no_of_cavity_per_blank = flt(self.noof_cavities)

        if not rows:
            return

        wtpiece_sum = 0.0
        wtlift_sum = 0.0
        for r in rows:
            r.wtlift_min_gms = round(flt(r.wtpiece_min_gms) * flt(self.no_of_piece), 3)
            r.wtlift_max_gms = round(flt(r.wtpiece_max_gms) * flt(self.no_of_piece), 3)
            r.wtpiece_avg_gms = round(
                (flt(r.wtpiece_min_gms) + flt(r.wtpiece_max_gms)) / 2, 3
            ) if (flt(r.wtpiece_min_gms) + flt(r.wtpiece_max_gms)) else 0
            r.wtlift_avg_gms = round(
                (flt(r.wtlift_min_gms) + flt(r.wtlift_max_gms)) / 2, 3
            ) if (flt(r.wtlift_min_gms) + flt(r.wtlift_max_gms)) else 0
            wtpiece_sum += flt(r.wtpiece_avg_gms)
            wtlift_sum += flt(r.wtlift_avg_gms)

        self.wtpiece_avg_gms = round(wtpiece_sum / len(rows), 3)
        self.wtlift_avg_gms = round(wtlift_sum / len(rows), 3)

        if flt(self.noof_cavities) > 0:
            weighted = sum(flt(r.wtpiece_avg_gms) * flt(r.no_of_piece) for r in rows)
            numerator = max(0.0, weighted - flt(self.pot_residue))
            self.avg_blank_wtproduct_gms = round(numerator / flt(self.noof_cavities), 3)
        elif flt(self.no_of_cavity_per_blank):
            self.avg_blank_wtproduct_gms = round(
                flt(self.wtpiece_avg_gms) / flt(self.no_of_cavity_per_blank), 3)
        else:
            self.avg_blank_wtproduct_gms = round(flt(self.wtlift_avg_gms), 3)

    def _autofill_mould_item_name(self):
        """Derive mould_item_name from Asset.item_code.

        PMD.mould_ref is Link → Asset (stores Asset.name, e.g. ACC-ASS-...),
        but the Console business layer keys lookups on the Item Name (e.g.
        MLD-5044-C) — that's what MPE / inspection payloads pass, and it's
        the second half of this record's name.
        """
        if not self.mould_ref:
            self.mould_item_name = None
            return
        item_code = frappe.db.get_value("Asset", self.mould_ref, "item_code")
        if item_code:
            self.mould_item_name = item_code

    def _calc_avg_mat_wt(self):
        """Avg Mat Wt = Avg Blank Wt / Product (compound) + total insert weight
        per piece (shell + any other inserts). Section D auto-calc.
        """
        insert_gms = sum(flt(r.weight) for r in (self.insert_specifications or []))
        self.avg_mat_wt = flt(flt(self.avg_blank_wtproduct_gms) + insert_gms, 3)

    def _calc_one_no_qty_equal_kgs(self):
        """1 No = X Kgs — the piece weight (compound + inserts) in kg, used by
        Console rejection Nos→Kg conversion. Legacy parity:
            (avg_blank_wtproduct_gms + shell_weight) / 1000
        Here avg_mat_wt already = avg_blank + total insert weight, so this is
        simply avg_mat_wt / 1000. Computed PMD-side so the value is self-derived
        (no dependence on Mould Spec) and flows through sync to the mirror.
        """
        self.one_no_qty_equal_kgs = flt(flt(self.avg_mat_wt) / 1000.0, 6)

    def _autofill_operations_from_f_bom_if_empty(self):
        """Safety-net: if the operations grid is empty and spp_ref is set,
        silently resolve the F-BOM and fill the operations + audit fields.

        Hand-creation in Desk doesn't trigger the bulk seeder. Without this
        hook, an operator who saves a PMD with empty operations gets a PMD
        with no finishing route — the very gap this auto-fill plugs. The
        "Pull from F-BOM" form button does the same thing explicitly with
        a confirmation; this is the silent fallback.
        """
        if self.operations:
            return
        if not self.spp_ref:
            return

        from shree_polymer_ops.finishing import (
            _resolve_f_item_via_bom_ops,
            _f_bom_operations_ordered,
        )
        f_item, source_bom = _resolve_f_item_via_bom_ops(self.spp_ref)
        if not source_bom:
            return
        ops = _f_bom_operations_ordered(source_bom)
        if not ops:
            return

        for op in ops:
            self.append("operations", {"operation": op, "is_mandatory": 1})
        self.seeded_from_bom = 1
        self.source_bom = source_bom

    def _guard_unique_mould(self):
        if not self.mould_ref:
            return
        existing = frappe.db.get_value(
            "Product Mould Definition",
            {"mould_ref": self.mould_ref, "name": ["!=", self.name]},
            "name",
        )
        if existing:
            frappe.throw(
                "A Product Mould Definition already exists for mould {0}: {1}".format(
                    self.mould_ref, existing
                )
            )

    def _guard_no_terminal_steps(self):
        terminal = {"final visual inspection", "pdir"}
        for row in (self.operations or []):
            if (row.operation or "").strip().lower() in terminal:
                frappe.throw(
                    "'{0}' is a fixed terminal step and must not be listed in the "
                    "operations table — it is appended automatically.".format(row.operation)
                )
