
import frappe

def run():
    print("🔬 Diagnostic: Testing Frappe Transaction Control")
    
    title = "Diagnostic Note"
    frappe.db.delete("Note", {"title": title})
    frappe.db.commit()
    
    print(f"1. Exists before: {frappe.db.exists('Note', {'title': title})}")
    
    frappe.db.begin()
    n = frappe.get_doc({
        "doctype": "Note",
        "title": title,
        "content": "Diagnostic"
    })
    n.insert()
    print(f"2. Exists after insert (before rollback): {frappe.db.exists('Note', {'title': title})}")
    
    frappe.db.rollback()
    exists_after = frappe.db.exists('Note', {'title': title})
    print(f"3. Exists after rollback: {exists_after}")
    
    if exists_after:
        print("❌ ERROR: Rollback failed at the database level!")
    else:
        print("✅ SUCCESS: Rollback worked at the database level.")

if __name__ == "__main__":
    run()
