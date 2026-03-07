import frappe

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()
    print("Connected.")
    try:
        doc = frappe.get_doc({
            "doctype": "Stock Entry",
            "company": "Shree Polymer Products",
            "stock_entry_type": "Material Transfer",
            "from_warehouse": "Compound Inspection - SPP INDIA",
            "to_warehouse": "U3-Store - SPP INDIA",
            "posting_date": "2026-03-06",
            "items": [
                {
                    "item_code": "C_EH0039",
                    "qty": 18.0,
                    "s_warehouse": "Compound Inspection - SPP INDIA",
                    "t_warehouse": "U3-Store - SPP INDIA",
                    "batch_no": "C_EH0039/26/03/06/001"
                }
            ]
        })
        print("Inserting...")
        doc.insert()
        print(f"Docs inserted. SABB: {doc.items[0].serial_and_batch_bundle}, Batch: {doc.items[0].batch_no}")
        print("Submitting...")
        doc.submit()
        print("Successfully submitted.")
    except Exception as e:
        print(f"Error: {e}")
        frappe.db.rollback()

execute()
