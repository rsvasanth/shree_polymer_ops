import frappe
from frappe.utils import now, add_minutes

def check_logs():
    print("--- Ops Sync Request Logs (Latest 5) ---")
    sync_logs = frappe.get_all('Ops Sync Request Log', 
        fields=['name', 'request_type', 'status', 'creation', 'sync_error'], 
        order_by='creation desc', 
        limit=5
    )
    for log in sync_logs:
        print(f"{log.name} | {log.request_type} | {log.status} | {log.creation}")
        if log.sync_error:
            print(f"  Error: {log.sync_error}")

    print("\n--- Error Logs (Last 15 minutes) ---")
    error_logs = frappe.get_all('Error Log', 
        filters={'creation': ['>', add_minutes(now(), -15)]}, 
        fields=['name', 'method', 'title', 'creation'],
        order_by='creation desc'
    )
    for log in error_logs:
        print(f"{log.name} | {log.method or 'No Method'} | {log.title} | {log.creation}")

if __name__ == "__main__":
    frappe.connect()
    try:
        check_logs()
    finally:
        frappe.destroy()
