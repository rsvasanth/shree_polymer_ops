import frappe
import json
from frappe.utils import flt

def run():
    # 1. Get 5 unique recent produced items from DCRs
    # In ops app, the doctype is 'Delivery Challan Receipt'
    dcr_items = frappe.get_all(
        "Delivery Challan Receipt",
        filters={"docstatus": 1},
        fields=["produced_item"],
        order_by="creation desc",
        limit=20
    )
    
    unique_produced_items = list(set([d.produced_item for d in dcr_items if d.produced_item]))[:5]
    
    test_data = []
    
    for produced_item in unique_produced_items:
        item_data = {
            "produced_item": produced_item,
            "produced_item_name": frappe.db.get_value("Item", produced_item, "item_name"),
            "bom_info": None,
            "available_rm_barcodes": []
        }
        
        # 2. Get the default BOM for this item
        bom_name = frappe.db.get_value("BOM", {"item": produced_item, "is_active": 1, "is_default": 1}, "name")
        if not bom_name:
            continue
            
        bom_items = frappe.get_all(
            "BOM Item",
            filters={"parent": bom_name},
            fields=["item_code", "qty", "uom"]
        )
        
        item_data["bom_info"] = {
            "bom_name": bom_name,
            "items": bom_items
        }
        
        # 3. For each RM in BOM, find a valid barcode with stock
        for rm in bom_items:
            # Search for a Stock Entry Detail with a mix_barcode that has stock
            stock_entry_detail = frappe.db.sql("""
                SELECT 
                    sed.mix_barcode as barcode,
                    sed.item_code,
                    sed.t_warehouse as warehouse,
                    COALESCE(
                        (SELECT SUM(actual_qty) FROM `tabStock Ledger Entry` 
                         WHERE batch_no = sed.batch_no 
                         AND item_code = sed.item_code
                         AND warehouse = sed.t_warehouse),
                        0
                    ) as available_qty
                FROM `tabStock Entry Detail` sed
                INNER JOIN `tabStock Entry` se ON sed.parent = se.name
                WHERE sed.item_code = %(item_code)s
                  AND sed.mix_barcode IS NOT NULL
                  AND sed.mix_barcode != ''
                  AND se.docstatus = 1
                ORDER BY sed.creation DESC
                LIMIT 5
            """, {"item_code": rm.item_code}, as_dict=True)
            
            # Find the first one with actual stock
            valid_barcodes = [b for b in stock_entry_detail if flt(b.available_qty) > 0]
            if valid_barcodes:
                rm_barcode_data = valid_barcodes[0]
                rm_barcode_data["expected_qty"] = rm.qty
                item_data["available_rm_barcodes"].append(rm_barcode_data)
        
        test_data.append(item_data)
        
    print("---TEST DATA START---")
    print(json.dumps(test_data, indent=4, default=str))
    print("---TEST DATA END---")

if __name__ == "__main__":
    run()
