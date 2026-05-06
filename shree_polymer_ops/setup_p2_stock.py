import frappe


def run():
    actives = frappe.db.sql("""
        SELECT name, sheeting_clip, spp_batch_number, is_retired
        FROM `tabItem Clip Mapping`
        WHERE sheeting_clip = 'CLIP-LIVE-01'
        ORDER BY creation DESC
        LIMIT 10
    """, as_dict=True)
    print("=== CLIP-LIVE-01 mappings ===")
    for a in actives:
        print(f"  {a.name} | is_retired={a.is_retired} | spp_batch={a.spp_batch_number}")

    # Retire all active ones
    live = [a for a in actives if not a.is_retired]
    for a in live:
        frappe.db.set_value("Item Clip Mapping", a.name, "is_retired", 1)
        print(f"  → Retired {a.name}")
    if live:
        frappe.db.commit()
        print("Done")
    else:
        print("Already free")
