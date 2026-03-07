import frappe
from shree_polymer_ops.sync_api import get_full_stock_snapshot
import time

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()

    warehouse = "U3-Store - SPP INDIA"
    print(f"\n--- Testing get_full_stock_snapshot for {warehouse} ---")
    
    start = time.time()
    try:
        # Pass a huge limit to ensure we fetch everything
        result = get_full_stock_snapshot(warehouse_filters=[warehouse], )
        end = time.time()
        
        print(f"✅ Success! Fetched in {end - start:.2f} seconds.")
        print(f"Total Records returned: {result.get('record_count')}")
        print(f"Checksum: {result.get('checksum')}")
        
        # Look at one of the rows
        if result.get('data'):
            print("\nSample Row:")
            print(result['data'][0])
            
    except Exception as e:
        print(f"❌ Failed: {str(e)}")
