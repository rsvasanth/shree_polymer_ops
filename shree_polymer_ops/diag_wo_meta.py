
import frappe

def run():
    meta = frappe.get_meta('Work Order')
    ns = meta.get_field('naming_series')
    if ns:
        print(f"Naming Series Options:\n{ns.options}")
        print(f"Naming Series Default: {ns.default}")
        options_list = [o.strip() for o in ns.options.split('\n') if o.strip()]
        if ns.default and ns.default not in options_list:
            print(f"❌ MISMATCH: {ns.default} not in options!")
            
            # Auto-fix if mismatched
            if options_list:
                print(f"🔧 Fixing default to {options_list[0]}")
                frappe.db.set_value("DocType", "Work Order", "naming_series_default", options_list[0])
                frappe.db.commit()
                print("✅ Fixed")
    else:
        print("naming_series field not found")

if __name__ == "__main__":
    run()
