import frappe
import json

def run():
    filters = [
        ["dc_receipt_date", ">=", "2025-11-01"],
        ["dc_receipt_date", "<=", "2025-12-31"],
        ["docstatus", "=", 1]
    ]
    
    # Get DCR entries
    dcr_list = frappe.get_all(
        "Delivery Challan Receipt",
        filters=filters,
        fields=["name", "produced_item", "dc_receipt_date", "operator", "fg_weight"],
        limit=50
    )
    
    full_data = []
    for dcr in dcr_list:
        try:
            # Get the first child table name dynamically
            meta = frappe.get_meta("Delivery Challan Receipt")
            child_table_field = next((f for f in meta.fields if f.fieldname == "dc_items"), None)
            if not child_table_field:
                continue
                
            child_doctype = child_table_field.options
            
            items = frappe.get_all(
                child_doctype,
                filters={"parent": dcr.name},
                fields=["*"]
            )
            dcr["items"] = items
            full_data.append(dcr)
        except Exception as e:
            continue
        
    print(json.dumps(full_data, indent=4, default=str))

if __name__ == "__main__":
    run()
