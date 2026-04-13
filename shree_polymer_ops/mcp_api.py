# -*- coding: utf-8 -*-
"""
MCP API — Whitelisted endpoints exposed to the Frappe MCP Server.

These methods are called by frappe_mcp_server.py via the Frappe REST API.
All methods require an authenticated API Key with System Manager role.
"""

import frappe


@frappe.whitelist()
def execute_sql(query: str, as_dict: bool = True):
    """
    Execute a raw SQL SELECT query against the Frappe database.

    Security:
    - Only SELECT statements are allowed (enforced here AND in the MCP server).
    - Caller must be authenticated via API Key with System Manager role.
    - This method is intentionally restricted to SELECT to prevent data mutation.

    Args:
        query   : A SQL SELECT statement. Table names use `tab` prefix,
                  e.g.  `tabStock Entry`,  `tabWork Order`
        as_dict : Return rows as list of dicts (True) or list of tuples (False)

    Returns:
        List of rows (dicts or tuples depending on as_dict flag)

    Example via REST:
        POST /api/method/shree_polymer_ops.mcp_api.execute_sql
        {
            "query": "SELECT name, stock_entry_type FROM `tabStock Entry` LIMIT 5",
            "as_dict": true
        }
    """
    # ── Security guard ────────────────────────────────────────────────────────
    frappe.only_for("System Manager")

    clean = query.strip().upper()
    if not clean.startswith("SELECT"):
        frappe.throw(
            "Only SELECT queries are permitted via execute_sql.",
            frappe.PermissionError,
        )

    # Block obviously dangerous patterns
    blocked = ["DROP ", "DELETE ", "UPDATE ", "INSERT ", "ALTER ", "TRUNCATE ",
               "CREATE ", "REPLACE ", "GRANT ", "REVOKE ", "EXEC ", "EXECUTE "]
    for keyword in blocked:
        if keyword in clean:
            frappe.throw(
                f"Blocked keyword '{keyword.strip()}' detected in query.",
                frappe.PermissionError,
            )

    # ── Execute ───────────────────────────────────────────────────────────────
    try:
        result = frappe.db.sql(query, as_dict=bool(as_dict))
        # Convert Row objects to plain dicts for JSON serialisation
        if as_dict:
            return [dict(row) for row in result]
        else:
            return [list(row) for row in result]
    except Exception as e:
        frappe.log_error(
            title="MCP execute_sql error",
            message=f"Query:\n{query}\n\nError:\n{frappe.get_traceback()}",
        )
        frappe.throw(f"SQL execution failed: {str(e)}")


@frappe.whitelist()
def ping():
    """Health check — returns site name and Frappe version."""
    return {
        "status":  "ok",
        "site":    frappe.local.site,
        "frappe":  frappe.__version__,
        "user":    frappe.session.user,
    }


@frappe.whitelist()
def get_site_summary():
    """
    Return a quick summary of the site useful for context-building:
    installed apps, company name, fiscal year, and key DocType counts.
    """
    frappe.only_for("System Manager")

    apps = frappe.get_installed_apps()

    company = frappe.db.get_value(
        "Company", {"is_group": 0}, "name"
    ) or "—"

    counts = {}
    for dt in ["Item", "BOM", "Work Order", "Stock Entry",
               "Sales Order", "Purchase Order", "Employee"]:
        try:
            counts[dt] = frappe.db.count(dt, {"docstatus": ["!=", 2]})
        except Exception:
            counts[dt] = "N/A"

    return {
        "site":             frappe.local.site,
        "company":          company,
        "installed_apps":   apps,
        "document_counts":  counts,
    }
