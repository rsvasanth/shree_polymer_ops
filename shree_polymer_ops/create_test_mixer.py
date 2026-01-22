
import frappe

def create_test_data():
    role_name = "Mixing Operator"
    user_email = "test_mixer@spp.com"
    emp_id = "EMP-MIX001"
    emp_name = "Test Mixer"

    print(f"Checking for role: {role_name}")
    if not frappe.db.exists("Role", role_name):
        print(f"Creating role: {role_name}")
        frappe.get_doc({
            "doctype": "Role",
            "role_name": role_name
        }).insert(ignore_permissions=True)
    
    print(f"Checking for user: {user_email}")
    if not frappe.db.exists("User", user_email):
        print(f"Creating user: {user_email}")
        user = frappe.get_doc({
            "doctype": "User",
            "email": user_email,
            "first_name": "Test",
            "last_name": "Mixer",
            "send_welcome_email": 0,
            "user_type": "System User"
        })
        user.insert(ignore_permissions=True)
        user.add_roles(role_name, "Manufacturing User")
    else:
        user = frappe.get_doc("User", user_email)
        user.add_roles(role_name, "Manufacturing User")
    
    print(f"Checking for employee: {emp_id} or user: {user_email}")
    existing_emp = frappe.db.get_value("Employee", {"user_id": user_email}, "name")
    if existing_emp:
        print(f"Updating existing employee: {existing_emp}")
        emp = frappe.get_doc("Employee", existing_emp)
        emp.status = "Active"
        emp.employee_name = emp_name
        emp.save(ignore_permissions=True)
    elif not frappe.db.exists("Employee", emp_id):
        print(f"Creating employee: {emp_id}")
        frappe.get_doc({
            "doctype": "Employee",
            "employee_number": emp_id,
            "employee_name": emp_name,
            "first_name": "Test",
            "user_id": user_email,
            "status": "Active",
            "date_of_joining": frappe.utils.today(),
            "date_of_birth": "1990-01-01",
            "aadhaar_number": "123412341234",
            "category": "Staff",
            "gender": "Male",
            "company": frappe.db.get_value("Company", {}, "name") or "Shree Polymer Products"
        }).insert(ignore_permissions=True)
    
    frappe.db.commit()
    print("Done!")

if __name__ == "__main__":
    create_test_data()
