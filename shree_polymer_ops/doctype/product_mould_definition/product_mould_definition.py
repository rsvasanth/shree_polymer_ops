# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class ProductMouldDefinition(Document):
    """Ops master — superset / evolution of Mould Specification, keyed by mould.

    Carries every Mould Specification parameter (Asset/Item links, cavities,
    pressures, plate temps, weights, blank specifications) PLUS the ordered
    finishing operations (P -> F route) and a pre-pickup customer-inspection
    gate. This is the master record; Console mirrors it as
    'Console Product Mould Definition' via master sync.
    """

    def validate(self):
        self._autofill_mould_item_name()
        self._guard_unique_mould()
        self._autofill_operations_from_f_bom_if_empty()
        self._guard_no_terminal_steps()
        self._guard_shell_fields()

    def _autofill_mould_item_name(self):
        """Derive mould_item_name from Asset.item_code on every save.

        PMD.mould_ref is Link → Asset (stores Asset.name, e.g. ACC-ASS-...),
        but the Console business layer keys lookups on the Item Name (e.g.
        MLD-5044-C) — that's what MPE / inspection payloads pass. Keeping
        both fields means callers can use whichever they have.
        """
        if not self.mould_ref:
            self.mould_item_name = None
            return
        item_code = frappe.db.get_value("Asset", self.mould_ref, "item_code")
        if item_code:
            self.mould_item_name = item_code

    def _guard_shell_fields(self):
        if not self.has_shell:
            self.shell_item = None
            return
        if not self.shell_item:
            frappe.throw("Shell Item is required when Has Shell is checked.")
        if not (self.shell_weight and float(self.shell_weight) > 0):
            frappe.throw(
                "Shell Weight (gms / piece) must be greater than zero when Has Shell is checked."
            )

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
