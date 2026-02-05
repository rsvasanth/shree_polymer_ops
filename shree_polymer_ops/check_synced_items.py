import frappe

def check_synced_items():
    log = frappe.get_all('Ops Sync Request Log', 
        filters={'request_type': 'Delta'}, 
        fields=['name', 'status', 'synced_items', 'record_count'], 
        order_by='creation desc', 
        limit=1
    )
    if not log:
        print("No Delta logs found")
        return
    
    log = log[0]
    print(f"Log Name: {log.name}")
    print(f"Status: {log.status}")
    print(f"Record Count: {log.record_count}")
    print(f"Synced Items (first 1000 chars):")
    if log.synced_items:
        print(log.synced_items[:1000])
    else:
        print("None")

if __name__ == "__main__":
    frappe.connect()
    try:
        check_synced_items()
    finally:
        frappe.destroy()
