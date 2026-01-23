
import frappe
from frappe.utils import nowdate, nowtime

def run():
    items = [
        {"item_code": "FB_70104", "batch_no": "26A22X07", "qty": 100},
        {"item_code": "B_70104", "batch_no": "26A22X06", "qty": 100}
    ]
    
    warehouse = "U3-Store - SPP INDIA"
    
    se = frappe.get_doc({
        "doctype": "Stock Entry",
        "purpose": "Material Receipt",
        "posting_date": nowdate(),
        "posting_time": nowtime(),
        "company": "SPP",
        "items": []
    })
    
    for item in items:
        # Check if batch exists, if not create it
        if not frappe.db.exists("Batch", item["batch_no"]):
            frappe.get_doc({
                "doctype": "Batch",
                "item_code": item["item_code"],
                "batch_id": item["batch_no"]
            }).insert(ignore_permissions=True)
            
        se.append("items", {
            "item_code": item["item_code"],
            "t_warehouse": warehouse,
            "qty": item["qty"],
            "batch_no": item["batch_no"],
            "uom": frappe.db.get_value("Item", item["item_code"], "stock_uom")
        })
    
    se.insert(ignore_permissions=True)
    se.submit()
    frappe.db.commit()
    print(f"✅ Added stock for items: {[i['item_code'] for i in items]}")

if __name__ == "__main__":
    run()
