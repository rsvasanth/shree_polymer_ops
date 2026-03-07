import frappe

def execute():
    frappe.init(site="sppmaster.local")
    frappe.connect()
    
    doc = frappe.get_doc("Stock Ledger Entry", "6257e9b4ec")
    mix_barcode, spp_batch_number, batch_no = None, None, doc.batch_no
    
    print(f"Start batch_no: {batch_no}")

    if doc.voucher_type == "Stock Entry" and doc.voucher_detail_no:
        sed = frappe.db.get_value(
            "Stock Entry Detail", 
            doc.voucher_detail_no, 
            ["mix_barcode", "spp_batch_number", "batch_no"], 
            as_dict=True
        )
        if sed:
            mix_barcode = sed.mix_barcode
            spp_batch_number = sed.spp_batch_number
            batch_no = sed.batch_no or batch_no
            
    print(f"After SED batch_no: {batch_no}")

    if not batch_no and doc.get("serial_and_batch_bundle"):
        sabb_batch = frappe.db.get_value(
            "Serial and Batch Entry",
            {"parent": doc.serial_and_batch_bundle},
            "batch_no",
            order_by="idx ASC"
        )
        if sabb_batch:
            batch_no = sabb_batch
            
    print(f"After SABB batch_no: {batch_no}")

