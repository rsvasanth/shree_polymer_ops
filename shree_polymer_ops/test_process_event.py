import frappe
from shree_polymer_ops.sync_api import process_stock_sync_event

def execute():
    # Test batch properties from screenshot: T5002, T25L19Z07, U2-Store - SPP INDIA
    print("Testing SABB item with patched process_stock_sync_event...")
    frappe.db.sql("DELETE FROM `tabStock Sync Event`") # Clear events to see the fresh one
    
    # Run the patched function
    process_stock_sync_event(
        item_code="T5002",
        warehouse="U2-Store - SPP INDIA",
        batch_no="T25L19Z07"
    )
    
    # Check what got logged
    event = frappe.db.sql("""
        SELECT name, item_code, warehouse, batch_no, available_qty 
        FROM `tabStock Sync Event` 
        ORDER BY creation DESC LIMIT 1
    """, as_dict=True)
    
    if event:
        print("Logged Event:")
        print(event[0])
    else:
        print("No event was logged.")
