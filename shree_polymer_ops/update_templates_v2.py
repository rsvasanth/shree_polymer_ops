import frappe
import json

def run():
    print("Updating Console Process Templates for Attachments...")
    
    # Target IDs
    targets = ["vcuiuk3f9t", "vcuornlrgm", "vcth6jjceg"]
    
    for tid in targets:
        if frappe.db.exists("Console Payload Action", tid):
            action = frappe.get_doc("Console Payload Action", tid)
            try:
                payload = json.loads(action.payload_template)
                payload["__attachments"] = "{{context.attachments}}"
                action.payload_template = json.dumps(payload, indent=2)
                action.save(ignore_permissions=True)
                print(f"Updated {tid} ({action.parent})")
            except Exception as e:
                print(f"Failed to update {tid}: {str(e)}")
        else:
            print(f"Action {tid} not found")

    frappe.db.commit()
    print("All templates updated successfully.")

if __name__ == "__main__":
    run()
