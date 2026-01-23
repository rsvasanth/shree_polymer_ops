
import frappe

def run():
    # Attempt to find or create a Job Card and update it
    print("🔹 Starting reproduction test...")
    
    # Check if a test Work Order from previous runs exists (MFG-WO-2026-01434 is from sample)
    wo_name = "MFG-WO-2026-01434"
    jc_name = frappe.db.get_value("Job Card", {"work_order": wo_name, "status": ["!=", "Completed"]}, "name")
    
    if not jc_name:
        # Create a new one
        print("🔹 Creating fresh Work Order for test...")
        from erpnext.manufacturing.doctype.work_order.work_order import WorkOrder
        wo = frappe.get_doc({
            "doctype": "Work Order",
            "production_item": "EH0039",
            "bom_no": "BOM-C_EH0039-009",
            "qty": 1,
            "company": "SPP",
            "wip_warehouse": "U3-WIP - SPP INDIA",
            "fg_warehouse": "U3-Store - SPP INDIA",
            "planned_start_date": frappe.utils.now(),
            "skip_transfer": 1
        })
        wo.insert(ignore_permissions=True)
        wo.run_method("get_items_and_operations_from_bom")
        wo.save()
        wo.submit()
        wo_name = wo.name
        jc_name = frappe.db.get_value("Job Card", {"work_order": wo_name}, "name")

    print(f"🔹 Found/Created Job Card: {jc_name}")
    
    try:
        doc = frappe.get_doc("Job Card", jc_name)
        print(f"🔹 Doc loaded (status: {doc.status})")
        
        # Test 1: Simple update
        doc.status = "Completed"
        doc.total_completed_qty = 1
        print("🔹 Attempting doc.save()...")
        doc.save(ignore_permissions=True)
        print("✅ doc.save() successful!")
        
    except Exception as e:
        print(f"❌ Update failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    run()
