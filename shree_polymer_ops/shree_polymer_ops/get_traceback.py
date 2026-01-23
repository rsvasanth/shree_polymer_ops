
import frappe

def run():
    latest_failed = frappe.get_all(
        "MES Transaction Log",
        filters={"status": "Failed"},
        fields=["name", "error_message", "creation"],
        order_by="creation desc",
        limit=1
    )
    
    if not latest_failed:
        print("❌ No failed transactions found")
        return
        
    log = latest_failed[0]
    print(f"🔹 Failed Transaction: {log.name} (Created: {log.creation})")
    print("\n🔹 Error Message / Traceback:")
    print("-" * 40)
    print(log.error_message)
    print("-" * 40)

if __name__ == "__main__":
    run()
