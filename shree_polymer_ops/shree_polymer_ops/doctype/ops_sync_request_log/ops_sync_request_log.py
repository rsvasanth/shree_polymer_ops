# -*- coding: utf-8 -*-
# Copyright (c) 2026, Shree Polymer and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class OpsSyncRequestLog(Document):
    pass


def log_sync_request(
    request_type: str,
    status: str = "Success",
    record_count: int = 0,
    warehouse_count: int = 0,
    response_time_ms: int = 0,
    data_size_kb: float = 0,
    sync_mode: str = None,
    since_timestamp: str = None,
    warehouses_requested: str = None,
    error_message: str = None,
    console_id: str = None,
    client_ip: str = None,
    synced_items: str = None
):
    """
    Helper function to create a sync request log entry.
    Called by sync_api functions to log their activity.
    """
    try:
        # Try to get console info from request headers
        if not console_id:
            console_id = frappe.request.headers.get("X-Console-ID", "Unknown")
        if not client_ip:
            client_ip = frappe.request.remote_addr or frappe.local.request_ip
            
        console_name = None
        if console_id and console_id != "Unknown":
            console_name = frappe.db.get_value("Console Registry", console_id, "console_name")
        
        doc = frappe.get_doc({
            "doctype": "Ops Sync Request Log",
            "request_type": request_type,
            "console_id": console_id,
            "console_name": console_name,
            "status": status,
            "request_timestamp": frappe.utils.now(),
            "client_ip": client_ip,
            "record_count": record_count,
            "warehouse_count": warehouse_count,
            "response_time_ms": response_time_ms,
            "data_size_kb": data_size_kb,
            "sync_mode": sync_mode,
            "since_timestamp": since_timestamp,
            "warehouses_requested": warehouses_requested,
            "error_message": error_message,
            "synced_items": synced_items
        })
        doc.insert(ignore_permissions=True)
        frappe.db.commit()
        
        return doc.name
    except Exception as e:
        # Don't let logging failures break the actual sync
        frappe.log_error(f"Failed to log sync request: {str(e)}", "Sync Request Logging Error")
        return None
