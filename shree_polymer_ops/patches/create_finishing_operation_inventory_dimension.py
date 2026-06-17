import frappe


def execute():
	"""Create the 'Finishing Operation' inventory dimension.

	The finishing flow keeps material in ONE warehouse (F1-Finishing) while it
	moves through a sequence of operations (Post Curing, ID/OD Trimming, ...).
	Rather than a warehouse per operation, the current operation is tracked as
	an ERPNext Inventory Dimension on the stock ledger — the same pattern used
	for the Deflashing Vendor (Supplier) dimension.

	Reference document: Operation. DISTINCT source/target fieldnames so the
	operation can CHANGE within one same-warehouse transfer (op_old depleted,
	op_new added) — the re-tag step between finishing operations, where stock
	stays in F1-Finishing but its operation tag advances. (The Deflashing Vendor
	dimension uses a single fieldname because the vendor never changes
	mid-transfer; finishing operations do.)

	ERPNext then wires (apply_to_all_doctypes):
	  - Stock Ledger Entry  -> finishing_operation         (the balance's op)
	  - Stock Entry Detail  -> from_finishing_operation     (source / deplete)
	                           to_from_finishing_operation  (target / add)

	Idempotent: no-op if the dimension already exists.
	"""
	name = "Finishing Operation"
	if frappe.db.exists("Inventory Dimension", name):
		return
	if not frappe.db.exists("DocType", "Operation"):
		# Operation is a manufacturing doctype; skip on sites without it.
		return

	frappe.get_doc({
		"doctype": "Inventory Dimension",
		"dimension_name": name,
		"reference_document": "Operation",
		"source_fieldname": "from_finishing_operation",
		"target_fieldname": "finishing_operation",
		"apply_to_all_doctypes": 1,
	}).insert(ignore_permissions=True)
	frappe.db.commit()
