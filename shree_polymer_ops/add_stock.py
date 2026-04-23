
import frappe

def run():
    # Create backdated receipt
    se = frappe.get_doc({
        'doctype': 'Stock Entry',
        'purpose': 'Material Receipt',
        'stock_entry_type': 'Material Receipt',
        'company': 'Shree Polymer Products',
        'posting_date': '2026-04-23',
        'posting_time': '00:01:00',
        'set_posting_time': 1, # MUST set this
        'items': [{
            'item_code': 'C_6122',
            't_warehouse': 'Compound Inspection - SPP',
            'qty': 1000, # Even more
            'batch_no': 'C_6122/26/04/22/008'
        }]
    })
    se.insert()
    se.submit()
    print(f"✅ Created and submitted Backdated Stock Entry (1000 Kg): {se.name}")

if __name__ == "__main__":
    run()
