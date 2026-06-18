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
            __("Pull Shell from BOM"),
            () => _pull_shell_from_bom(frm),
            __("Shell"),
        );
    },
});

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

function _pull_shell_from_bom(frm) {
    if (!frm.doc.spp_ref) {
        frappe.msgprint(__("Set Product (SPP Ref) first."));
        return;
    }
    frappe.call({
        method: "shree_polymer_ops.finishing.resolve_shell_for_pmd",
        args: { spp_ref: frm.doc.spp_ref },
        freeze: true,
        freeze_message: __("Resolving Shell from BOM..."),
        callback: ({ message }) => {
            if (!message || !message.ok) {
                frappe.msgprint({
                    title: __("Could not resolve Shell"),
                    indicator: "orange",
                    message: (message && message.error) || __("Unknown error."),
                });
                return;
            }
            if (!message.has_shell) {
                frappe.confirm(
                    __("No Shell-group item found on the active BOM for <b>{0}</b>.<br>Clear Has Shell on this PMD?",
                        [frappe.utils.escape_html(frm.doc.spp_ref)]),
                    () => {
                        frm.set_value("has_shell", 0);
                        frm.set_value("shell_item", null);
                        frappe.show_alert({ message: __("Shell cleared."), indicator: "blue" });
                    },
                );
                return;
            }
            frappe.confirm(
                __("Found Shell item <b>{0}</b> on BOM <b>{1}</b>.<br>Apply to this PMD?",
                    [frappe.utils.escape_html(message.shell_item),
                     frappe.utils.escape_html(message.source_bom)]),
                () => {
                    frm.set_value("has_shell", 1);
                    frm.set_value("shell_item", message.shell_item);
                    frappe.show_alert({
                        message: __("Shell item set. Enter Shell Weight (gms / piece) and Save."),
                        indicator: "green",
                    });
                },
            );
        },
    });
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
