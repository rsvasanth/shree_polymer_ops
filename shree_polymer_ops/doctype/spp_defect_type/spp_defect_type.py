# Copyright (c) 2026, Shree Polymer Products and contributors
# For license information, please see license.txt
"""SPP Defect Type — master list of defect categories.

Authoritative master for the QC inspection defect taxonomy. Sync'd down
to the Console site as `Console SPP Defect Type` (read-only on Console).
Replaces the legacy free-text `type_of_defect` Data field on `Inspection
Entry`, eliminating typos and casing variants.
"""

from frappe.model.document import Document


class SPPDefectType(Document):
    pass
