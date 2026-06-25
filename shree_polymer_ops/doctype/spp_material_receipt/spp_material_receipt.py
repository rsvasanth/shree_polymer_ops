import frappe
from frappe.model.document import Document
from frappe.utils import flt


class SPPMaterialReceipt(Document):
    def validate(self):
        self._guard_stock_entry_type()

    def on_update(self):
        self._stamp_source_stock_entry()

    def _guard_stock_entry_type(self):
        if not self.stock_entry:
            return
        se_type = frappe.db.get_value("Stock Entry", self.stock_entry, "stock_entry_type")
        if se_type and se_type != "Material Receipt":
            frappe.throw(
                f"Stock Entry {self.stock_entry} is a '{se_type}', not a Material Receipt."
            )

    def _stamp_source_stock_entry(self):
        """Write the captured SPP identity back onto the linked Material Receipt SE.

        The Console Stock Cache resolves spp_batch_no/mix_barcode per batch from
        the latest submitted `Stock Entry Detail` row that carries those custom
        fields (sync_api.get_stock_balances fallback, and the same fallback in
        the realtime delta + process impacted-balance paths). A native Material
        Receipt leaves them blank, so the cache shows NULL and downstream
        processes can't trace the stock. Stamping the SE Detail rows here makes
        every sync path pick the values up — no change to the sync path needed.

        Stamping a custom field does not move stock (no new SLE), so neither the
        SLE after_insert delta nor a process submission re-fires on its own. We
        therefore re-emit the stock sync event for each impacted batch ourselves
        — exactly as log_stock_sync_event_on_cancel does for the cancel case
        (stock identity changes with no new SLE) — so Console's delta sync
        refreshes the cache in real-time instead of waiting for a full snapshot.

        The matching Batch master is stamped too, but only when those custom
        fields exist on this site (they are probed, not assumed).
        """
        if not self.stock_entry:
            return

        batch_meta = frappe.get_meta("Batch")
        batch_has_spp = batch_meta.has_field("spp_batch_no")
        batch_has_barcode = batch_meta.has_field("barcode")

        for row in self.items:
            mix = (row.mix_barcode or "").strip()
            spp = (row.spp_batch_no or "").strip()
            if not mix and not spp:
                continue

            # 1) Stamp the source SE Detail rows (what the Stock Cache reads).
            sed_filters = {"parent": self.stock_entry, "item_code": row.item_code}
            if row.batch_no:
                sed_filters["batch_no"] = row.batch_no
            for sed_name in frappe.get_all(
                "Stock Entry Detail", filters=sed_filters, pluck="name"
            ):
                updates = {}
                if mix:
                    updates["mix_barcode"] = mix
                if spp:
                    updates["spp_batch_number"] = spp
                if updates:
                    frappe.db.set_value(
                        "Stock Entry Detail", sed_name, updates, update_modified=False
                    )

            # 2) Stamp the Batch master too, guarded — primary resolution source
            #    when those custom fields are present on this site.
            if row.batch_no:
                batch_updates = {}
                if spp and batch_has_spp:
                    batch_updates["spp_batch_no"] = spp
                if mix and batch_has_barcode:
                    batch_updates["barcode"] = mix
                if batch_updates:
                    frappe.db.set_value(
                        "Batch", row.batch_no, batch_updates, update_modified=False
                    )

            # 3) Re-emit the stock sync event so the Console cache refreshes the
            #    corrected identity in real-time (Console is batch-driven, so
            #    rows without a batch are skipped by the event processor anyway).
            if row.batch_no and row.warehouse:
                frappe.enqueue(
                    "shree_polymer_ops.sync_api.process_stock_sync_event",
                    queue="short",
                    item_code=row.item_code,
                    warehouse=row.warehouse,
                    batch_no=row.batch_no,
                    mix_barcode=mix or None,
                    spp_batch_number=spp or None,
                    enqueue_after_commit=True,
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
