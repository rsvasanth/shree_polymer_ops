import sys
sys.path.append("/home/friday/Desktop/spp-bench/apps/frappe")
import frappe
from frappe.utils import today

def create_mr():
    try:
        frappe.init(site="spp15.local", sites_path="/home/friday/Desktop/spp-bench/sites")
        frappe.connect()
        
        test_barcode = "26TESTSYNC07"
        item_code = "B_EH0039"
        qty = 5.0

        print(f"🔄 Checking Item: {item_code}")
        if not frappe.db.exists("Item", item_code):
            print(f"❌ Item {item_code} does not exist on spp15.local")
            return

        print(f"🔄 Creating Batch: {test_barcode}")
        if frappe.db.exists("Batch", test_barcode):
            frappe.delete_doc("Batch", test_barcode, ignore_permissions=True)
            frappe.db.commit()

        batch = frappe.new_doc("Batch")
        batch.batch_id = test_barcode
        batch.item = item_code
        batch.insert(ignore_permissions=True)
        frappe.db.commit()

        print(f"�� Creating Material Receipt for {item_code}...")
        se = frappe.new_doc("Stock Entry")
        se.stock_entry_type = "Material Receipt"
        se.company = "SPP INDIA" if frappe.db.exists("Company", "SPP INDIA") else "SPP"
        se.posting_date = today()
        se.set_posting_time = 1

        target_warehouse = "U3-Store - SPP INDIA"
        if not frappe.db.exists("Warehouse", target_warehouse):
            whs = frappe.get_all("Warehouse", filters={"is_group": 0}, limit=1)
            if whs:
                target_warehouse = whs[0].name
            else:
                print("❌ No warehouse found")
                return

        se.append("items", {
            "item_code": item_code,
            "qty": qty,
            "t_warehouse": target_warehouse,
            "uom": "Kg",
            "stock_uom": "Kg",
            "conversion_factor": 1,
            "batch_no": test_barcode,
            "spp_batch_number": test_barcode,
            "mix_barcode": test_barcode
        })

        se.insert(ignore_permissions=True)
        se.submit()
        frappe.db.commit()
        print(f"✅ Material Receipt Submitted: {se.name} in {target_warehouse}")
    except Exception as e:
        import traceback
        traceback.print_exc()
    finally:
        if frappe.local.flags.in_test:
            frappe.destroy()
        elif frappe.db:
            frappe.db.close()

if __name__ == "__main__":
    create_mr()
