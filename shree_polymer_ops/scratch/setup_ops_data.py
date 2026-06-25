import frappe
from frappe.utils import nowdate, add_to_date

def setup_ops_master_data():
    print("--- Setting up Ops Master Data (from Legacy Samples) ---")
    
    # 0. HSN Code
    if not frappe.db.exists("GST HSN Code", "40169340"):
        try:
            frappe.get_doc({
                "doctype": "GST HSN Code",
                "hsn_code": "40169340",
                "description": "Rubber Products"
            }).insert(ignore_permissions=True)
            print("Created HSN Code: 40169340")
        except Exception as e:
            print(f"Note: Could not create HSN Code: {e}")

    # 1. Shift Type
    if not frappe.db.exists("Shift Type", "8 Hours - 1"):
        doc = frappe.get_doc({
            "doctype": "Shift Type",
            "name": "8 Hours - 1",
            "start_time": "08:00:00",
            "end_time": "16:00:00",
            "shift_series": "A"
        })
        doc.insert(ignore_permissions=True)
        print("Created Shift Type: 8 Hours - 1")
    else:
        frappe.db.set_value("Shift Type", "8 Hours - 1", "shift_series", "A")

    # 2. Item
    if not frappe.db.exists("Item", "T5141"):
        doc = frappe.get_doc({
            "doctype": "Item",
            "item_code": "T5141",
            "item_name": "T5141",
            "item_group": "All Item Groups",
            "stock_uom": "Nos",
            "is_stock_item": 1,
            "gst_hsn_code": "40169340"
        })
        doc.insert(ignore_permissions=True)
        print("Created Item: T5141")

    # 3. Workstation
    if not frappe.db.exists("Workstation", "STATION-01"):
        doc = frappe.get_doc({
            "doctype": "Workstation",
            "workstation_name": "STATION-01"
        })
        doc.insert(ignore_permissions=True)
        print("Created Workstation: STATION-01")

    # 4. BOM
    if not frappe.db.exists("BOM", {"item": "T5141"}):
        # Need raw material
        if not frappe.db.exists("Item", "RAW-T5141"):
            frappe.get_doc({
                "doctype": "Item",
                "item_code": "RAW-T5141",
                "item_name": "RAW-T5141",
                "item_group": "All Item Groups",
                "stock_uom": "Nos",
                "is_stock_item": 1,
                "gst_hsn_code": "40169340"
            }).insert(ignore_permissions=True)
            
        doc = frappe.get_doc({
            "doctype": "BOM",
            "item": "T5141",
            "is_default": 1,
            "is_active": 1,
            "quantity": 1,
            "items": [{"item_code": "RAW-T5141", "qty": 1}]
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        print("Created BOM for T5141")

    # 5. Asset (Mould)
    if not frappe.db.exists("Asset", "MLD-5068-A"):
        # Asset requires an Item with is_fixed_asset=1
        if not frappe.db.exists("Item", "MOULD-ITEM"):
            frappe.get_doc({
                "doctype": "Item",
                "item_code": "MOULD-ITEM",
                "item_name": "MOULD-ITEM",
                "item_group": "All Item Groups",
                "is_fixed_asset": 1,
                "stock_uom": "Nos",
                "gst_hsn_code": "40169340"
            }).insert(ignore_permissions=True)
            
        doc = frappe.get_doc({
            "doctype": "Asset",
            "name": "MLD-5068-A",
            "item_code": "MOULD-ITEM",
            "asset_name": "MLD-5068-A",
            "location": "Main",
            "status": "Submitted",
            "docstatus": 0
        })
        doc.insert(ignore_permissions=True)
        print("Created Asset: MLD-5068-A")

    # 6. Mould Specification
    if not frappe.db.exists("Mould Specification", {"mould_ref": "MLD-5068-A", "spp_ref": "T5141"}):
        doc = frappe.get_doc({
            "doctype": "Mould Specification",
            "mould_ref": "MLD-5068-A",
            "spp_ref": "T5141",
            "noof_cavities": 36,
            "cure_time": 300,
            "low_pressure_setting": "100",
            "high_pressure_setting": "150",
            "top_plate_temp": "160",
            "bottom_plate_temp": "165",
            "mould_status": "ACTIVE"
        })
        doc.insert(ignore_permissions=True)
        doc.submit()
        print("Created Mould Specification for MLD-5068-A")

    # 8. SPP Settings
    spp_settings = frappe.get_single("SPP Settings")
    spp_settings.unit_2_warehouse = "Unit-2 Store - SPP"
    spp_settings.wip_warehouse = "U3-WIP - SPP"
    spp_settings.default_sheeting_warehouse = "Mixing - SPP"
    spp_settings.pdir_visual_t__warehouse = "Unit-2 Store - SPP"
    spp_settings.target_qty = 1 # multiplier
    spp_settings.default_time = 60
    spp_settings.maximum__allowed_qty = 1000
    spp_settings.mat_percentage = 10
    spp_settings.save(ignore_permissions=True)
    print("Updated SPP Settings")

    # 9. Workstation M-36
    if not frappe.db.exists("Workstation", "M-36"):
        doc = frappe.get_doc({
            "doctype": "Workstation",
            "workstation_name": "M-36"
        })
        doc.insert(ignore_permissions=True)
        print("Created Workstation M-36")

    # 10. Press Mould Specification
    if not frappe.db.exists("Press Mould Specification", {"mould": "MLD-5068-A", "press": "M-36"}):
        doc = frappe.get_doc({
            "doctype": "Press Mould Specification",
            "mould": "MLD-5068-A",
            "press": "M-36",
            "bottom_plate_temp": "150",
            "top_plate_temp": "150",
            "low_pressure_setting": "100",
            "high_pressure_setting": "200"
        })
        doc.insert(ignore_permissions=True)
        print("Created Press Mould Specification for MLD-5068-A on M-36")

    frappe.db.commit()
    print("--- Ops Master Data Setup Complete ---")

if __name__ == "__main__":
    setup_ops_master_data()
