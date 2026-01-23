
import frappe
import json

def run():
    # Get the latest failed log
    log_name = frappe.db.get_value("MES Transaction Log", {"status": "Failed"}, "name", order_by="creation desc")
    if not log_name:
        print("No failed log found")
        return
    
    log = frappe.get_doc("MES Transaction Log", log_name)
    print(f"Log: {log.name}")
    print(f"Error: {log.error_message}")
    
    # Try to find the Stock Entry that failed (if created)
    # The error came from doc.submit() in _create_doc
    # The Stock Entry name might be in step_results if it was returned
    
    if log.step_results:
        results = json.loads(log.step_results)
        for step_id, result in results.items():
            if result.get("doctype") == "Stock Entry":
                se_name = result.get("name")
                if se_name:
                    se = frappe.get_doc("Stock Entry", se_name)
                    print(f"\nStock Entry: {se.name} (DocStatus: {se.docstatus})")
                    for item in se.items:
                        print(f"Item: {item.item_code}, has_batch_no in row: {item.has_batch_no}")
    
if __name__ == "__main__":
    run()
