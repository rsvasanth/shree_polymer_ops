
import frappe
import json

def run():
    items = ['C_70104', 'FB_70104', 'B_70104']
    details = {}
    for item_code in items:
        item = frappe.get_doc("Item", item_code)
        details[item_code] = {
            "has_batch_no": item.has_batch_no,
            "has_serial_no": item.has_serial_no,
            "create_new_batch": item.create_new_batch
        }
    print(json.dumps(details, indent=2))

if __name__ == "__main__":
    run()
