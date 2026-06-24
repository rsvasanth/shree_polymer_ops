import frappe
from frappe.model.document import Document
from frappe.utils import flt


class SPPMaterialReceipt(Document):
    def validate(self):
        self._guard_stock_entry_type()

    def _guard_stock_entry_type(self):
        if not self.stock_entry:
            return
        se_type = frappe.db.get_value("Stock Entry", self.stock_entry, "stock_entry_type")
        if se_type and se_type != "Material Receipt":
            frappe.throw(
                f"Stock Entry {self.stock_entry} is a '{se_type}', not a Material Receipt."
            )


@frappe.whitelist()
def pull_items_from_stock_entry(stock_entry):
    """Read the SE Detail rows and return them pre-formatted for the items table."""
    if not stock_entry:
        return []
    rows = frappe.get_all(
        "Stock Entry Detail",
        filters={"parent": stock_entry},
        fields=[
            "item_code", "item_name", "batch_no",
            "mix_barcode", "spp_batch_number",
            "qty", "uom", "t_warehouse",
        ],
        order_by="idx",
    )
    items = []
    for r in rows:
        items.append({
            "item_code": r.item_code,
            "item_name": r.item_name,
            "batch_no": r.batch_no,
            "mix_barcode": r.mix_barcode or "",
            "spp_batch_no": r.spp_batch_number or "",
            "qty": flt(r.qty),
            "uom": r.uom or "Kg",
            "warehouse": r.t_warehouse or "",
        })
    return items
