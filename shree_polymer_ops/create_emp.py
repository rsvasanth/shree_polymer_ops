
import frappe

def run():
    if not frappe.db.exists("Employee", "HR-EMP-00611"):
        doc = frappe.get_doc({
            "doctype": "Employee",
            "employee": "HR-EMP-00611",
            "employee_name": "Test Operator",
            "status": "Active",
            "company": "SPP"
        })
        doc.insert(ignore_permissions=True)
        frappe.db.commit()
        print("Employee HR-EMP-00611 created")
    else:
        print("Employee already exists")
