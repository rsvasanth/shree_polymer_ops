import frappe
from erpnext.stock.serial_batch_bundle import SerialBatchCreation

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()
    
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
        doc.insert()
        
        row = doc.items[0]
        
        # Now artificially do what submit does
        doc.docstatus = 1
        doc.set_use_serial_batch_fields()
        doc.make_bundle_using_old_serial_batch_fields()
        
        row = doc.items[0]
        print(f"After make_bundle: Bundle={row.serial_and_batch_bundle}, Batch={row.batch_no}")
        
        # Test the query that fails
        batches = frappe.get_all(
            "Serial and Batch Entry", fields=["batch_no"], filters={"parent": row.serial_and_batch_bundle}
        )
        fetched_batches = sorted([d.batch_no for d in batches])
        print(f"Fetched batches: {fetched_batches}")
        print(f"Row batch_no: {row.batch_no}")
        print(f"Equal? {fetched_batches == [row.batch_no]}")
        
    except Exception as e:
        print(f"Error during execution: {e}")
    finally:
        frappe.db.rollback()

