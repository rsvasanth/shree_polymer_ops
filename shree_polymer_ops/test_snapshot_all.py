import frappe
from shree_polymer_ops.sync_api import get_full_stock_snapshot
import time

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()

    print(f"\n--- Running COMPLETE Full Stock Snapshot Locally ---")
    
    start = time.time()
    try:
        # No filters = fetch everything across all relevant warehouses
        result = get_full_stock_snapshot()
        end = time.time()
        
        print(f"✅ Success! Fetched in {end - start:.2f} seconds.")
        print(f"Total Records to Sync: {result.get('record_count')}")
        print(f"Total Warehouses Processed: {result.get('warehouse_count')}")
        
    except Exception as e:
        print(f"❌ Failed: {str(e)}")
        import traceback
        traceback.print_exc()
