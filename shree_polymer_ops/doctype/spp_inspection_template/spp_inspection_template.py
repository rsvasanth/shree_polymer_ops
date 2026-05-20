# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt
"""SPP Inspection Template — per-stage (+ optional per-item) defect template.

Authoritative master for which defect types apply to a given combination
of (inspection_type, item_code). Console syncs this down as `Console SPP
Inspection Template` and uses it for the strict template gate on every
QC inspection submission.

Lookup priority on Console at scan time:
  1. (inspection_type, item_code = scanned_item) — specific item override
  2. (inspection_type, item_code = NULL)         — stage default
  3. None found → strict block, "no template configured for this stage"
"""

from frappe.model.document import Document


class SPPInspectionTemplate(Document):

    def validate(self):
        # Auto-flag stage defaults (templates without item_code)
        self.is_default_for_inspection_type = 1 if not self.item_code else 0
