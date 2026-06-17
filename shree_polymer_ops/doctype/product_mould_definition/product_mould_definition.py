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
        self._guard_unique_mould()
        self._guard_no_terminal_steps()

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
