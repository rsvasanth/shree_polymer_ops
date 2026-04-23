import frappe
import json

def run():
    print("Updating Console Process Templates for Attachments...")
    
    # 1. Update COMPOUND_INSPECTION (Quality Inspection Action)
    # Target: vcuiuk3f9t
    qi_action = frappe.get_doc("Console Payload Action", "vcuiuk3f9t")
    payload = json.loads(qi_action.payload_template)
    payload["__attachments"] = "{{context.attachments}}"
    qi_action.payload_template = json.dumps(payload, indent=2)
    qi_action.save(ignore_permissions=True)
    print(f"Updated {qi_action.name} (COMPOUND_INSPECTION)")

    # 2. Update COMPOUND_DEVIATION (Quality Inspection Action)
    # Target: vcuornlrgm
    dev_action = frappe.get_doc("Console Payload Action", "vcuornlrgm")
    payload = json.loads(dev_action.payload_template)
    payload["__attachments"] = "{{context.attachments}}"
    dev_action.payload_template = json.dumps(payload, indent=2)
    dev_action.save(ignore_permissions=True)
    print(f"Updated {dev_action.name} (COMPOUND_DEVIATION)")

    # 3. Update FINAL_BATCH_MIXING (Stock Entry Action)
    # We should add attachments to the Stock Entry too if needed
    # Target: vcth6jjceg (ops_stock_entry)
    mixing_action = frappe.get_doc("Console Payload Action", "vcth6jjceg")
    payload = json.loads(mixing_action.payload_template)
    payload["__attachments"] = "{{context.attachments}}"
    mixing_action.payload_template = json.dumps(payload, indent=2)
    mixing_action.save(ignore_permissions=True)
    print(f"Updated {mixing_action.name} (FINAL_BATCH_MIXING)")

    frappe.db.commit()
    print("All templates updated successfully.")

if __name__ == "__main__":
    run()
