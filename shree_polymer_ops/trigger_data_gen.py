
import frappe
from shree_polymer_ops.generate_mixing_test_data import run as create_test_data

def run():
    print("🚀 Triggering test data generation...")
    create_test_data()
    frappe.db.commit()
    print("✅ Test data generation complete")

if __name__ == "__main__":
    run()
