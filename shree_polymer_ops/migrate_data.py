
import frappe
import json
import os
from frappe.database.mariadb.database import MariaDBDatabase

def get_other_db(site):
    bench_root = os.getcwd()
    if not os.path.exists(os.path.join(bench_root, "sites")):
        bench_root = os.path.dirname(bench_root)
    
    conf_path = os.path.join(bench_root, "sites", site, "site_config.json")
    if not os.path.exists(conf_path):
        conf_path = f"/home/friday/frappe-dev/sites/{site}/site_config.json"
        
    with open(conf_path, "r") as f:
        conf = json.load(f)
    
    return MariaDBDatabase(
        host=conf.get("db_host", "localhost"),
        user=conf.get("db_name"),
        password=conf.get("db_password"),
        cur_db_name=conf.get("db_name"),
        port=conf.get("db_port", 3306)
    )

def ensure_hsn():
    hsn = "12345678"
    if not frappe.db.exists("GST HSN Code", hsn):
        frappe.db.sql("insert ignore into `tabGST HSN Code` (name, description, creation, modified) values (%s, %s, now(), now())", (hsn, "Dummy HSN"))
    return hsn

def ensure_item(item_name, source_db):
    if not frappe.db.exists("Item", item_name):
        print(f"📦 Creating missing Item: {item_name}")
        ensure_hsn()
        # Direct SQL insert to bypass strict validations (India Compliance, etc)
        frappe.db.sql("""
            insert ignore into tabItem 
            (name, item_code, item_name, item_group, stock_uom, gst_hsn_code, is_stock_item, creation, modified) 
            values (%s, %s, %s, %s, %s, %s, %s, now(), now())
        """, (item_name, item_name, item_name, "All Item Groups", "Nos", "12345678", 1))
        return True
    return True

def ensure_asset(asset_name, source_db):
    if not frappe.db.exists("Asset", asset_name):
        print(f"🏗️ Creating missing Asset: {asset_name}")
        ensure_item(asset_name, source_db) # Ensure Item exists first
        # Direct SQL insert for Asset too
        frappe.db.sql("""
            insert ignore into tabAsset 
            (name, asset_name, item_code, location, status, is_existing_asset, available_for_use_date, 
             gross_purchase_amount, purchase_date, calculate_depreciation, creation, modified) 
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now(), now())
        """, (asset_name, asset_name, asset_name, "Factory 1", "Submitted", 1, "2023-01-01", 1.0, "2023-01-01", 0))
        return True
    return True

def migrate_mould_specifications():
    source_site = "spp15.local"
    source_db = get_other_db(source_site)
    moulds = source_db.sql("select * from `tabMould Specification` order by creation asc", as_dict=True)
    added = 0
    updated = 0
    failed = 0
    for m in moulds:
        try:
            m_name = m.name
            if m.get("mould_ref"): ensure_asset(m.mould_ref, source_db)
            if m.get("compound_code"): ensure_item(m.compound_code, source_db)
            if m.get("spp_ref"): ensure_item(m.spp_ref, source_db)
            
            children = source_db.sql("select * from `tabBlank Specification` where parent = %s", (m_name,), as_dict=True)
            m_dict = dict(m)
            m_dict.pop("modified", None)
            m_dict.pop("creation", None)
            m_dict.pop("owner", None)
            m_dict.pop("modified_by", None)
            m_dict.pop("docstatus", None)
            m_dict.pop("amended_from", None)
            
            cleaned_children = []
            for child in children:
                c_dict = dict(child)
                c_dict.pop("name", None)
                c_dict.pop("parent", None)
                c_dict.pop("parenttype", None)
                c_dict.pop("parentfield", None)
                c_dict.pop("modified", None)
                c_dict.pop("creation", None)
                cleaned_children.append(c_dict)
            m_dict["blank_specifications"] = cleaned_children
            
            if frappe.db.exists("Mould Specification", m_name):
                doc = frappe.get_doc("Mould Specification", m_name)
                doc.set("blank_specifications", [])
                doc.update(m_dict)
                doc.flags.ignore_validate = True
                doc.save(ignore_permissions=True)
                updated += 1
            else:
                doc = frappe.new_doc("Mould Specification")
                doc.update(m_dict)
                doc.flags.ignore_validate = True
                doc.flags.ignore_mandatory = True
                doc.insert(ignore_permissions=True)
                added += 1
        except Exception as e:
            print(f"❌ Failed to migrate {m.get('name')}: {str(e)}")
            failed += 1
    frappe.db.commit()
    print(f"✅ Finished Mould Specs: {added} added, {updated} updated, {failed} failed.")
