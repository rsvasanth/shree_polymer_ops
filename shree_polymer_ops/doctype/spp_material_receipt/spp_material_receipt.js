frappe.ui.form.on("SPP Material Receipt", {
    refresh(frm) {
        frm.set_query("stock_entry", () => ({
            filters: { stock_entry_type: "Material Receipt", docstatus: 1 },
        }));

        frm.add_custom_button(__("Pull Items from SE"), () => {
            if (!frm.doc.stock_entry) {
                frappe.msgprint(__("Select a Stock Entry first."));
                return;
            }
            frappe.confirm(
                __("This will replace all item rows with the SE Detail rows. Continue?"),
                () => _pull_items(frm)
            );
        });
    },

    stock_entry(frm) {
        if (!frm.doc.stock_entry) return;
        if ((frm.doc.items || []).length > 0) return;
        _pull_items(frm);
    },
});

function _pull_items(frm) {
    frappe.call({
        method:
            "shree_polymer_ops.doctype.spp_material_receipt.spp_material_receipt.pull_items_from_stock_entry",
        args: { stock_entry: frm.doc.stock_entry },
        callback(r) {
            if (!r.message || !r.message.length) {
                frappe.msgprint(__("No items found on this Stock Entry."));
                return;
            }
            frm.clear_table("items");
            for (const row of r.message) {
                const child = frm.add_child("items");
                Object.assign(child, row);
            }
            frm.refresh_field("items");
            frappe.show_alert({
                message: __("{0} item(s) pulled from SE", [r.message.length]),
                indicator: "green",
            });
        },
    });
}
