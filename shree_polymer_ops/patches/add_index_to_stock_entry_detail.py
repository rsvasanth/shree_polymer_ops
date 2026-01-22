import frappe

def execute():
	if not frappe.db.has_index("tabStock Entry Detail", "idx_sed_batch_no"):
		frappe.db.add_index("Stock Entry Detail", ["batch_no"], "idx_sed_batch_no")
