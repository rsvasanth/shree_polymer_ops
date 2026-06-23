// Copyright (c) 2026, Shree Polymer Products and contributors
// For license information, please see license.txt

frappe.ui.form.on("Product Mould Definition", {
    refresh(frm) {
        // Button to explicitly resolve + fill the operations from the F-item BOM
        // via the two-hop chain (T -> P-BOM -> P -> F-BOM -> F). Shown only
        // when there's a chance of doing something useful: spp_ref is set, and
        // the operations grid is empty or the user wants to re-resolve.
        if (!frm.doc.spp_ref) return;

        frm.add_custom_button(
            __("Pull from F-BOM"),
            () => _pull_from_f_bom(frm),
            __("Operations"),
        );

        frm.add_custom_button(
            __("Pull Items from BOM"),
            () => _pull_items_from_bom(frm, true),
            __("Production Items"),
        );
    },

    spp_ref(frm) {
        // Auto-fill the Production Items (compound + shell) + Insert
        // Specification (shell weight) tables from the T-item's active BOM
        // when the user picks/changes Product (SPP Ref). Skipped on initial
        // render; only fills when the tables are empty so we never clobber
        // rows the user is mid-edit on (the explicit button re-pulls).
        if (!frm.doc.spp_ref) return;
        if (frm.is_new() === undefined) return;  // initial render
        if ((frm.doc.production_items || []).length > 0) return;

        _pull_items_from_bom(frm, false);
    },
});

function _pull_items_from_bom(frm, replace_existing) {
    if (!frm.doc.spp_ref) {
        frappe.msgprint(__("Set Product (SPP Ref) first."));
        return;
    }
    // Pass the current shell weight (if any) so a re-pull doesn't wipe a
    // value the user already entered in the Insert Specification.
    const shell_row = (frm.doc.insert_specifications || [])
        .find(r => (r.item_group || "").toLowerCase() === "shell");
    const shell_weight = shell_row ? shell_row.weight : 0;

    frappe.call({
        method: "shree_polymer_ops.finishing.resolve_bom_defaults_for_pmd",
        args: { spp_ref: frm.doc.spp_ref, shell_weight: shell_weight },
        freeze: replace_existing,
        freeze_message: __("Resolving from BOM..."),
        callback: ({ message }) => {
            if (!message || !message.ok) {
                if (replace_existing) {
                    frappe.msgprint({
                        title: __("Could not resolve from BOM"),
                        indicator: "orange",
                        message: (message && message.error) || __("Unknown error."),
                    });
                }
                return;
            }
            const apply = () => {
                frm.clear_table("production_items");
                frm.clear_table("insert_specifications");
                (message.production_items || []).forEach(r => {
                    const row = frm.add_child("production_items");
                    row.item = r.item;
                    row.item_group = r.item_group;
                });
                (message.insert_specs || []).forEach(r => {
                    const row = frm.add_child("insert_specifications");
                    row.item_code = r.item_code;
                    row.item_group = r.item_group;
                    row.weight = r.weight;
                    row.no_of_piece = r.no_of_piece;
                });
                frm.refresh_field("production_items");
                frm.refresh_field("insert_specifications");
                frappe.show_alert({
                    message: __("Pulled {0} production item(s) from {1}. Enter shell/insert weights and Save.",
                        [(message.production_items || []).length, message.source_bom]),
                    indicator: "blue",
                });
            };

            const has_rows = (frm.doc.production_items || []).length > 0
                || (frm.doc.insert_specifications || []).length > 0;
            if (replace_existing && has_rows) {
                frappe.confirm(
                    __("Replace the existing Production Items + Insert Specification rows with the BOM's?"),
                    apply,
                );
            } else {
                apply();
            }
        },
    });
}

function _pull_from_f_bom(frm) {
    if (!frm.doc.spp_ref) {
        frappe.msgprint(__("Set Product (SPP Ref) first."));
        return;
    }
    if ((frm.doc.operations || []).length > 0) {
        frappe.confirm(
            __("Operations table already has rows. Replace them with the F-BOM operations?"),
            () => _do_pull(frm, true),
        );
        return;
    }
    _do_pull(frm, false);
}

function _do_pull(frm, replace_existing) {
    frappe.call({
        method: "shree_polymer_ops.finishing.resolve_f_bom_for_pmd",
        args: { spp_ref: frm.doc.spp_ref },
        freeze: true,
        freeze_message: __("Resolving F-BOM..."),
        callback: ({ message }) => {
            if (!message || !message.ok) {
                frappe.msgprint({
                    title: __("Could not resolve F-BOM"),
                    indicator: "orange",
                    message: (message && message.error) || __("Unknown error."),
                });
                return;
            }

            const ops_list = (message.operations || []).map(o => `<li><b>${frappe.utils.escape_html(o)}</b></li>`).join("");
            frappe.confirm(
                __("Found F-item <b>{0}</b> via BOM <b>{1}</b>.<br><br>Operations to add:<ol>{2}</ol>",
                    [frappe.utils.escape_html(message.f_item),
                     frappe.utils.escape_html(message.source_bom),
                     ops_list]),
                () => {
                    if (replace_existing) {
                        frm.clear_table("operations");
                    }
                    (message.operations || []).forEach(op_name => {
                        const row = frm.add_child("operations");
                        row.operation = op_name;
                        row.is_mandatory = 1;
                    });
                    frm.set_value("seeded_from_bom", 1);
                    frm.set_value("source_bom", message.source_bom);
                    frm.refresh_field("operations");
                    frappe.show_alert({
                        message: __("{0} operations added from {1}. Review and Save.",
                            [(message.operations || []).length, message.source_bom]),
                        indicator: "green",
                    });
                },
            );
        },
    });
}
