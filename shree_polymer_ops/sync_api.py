# -*- coding: utf-8 -*-
# Copyright (c) 2026, Shree Polymer and contributors
# For license information, please see license.txt

"""
Master Data Sync APIs
Provides optimized data endpoints for console offline caching.
Based on ERPNext Manufacturing Dependencies Research.
"""

import frappe
import time
import sys
import json


@frappe.whitelist()
def ping():
	"""Lightweight endpoint for console health checks."""
	return {"status": "success", "message": "pong"}


@frappe.whitelist()
def check_previous_rejection(item_code, batch_no):
	"""
	Check if there is a previously rejected Quality Inspection for this batch.
	Used by the Console to trigger mandatory 'Retest Reason' field.
	"""
	existing_rejection = frappe.db.get_value(
		"Quality Inspection",
		{"item_code": item_code, "batch_no": batch_no, "status": "Rejected", "docstatus": ["!=", 2]},
		["name", "creation"],
		as_dict=True,
		order_by="creation desc"
	)
	
	if existing_rejection:
		return {
			"is_retest": True,
			"previous_rejection_date": existing_rejection.creation,
			"previous_rejection_name": existing_rejection.name
		}
	
	return {"is_retest": False}


@frappe.whitelist()
def register_oauth_client(client_name, redirect_uri, instance_id=None):
	"""
	Register (or update) an OAuth 2.0 Client for a console instance.

	Called during console device registration to obtain OAuth credentials
	for the per-user Authorization Code flow.

	Args:
		client_name: Display name for the OAuth Client (e.g. "MES Console - MIX-01")
		redirect_uri: The console's OAuth callback URL
		instance_id: Optional console instance ID for tracking

	Returns:
		dict with client_id and (on first registration) client_secret
	"""
	# Security: Only System Managers can register OAuth clients
	frappe.only_for("System Manager")
	
	if not client_name or not redirect_uri:
		frappe.throw("client_name and redirect_uri are required.")

	# Check if client already exists for this name
	existing = frappe.db.get_value("OAuth Client", {"app_name": client_name}, "name")

	if existing:
		client = frappe.get_doc("OAuth Client", existing)
		client.redirect_uris = redirect_uri
		# Take the first one as default if multiple provided
		client.default_redirect_uri = redirect_uri.split()[0] if redirect_uri else ""
		client.save(ignore_permissions=True)
		frappe.db.commit()

		return {
			"status": "success",
			"client_id": client.client_id,
			"message": f"OAuth Client '{client_name}' updated. Secret unchanged."
		}

	# Create new OAuth Client
	client = frappe.get_doc({
		"doctype": "OAuth Client",
		"app_name": client_name,
		"scopes": "all openid",
		"redirect_uris": redirect_uri,
		"default_redirect_uri": redirect_uri.split()[0] if redirect_uri else "",
		"grant_type": "Authorization Code",
		"response_type": "Code",
		"skip_authorization": 1,  # Trusted first-party app — no user consent screen
	})
	client.insert(ignore_permissions=True)
	frappe.db.commit()

	# Retrieve the auto-generated secret (only returned once)
	client_secret = client.get_password("client_secret")

	return {
		"status": "success",
		"client_id": client.client_id,
		"client_secret": client_secret,
		"message": f"OAuth Client '{client_name}' created. Store the secret securely."
	}


@frappe.whitelist()
def register_console(instance_id, console_url, webhook_secret, console_name=None):
	"""
	Register a Console instance for real-time updates.
	Called by the Console on startup or manual registration.
	"""
	# Security: Only System Managers can register consoles
	frappe.only_for("System Manager")
	
	if not instance_id or not console_url or not webhook_secret:
		frappe.throw("Instance ID, Console URL, and Webhook Secret are required.")
	
	if frappe.db.exists("Console Registry", instance_id):
		doc = frappe.get_doc("Console Registry", instance_id)
		doc.console_url = console_url
		doc.webhook_secret = webhook_secret
		if console_name:
			doc.console_name = console_name
		doc.is_active = 1
		doc.save(ignore_permissions=True)
	else:
		frappe.get_doc({
			"doctype": "Console Registry",
			"instance_id": instance_id,
			"console_url": console_url,
			"webhook_secret": webhook_secret,
			"console_name": console_name or instance_id,
			"is_active": 1
		}).insert(ignore_permissions=True)
	
	return {"status": "success", "message": f"Console {instance_id} registered successfully."}


def trigger_console_sync(doc, method=None):
	"""
	Background task to notify registered consoles of a change.
	Hooked to on_update of master doctypes.
	"""
	# Debounce: We could add logic here to avoid notification storms
	# For now, we just enqueue the notification
	frappe.enqueue(
		"shree_polymer_ops.sync_api.notify_consoles",
		doctype=doc.doctype,
		docname=doc.name,
		sync_event=method,
		now=frappe.flags.in_test,
		enqueue_after_commit=True
	)


def notify_consoles(doctype, docname, sync_event):
	"""Send HMAC-signed POST requests to all active registered consoles.

	Each console has its own webhook_secret (Password field in Console Registry).
	We compute an HMAC-SHA256 signature over the JSON payload using that secret
	and send it in the ``X-Hub-Signature-256`` header (GitHub-style).

	The console verifies the signature to authenticate the request — no tokens,
	no sessions, no custom OAuth. Standard webhook pattern.
	"""
	import hashlib
	import hmac
	from frappe.integrations.utils import make_post_request

	active_consoles = frappe.get_all(
		"Console Registry",
		filters={"is_active": 1},
		fields=["name", "instance_id", "console_url", "console_name"]
	)

	payload = {
		"doctype": doctype,
		"docname": docname,
		"event": sync_event
	}

	payload_json = json.dumps(payload, sort_keys=True)
	data_size = sys.getsizeof(payload_json) / 1024.0

	for console_data in active_consoles:
		start_time = time.time()
		log = frappe.get_doc({
			"doctype": "Ops Sync Request Log",
			"request_type": "Real-time Notification",
			"direction": "Outbound",
			"console_id": console_data.instance_id,
			"console_name": console_data.console_name,
			"request_timestamp": frappe.utils.now(),
			"status": "In Progress",
			"data_size_kb": data_size,
			"error_message": f"Trigger: {doctype} {docname} ({sync_event})"
		})
		log.insert(ignore_permissions=True)
		frappe.db.commit()

		console = frappe.get_doc("Console Registry", console_data.name)
		try:
			url = f"{console.console_url}/api/method/shree_polymer_console.shree_polymer_console.sync_handler.trigger_realtime_sync"

			# HMAC-SHA256 signature over the canonical JSON payload
			secret = console.get_password("webhook_secret")
			signature = hmac.new(
				secret.encode("utf-8"),
				payload_json.encode("utf-8"),
				hashlib.sha256
			).hexdigest()

			headers = {
				"Content-Type": "application/json",
				"X-Hub-Signature-256": f"sha256={signature}",
				# HMAC signature is sufficient - raw secret removed for security
			}

			make_post_request(url, headers=headers, data=payload_json)

			log.status = "Success"
			log.response_time_ms = int((time.time() - start_time) * 1000)
			log.save(ignore_permissions=True)

			console.last_ping_time = frappe.utils.now()
			console.connection_status = "Online"
			console.save(ignore_permissions=True)

		except Exception as e:
			error_str = str(e)
			print(f"❌ Failed to notify console {console.instance_id}: {error_str}")

			log.status = "Failed"
			log.error_message = error_str
			log.response_time_ms = int((time.time() - start_time) * 1000)
			log.save(ignore_permissions=True)

			console.connection_status = "Offline"
			if "401" in error_str or "403" in error_str:
				console.connection_status = "Auth Error"
			console.save(ignore_permissions=True)

	frappe.db.commit()


@frappe.whitelist()
def get_console_bootstrap_data():
	"""
	Get consolidated master data for console offline cache.
	Includes all manufacturing dependencies for offline MES operations.
	
	Returns:
		dict: Complete manufacturing master data
	"""
	import time
	import sys
	from shree_polymer_ops.shree_polymer_ops.doctype.ops_sync_request_log.ops_sync_request_log import log_sync_request
	
	start_time = time.time()
	
	try:
		data = {
			"items": get_items(),
			"item_groups": get_item_groups(),
			"boms": get_boms(),
			"bom_items": get_bom_items(),
			"warehouses": get_warehouses(),
			"workstations": get_workstations(),
			"operations": get_operations(),
			"routing": get_routing(),
			"uoms": get_uoms(),
			"quality_parameters": get_quality_parameters(),
			"quality_templates": get_quality_templates(),
			"quality_template_params": get_quality_template_params(),
			"batch_settings": get_batch_settings(),
			"open_work_orders": get_open_work_orders(),
			"open_delivery_notes": get_open_delivery_notes(),
			"users": get_users(),
			"employees": get_employees()
		}
		
		# Calculate metrics
		record_count = sum(len(v) for v in data.values() if isinstance(v, list))
		response_time_ms = int((time.time() - start_time) * 1000)
		data_size_kb = sys.getsizeof(str(data)) / 1024
		
		# Log success
		log_sync_request(
			request_type="Bootstrap",
			status="Success",
			record_count=record_count,
			response_time_ms=response_time_ms,
			data_size_kb=round(data_size_kb, 2)
		)
		
		return data
		
	except Exception as e:
		response_time_ms = int((time.time() - start_time) * 1000)
		log_sync_request(
			request_type="Bootstrap",
			status="Failed",
			response_time_ms=response_time_ms,
			error_message=str(e)
		)
		frappe.log_error(f"Console bootstrap failed: {str(e)}", "Sync API Error")
		raise



@frappe.whitelist()
def get_master_updates(last_sync_time=None, doctypes=None, sync_map=None):
	"""
	Get only master data modified since last_sync_time.
	Supports granular per-doctype timestamps via sync_map.
	"""
	import json as _json

	# Build the per-doctype timestamp map
	if sync_map:
		# New path: each doctype has its own timestamp
		if isinstance(sync_map, str):
			sync_map = _json.loads(sync_map)
		dt_ts_map = sync_map
	elif doctypes:
		# Legacy path: same timestamp for all doctypes
		if isinstance(doctypes, str):
			doctypes = _json.loads(doctypes)
		dt_ts_map = {dt: last_sync_time for dt in doctypes}
	else:
		return {}

	result = {}
	
	# Mapping of Sync DocType to Retrieval Function
	mapping = {
		"Item Group": get_item_groups,
		"UOM": get_uoms,
		"Warehouse": get_warehouses,
		"Item": get_items,
		"Quality Parameter": get_quality_parameters,
		"Quality Inspection Template": get_quality_templates,
		"Quality Template Parameter": get_quality_template_params,
		"SPP Defect Type": get_spp_defect_types,
		"SPP Inspection Template": get_spp_inspection_templates,
		"SPP Inspection Template Defect": get_spp_inspection_template_defects,
		"Workstation": get_workstations,
		"Operation": get_operations,
		"BOM": get_boms,
		"Employee": get_employees,
		"Deflashing Vendor": get_deflashing_vendors,
		"User": get_users,
		"Batch": get_batches,
		"Sheeting Clip": get_sheeting_clips,
		"Quality Inspection": get_rejected_quality_inspections,
		"Shift Type": get_shift_types,
		"Blanking Bin": get_blanking_bins,
		"Mould Specification": get_mould_specifications,
		"Product Mould Definition": get_product_mould_definitions,
		"SPP Material Receipt": get_spp_material_receipts,
		"Work Plan Item Target": get_work_plan_item_targets,
		"Asset": get_assets,
	}

	# 1. Capture server time immediately to ensure consistent deltas
	server_time = frappe.utils.now()

	for dt, ts in dt_ts_map.items():
		if dt in mapping:
			result[dt] = mapping[dt](last_sync_time=ts)

	# 2. Optimized Child Tables: Only pull children for the parents in the current delta
	if "BOM" in result and result["BOM"]:
		bom_names = [b.name for b in result["BOM"]]
		result["bom_items"] = get_bom_items(bom_names=bom_names)
	
	if "Quality Inspection Template" in result and result["Quality Inspection Template"]:
		template_names = [t.name for t in result["Quality Inspection Template"]]
		result["Quality Template Parameter"] = get_quality_template_params(template_names=template_names)

	# SPP Inspection Template child fetch — mirror the Quality Template pattern
	if "SPP Inspection Template" in result and result["SPP Inspection Template"]:
		spp_template_names = [t.name for t in result["SPP Inspection Template"]]
		result["SPP Inspection Template Defect"] = get_spp_inspection_template_defects(
			template_names=spp_template_names
		)

	if "Quality Inspection" in result and result["Quality Inspection"]:
		qi_names = [q.name for q in result["Quality Inspection"]]
		result["quality_inspection_readings"] = get_quality_inspection_readings(qi_names=qi_names)
		
	result["server_time"] = server_time
	return result

def get_items(last_sync_time=None):
	"""Get comprehensive item data with manufacturing fields."""
	fields = _get_fields("Item", [
		"name", "item_code", "item_name", "item_group", "stock_uom", 
		"has_batch_no", "create_new_batch", "batch_number_series", 
		"has_expiry_date", "retain_sample", "sample_quantity",
		"has_serial_no", "serial_no_series", "shelf_life_in_days",
		"end_of_life", "default_material_request_type", "valuation_method",
		"weight_per_unit", "weight_uom", "allow_negative_stock",
		"inspection_required_before_purchase", "quality_inspection_template",
		"inspection_required_before_delivery", "include_item_in_manufacturing",
		"is_sub_contracted_item", "default_bom", "allow_alternative_item",
		"is_stock_item", "item_aging", "modified"
	])
	
	filters = {"disabled": 0}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
		
	return frappe.get_all("Item", fields=fields, filters=filters)


def get_batches(last_sync_time=None):
	"""Get batch data for synchronization."""
	fields = _get_fields("Batch", [
		"name", "item_code", "batch_id", "expiry_date", 
		"manufacturing_date", "spp_batch_no", "barcode", "disabled", "modified"
	])
	
	filters = {"disabled": 0}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
		
	return frappe.get_all("Batch", fields=fields, filters=filters, limit=1000, order_by="modified asc")


def get_sheeting_clips(last_sync_time=None):
	"""Get sheeting clips with barcode data."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
		
	return frappe.get_all(
		"Sheeting Clip", 
		fields=["name", "clip_name", "barcode_text", "modified"], 
		filters=filters,
		limit=1000
	)


def get_item_groups(last_sync_time=None):
	"""Get item groups with hierarchical structure."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all(
		"Item Group",
		filters=filters,
		fields=["name", "parent_item_group", "is_group", "modified"],
		limit=500
	)


def get_boms(last_sync_time=None):
	"""Get Bill of Materials with all manufacturing details."""
	filters = {"is_active": 1}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	boms = frappe.get_all(
		"BOM",
		filters=filters,
		fields=[
			"name", "item", "item_name", "quantity", "uom", "with_operations",
			"routing", "allow_alternative_item", "transfer_material_against",
			"rm_cost_as_per", "process_loss_percentage", "process_loss_qty",
			"is_default", "modified"
		],
		limit=5000
	)
	
	# Fetch primary operation/workstation for each BOM
	for bom in boms:
		op_data = frappe.db.get_value(
			"BOM Operation",
			{"parent": bom.name},
			["operation", "workstation"],
			as_dict=True,
			order_by="idx asc"
		)
		if op_data:
			bom["operation"] = op_data.operation
			bom["workstation"] = op_data.workstation
		else:
			bom["operation"] = None
			bom["workstation"] = None
			
	return boms


def get_bom_items(bom_name=None, bom_names=None):
	"""Get BOM items (raw materials) for specific BOM or all active BOMs."""
	filters = {}
	if bom_name:
		filters["parent"] = bom_name
	if bom_names:
		filters["parent"] = ["in", bom_names]
	
	fields = _get_fields("BOM Item", [
		"parent", "item_code", "item_name", "qty", "rate", "amount",
		"stock_uom", "uom", "conversion_factor", "source_warehouse",
		"operation", "allow_alternative_item", "has_variants"
	])
	
	return frappe.get_all(
		"BOM Item",
		filters=filters,
		fields=fields,
		limit=100000
	)


def get_warehouses(last_sync_time=None):
	"""Get warehouses with hierarchical structure and types."""
	fields = _get_fields("Warehouse", [
		"name", "warehouse_name", "parent_warehouse", "is_group",
		"warehouse_type", "company", "account", "modified"
	])
	filters = {"disabled": 0}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all(
		"Warehouse",
		filters=filters,
		fields=fields,
		limit=500
	)


def get_workstations(last_sync_time=None):
	"""Get workstations with production capacity details."""
	fields = _get_fields("Workstation", [
		"name", "workstation_name", "workstation_type", "production_capacity",
		"hour_rate", "hour_rate_electricity", "hour_rate_consumable", 
		"hour_rate_rent", "hour_rate_labour", "holiday_list", "description", "modified"
	])
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all("Workstation", fields=fields, filters=filters)


def get_workstation_working_hours(workstation_name=None):
	"""Get detailed working hours for workstations."""
	filters = {}
	if workstation_name:
		filters["parent"] = workstation_name
	
	return frappe.get_all(
		"Workstation Working Hour",
		filters=filters,
		fields=[
			"parent", "start_time", "end_time", "enabled"
		],
		limit=1000
	)


@frappe.whitelist()
def get_operations(last_sync_time=None):
	"""Get manufacturing operations master."""
	meta = frappe.get_meta("Operation")
	filters = {}
	if meta.has_field("disabled"):
		filters["disabled"] = 0
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
		
	return frappe.get_all(
		"Operation",
		filters=filters,
		fields=[
			"name", "workstation", "description", "is_corrective_operation",
			"batch_size", "modified"
		],
		limit=500
	)


@frappe.whitelist()
def get_routing():
	"""Get routing (operation sequences) for manufacturing."""
	fields = _get_fields("Routing", ["name", "routing_name", "description"])
	return frappe.get_all("Routing", filters={"disabled": 0}, fields=fields)


def get_routing_operations(routing_name=None):
	"""Get operations in routing sequence."""
	filters = {}
	if routing_name:
		filters["parent"] = routing_name
	
	fields = _get_fields("BOM Operation", [
		"parent", "operation", "workstation", "description",
		"time_in_mins", "operating_cost", "hour_rate", "sequence_id",
		"batch_size", "set_cost_based_on_bom_qty"
	])
	return frappe.get_all("BOM Operation", filters=filters, fields=fields)


def get_uoms(last_sync_time=None):
	"""Get Units of Measure with conversion factors."""
	filters = {"enabled": 1}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all(
		"UOM",
		filters=filters,
		fields=["name", "must_be_whole_number", "enabled", "modified"],
		limit=1000
	)


def get_uom_conversions():
	"""Get UOM conversion factors."""
	return frappe.get_all(
		"UOM Conversion Factor",
		fields=["from_uom", "to_uom", "value"],
		limit=1000
	)


def get_quality_templates(last_sync_time=None):
	"""Get Quality Inspection Templates."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all("Quality Inspection Template", filters=filters, fields=["name", "modified"])

def get_quality_parameters(last_sync_time=None):
	"""Get Quality Inspection Parameters."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all("Quality Inspection Parameter", filters=filters, fields=["name", "description", "parameter_group", "modified"])

def get_quality_template_params(last_sync_time=None, template_names=None):
	"""Get child parameters for all templates."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	if template_names:
		filters["parent"] = ["in", template_names]
		
	return frappe.get_all("Item Quality Inspection Parameter", filters=filters, fields=[
		"parent", "specification", "numeric", "min_value", "max_value", "value", "acceptance_formula", "modified"
	])


def get_rejected_quality_inspections(last_sync_time=None):
	"""Get rejected QIs for deviation process."""
	filters = {
		"status": "Rejected",
		"docstatus": 1,
		"inspection_type": "In Process"
	}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	
	return frappe.get_all("Quality Inspection", filters=filters, fields=[
		"name", "item_code", "batch_no", "sample_size", "status", "deviation_reason", "creation", "modified",
		"reference_type", "reference_name"
	])

def get_quality_inspection_readings(qi_names=None):
	"""Get readings for specific QIs."""
	if not qi_names:
		return []
	
	return frappe.get_all("Quality Inspection Reading", 
		filters={"parent": ["in", qi_names]},
		fields=["parent", "specification", "min_value", "max_value", "reading_1", "status"]
	)


def get_batch_settings():
	"""Get batch-enabled items with batch naming rules."""
	return frappe.get_all(
		"Item",
		filters={"has_batch_no": 1, "disabled": 0},
		fields=[
			"name", "item_code", "item_name", "batch_number_series",
			"create_new_batch", "retain_sample", "sample_quantity",
			"has_expiry_date", "shelf_life_in_days"
		],
		limit=1000
	)


def get_open_work_orders():
	"""Get open/in-progress work orders."""
	fields = _get_fields("Work Order", [
		"name", "production_item", "item_name", "bom_no", "qty",
		"produced_qty", "status", "planned_start_date", "planned_end_date",
		"wip_warehouse", "fg_warehouse", "scrap_warehouse",
		"skip_transfer", "transfer_material_against", "source_warehouse",
		"required_qty", "allow_alternative_item", "has_batch_no"
	])
	
	return frappe.get_all(
		"Work Order",
		filters={
			"docstatus": 1,
			"status": ["in", ["Not Started", "In Process", "On Hold"]]
		},
		fields=fields,
		order_by="planned_start_date desc",
		limit=200
	)


def get_open_delivery_notes():
	"""Get delivery notes ready for receipt (for DCR process)."""
	fields = _get_fields("Delivery Note", [
		"name", "customer", "customer_name", "posting_date", "posting_time",
		"grand_total", "total_qty", "per_billed", "per_installed",
		"shipping_address_name", "contact_person", "lr_no", "lr_date"
	])
	
	return frappe.get_all(
		"Delivery Note",
		filters={
			"docstatus": 1,
			"status": ["not in", ["Closed", "Cancelled", "Completed"]]
		},
		fields=fields,
		order_by="posting_date desc",
		limit=100
	)


def get_users(last_sync_time=None):
	"""Get users with Manufacturing or Stock roles for console access."""
	filters = {"enabled": 1, "user_type": "System User"}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
		
	users = frappe.get_all("User",
		filters=filters,
		fields=["name", "full_name", "email", "user_image", "modified"]
	)
	
	result = []
	for user in users:
		roles = frappe.get_all("Has Role",
			filters={"parent": user.name},
			pluck="role"
		)
		
		if roles:
			result.append({
				"name": user.name,
				"full_name": user.full_name,
				"email": user.email,
				"user_image": user.user_image,
				"roles": roles,
				"modified": user.modified
			})
	return result


def get_employees(last_sync_time=None):
	"""Get active employees for labor attribution."""
	filters = {"status": "Active"}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all(
		"Employee",
		filters=filters,
		fields=["name", "employee_name", "user_id", "designation", "branch", "department", "modified"]
	)

def get_deflashing_vendors(last_sync_time=None):
	"""Get deflashing-vendor Suppliers for the Console vendor master.

	On Ops the deflashing vendors are Suppliers in the "Job Worker" supplier group.
	The Supplier name carries the code the Console-side `deflashing_vendor` inventory
	dimension uses on dispatch/receipt. Identified by the Job Worker group (not the
	DF name prefix), so Job Worker vendors whose name is not DF-prefixed sync too.
	"""
	filters = {"supplier_group": "Job Worker"}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	return frappe.get_all(
		"Supplier",
		filters=filters,
		fields=["name", "supplier_name", "supplier_group", "disabled", "modified"]
	)

def get_shift_types(last_sync_time=None):
	"""Get active shift types for synchronization."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	
	# Attempt to get 'shift_series' if it exists as a custom field
	fields = ["name", "start_time", "end_time", "modified"]
	meta = frappe.get_meta("Shift Type")
	if meta.has_field("shift_series"):
		fields.append("shift_series")
		
	return frappe.get_all(
		"Shift Type",
		filters=filters,
		fields=fields
	)


def get_assets(last_sync_time=None):
	"""Sync physical Asset records (Blanking Bins + Moulds) to Console.

	Filtered to asset_category in ("Blanking Bin", "Mould") to avoid syncing
	office equipment etc. Console needs `location`, `bin_weight`, `item_code`
	to validate BDE scans locally and resolve Asset Movement source_location
	declaratively (instead of round-tripping `get_asset_info` on every scan).

	`barcode_text` and `bin_weight` are SPP custom fields on Asset; uses
	_get_fields to silently drop any that aren't installed on this site.
	"""
	filters = {
		"docstatus": ["!=", 2],
	}
	# asset_category may not exist on a barebones Frappe install; guard it.
	if frappe.get_meta("Asset").has_field("asset_category"):
		filters["asset_category"] = ["in", ["Blanking Bin", "Mould"]]
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]

	fields = _get_fields("Asset", [
		"name", "asset_name", "asset_category",
		"item_code", "item_name",
		"barcode_text", "bin_weight",
		"location", "status",
		"company", "modified",
	])
	return frappe.get_all(
		"Asset",
		filters=filters,
		fields=fields,
		limit_page_length=0,
	)


def get_blanking_bins(last_sync_time=None):
	"""Get blanking bins for master data sync."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]
	
	return frappe.get_all(
		"Blanking Bin",
		filters=filters,
		fields=["name", "bin_code", "bin_weight", "modified"]
	)


def get_mould_specifications(last_sync_time=None):
	"""Get mould specifications with child table and linked asset info for master data sync."""
	filters = "1=1"
	if last_sync_time:
		filters = f"ms.modified >= '{last_sync_time}'"
	
	moulds = frappe.db.sql(f"""
		SELECT 
			ms.name, ms.naming_id, ms.mould_ref, ms.compound_code, ms.spp_ref,
			ms.mould_status, ms.noof_cavities, ms.cure_time, ms.no_of_piece, ms.no_of_cavity_per_blank,
			ms.shell_weight, ms.pot_residue, ms.avg_blank_wtproduct_gms,
			ms.wtpiece_avg_gms, ms.wtlift_avg_gms, ms.modified,
			a.item_code as asset_item_code, a.item_name as asset_item_name
		FROM `tabMould Specification` ms
		LEFT JOIN `tabAsset` a ON a.name = ms.mould_ref
		WHERE {filters}
	""", as_dict=True)
	
	for m in moulds:
		m["blank_specifications"] = frappe.get_all(
			"Blank Specification",
			filters={"parent": m.name},
			fields=[
				"blank_type", "blank_width_mm", "blank_length_mm", "blank_thickness_mm",
				"no_of_piece", "wtpiece_min_gms", "wtpiece_max_gms", "wtpiece_avg_gms",
				"wtlift_min_gms", "wtlift_max_gms", "wtlift_avg_gms"
			]
		)

	return moulds


def get_product_mould_definitions(last_sync_time=None):
	"""Master records for Console Product Mould Definition mirror.

	Superset of Mould Specification: moulding parameters + ordered finishing
	operations. The customer-inspection gate now lives PER OPERATION on each
	Product Mould Operation child row (requires_customer_inspection +
	qc_template); the parent-level customer fields were removed.
	"""
	filters = "1=1"
	if last_sync_time:
		filters = f"pmd.modified >= '{last_sync_time}'"

	defs = frappe.db.sql(f"""
		SELECT
			pmd.name, pmd.naming_id, pmd.mould_ref, pmd.mould_item_name, pmd.spp_ref,
			pmd.mould_status, pmd.is_active, pmd.mould_type, pmd.mould_size,
			pmd.noof_cavities, pmd.cure_time,
			pmd.no_of_piece, pmd.no_of_cavity_per_blank,
			pmd.release_spray,
			pmd.pot_residue, pmd.avg_blank_wtproduct_gms, pmd.avg_product_wt,
			pmd.avg_mat_wt, pmd.one_no_qty_equal_kgs,
			pmd.wtpiece_avg_gms, pmd.wtlift_avg_gms, pmd.modified
		FROM `tabProduct Mould Definition` pmd
		WHERE {filters}
	""", as_dict=True)

	for d in defs:
		d["operations"] = frappe.get_all(
			"Product Mould Operation",
			filters={"parent": d.name},
			fields=[
				"operation", "is_mandatory", "notes",
				"requires_customer_inspection", "qc_template",
				"idx",
			],
			order_by="idx",
		)
		d["production_items"] = frappe.get_all(
			"Product Mould Production Item",
			filters={"parent": d.name},
			fields=["item", "item_group", "idx"],
			order_by="idx",
		)
		d["insert_specifications"] = frappe.get_all(
			"Product Mould Insert Specification",
			filters={"parent": d.name},
			fields=["item_code", "item_group", "weight", "no_of_piece", "idx"],
			order_by="idx",
		)
		d["required_certifications"] = frappe.get_all(
			"Product Mould Certification",
			filters={"parent": d.name},
			fields=["certification", "notes", "idx"],
			order_by="idx",
		)
		d["fixture_ref"] = frappe.get_all(
			"PMD Fixture",
			filters={"parent": d.name},
			fields=["fixture", "idx"],
			order_by="idx",
		)
		d["allowed_workstations"] = frappe.get_all(
			"PMD Allowed Workstation",
			filters={"parent": d.name},
			fields=["workstation", "idx"],
			order_by="idx",
		)
		d["blank_specifications"] = frappe.get_all(
			"Blank Specification",
			filters={"parent": d.name},
			fields=[
				"blank_type", "blank_width_mm", "blank_length_mm", "blank_thickness_mm",
				"no_of_piece", "wtpiece_min_gms", "wtpiece_max_gms", "wtpiece_avg_gms",
				"wtlift_min_gms", "wtlift_max_gms", "wtlift_avg_gms"
			]
		)

	return defs


def get_spp_material_receipts(last_sync_time=None):
	"""SPP Material Receipt records with child items for Console mirror."""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]

	receipts = frappe.get_all(
		"SPP Material Receipt",
		filters=filters,
		fields=[
			"name", "stock_entry", "stock_entry_type",
			"receipt_date", "company", "remarks", "modified",
		],
		limit_page_length=0,
	)
	for r in receipts:
		r["items"] = frappe.get_all(
			"SPP Material Receipt Item",
			filters={"parent": r.name},
			fields=[
				"item_code", "item_name", "batch_no",
				"mix_barcode", "spp_batch_no",
				"product_mould_definition", "one_no_qty_equal_kgs",
				"qty", "uom", "warehouse", "idx",
			],
			order_by="idx",
		)
	return receipts


def get_work_plan_item_targets(last_sync_time=None):
	"""
	Get Work Plan Item Target records for console offline caching.
	These define the target_qty per item per shift_type, used in the
	Work Planning screen to auto-calculate Planned Qty (actual_weight).
	"""
	filters = {}
	if last_sync_time:
		filters["modified"] = [">=", last_sync_time]

	return frappe.get_all(
		"Work Plan Item Target",
		filters=filters,
		fields=["name", "item", "shift_type", "shift_series", "target_qty", "modified"],
		limit=10000
	)


def _get_fields(doctype, fields):
	"""Filter fields that exist in the doctype, always including 'name'."""
	meta = frappe.get_meta(doctype)
	# Standard fields that might not be in meta.fields but exist in DB
	standard_fields = ["name", "parent", "parenttype", "parentfield", "idx", "creation", "modified"]
	
	filtered = [f for f in fields if meta.has_field(f) or f in standard_fields]
	
	if "name" not in filtered:
		filtered.insert(0, "name")
	return filtered


@frappe.whitelist()
def get_item_target_and_actual_weight(item_code, shift_time, shift_series=None):
	"""
	Get target quantity and auto-calculated actual weight for a given item + shift
	from the Ops site (25spp.local). Used by the Console Work Planning screen
	to auto-populate Planned Qty when operator selects an item and shift.

	Lookup chain (broadest to narrowest):
	  1. Exact match on Work Plan Item Target (item + shift_type)
	  2. Normalised shift_time variants (leading zero / without)
	  3. Fallback match on item + shift_series
	  4. Strip any site prefix from item_code (e.g. "t.T7056" -> "T7056")

	Multiplier is taken from SPP Settings.target_qty (default 2 if not set).

	Returns:
	    dict: { target_qty, multiplier, actual_weight }
	         Returns zeros when no target is configured — caller should
	         display a warning rather than block the user.
	"""
	from frappe.utils import flt

	target_qty = 0.0
	# Read multiplier from SPP Settings; fallback to 2.0 (the standard shift weight factor)
	multiplier = 2.0
	try:
		spp_val = frappe.db.get_single_value("SPP Settings", "target_qty")
		if spp_val:
			multiplier = flt(spp_val, 3)
	except Exception:
		pass

	# Build candidate shift_time strings to handle HH:MM:SS vs H:MM:SS differences
	shift_candidates = [str(shift_time)]
	if shift_time and ":" in str(shift_time):
		parts = str(shift_time).split(":")
		if len(parts) == 3:
			hr, mn, sc = parts
			# Add version without leading zero
			if hr.startswith("0") and len(hr) > 1:
				shift_candidates.append(f"{hr[1:]}:{mn}:{sc}")
			# Add version with leading zero
			elif not hr.startswith("0") and len(hr) == 1:
				shift_candidates.append(f"0{hr}:{mn}:{sc}")

	shift_series_candidates = []
	if shift_series:
		shift_series_candidates.append(str(shift_series))

	if not shift_series_candidates:
		for shift_cand in shift_candidates:
			resolved_series = frappe.db.get_value(
				"Shift Type",
				{"start_time": shift_cand},
				"shift_series"
			)
			if resolved_series and resolved_series not in shift_series_candidates:
				shift_series_candidates.append(str(resolved_series))

	# Build candidate item codes — strip common site prefixes like "t.", "dev.", "spp."
	item_candidates = [item_code]
	if item_code and "." in item_code:
		stripped = item_code.split(".", 1)[1]
		if stripped:
			item_candidates.append(stripped)

	target_val = None
	for item_cand in item_candidates:
		if target_val:
			break
		for shift_cand in shift_candidates:
			target_val = frappe.db.get_value(
				"Work Plan Item Target",
				{"item": item_cand, "shift_type": shift_cand},
				"target_qty"
			)
			if target_val:
				break

	if not target_val:
		for item_cand in item_candidates:
			if target_val:
				break
			for series_cand in shift_series_candidates:
				target_val = frappe.db.get_value(
					"Work Plan Item Target",
					{"item": item_cand, "shift_series": series_cand},
					"target_qty"
				)
				if target_val:
					break

	if target_val:
		target_qty = flt(target_val, 3)

	return {
		"target_qty": target_qty,
		"multiplier": multiplier,
		"actual_weight": round(target_qty * multiplier, 3)
	}

@frappe.whitelist()
def get_item_details(item_code):
	"""
	Get complete details for a specific item including BOM, batch settings, and quality templates.
	
	Args:
		item_code: Item code to fetch details for
		
	Returns:
		dict: Item details with related data
	"""
	item = frappe.get_doc("Item", item_code)
	
	result = {
		"item": item.as_dict(),
		"bom": None,
		"bom_items": [],
		"operations": [],
		"batch_settings": None,
		"quality_template": None
	}
	
	# Get default BOM
	if item.default_bom:
		bom = frappe.get_doc("BOM", item.default_bom)
		result["bom"] = bom.as_dict()
		result["bom_items"] = [i.as_dict() for i in bom.items]
		if bom.with_operations:
			result["operations"] = [op.as_dict() for op in bom.operations]
	
	# Get batch settings if applicable
	if item.has_batch_no:
		result["batch_settings"] = {
			"batch_number_series": item.batch_number_series,
			"create_new_batch": item.create_new_batch,
			"has_expiry_date": item.has_expiry_date,
			"shelf_life_in_days": item.shelf_life_in_days
		}
	
	# Get quality inspection template
	if item.quality_inspection_template:
		template = frappe.get_doc("Quality Inspection Template", item.quality_inspection_template)
		result["quality_template"] = template.as_dict()
	
	return result

# ============================================================================
# STOCK BALANCE SYNCHRONIZATION APIs
# Added for Console Stock Cache - Cross-Site Sync Support
# ============================================================================

import hashlib
import datetime
from frappe.utils import now, add_to_date


@frappe.whitelist()
def get_full_stock_snapshot(warehouse_filters=None, item_group_filters=None):
	"""
	Get complete stock snapshot for console app initial load.
	Bin-driven optimization for massive SLE tables (1M+ records).
	"""
	frappe.db.sql("SET SQL_BIG_SELECTS=1")
	
	warehouses = warehouse_filters or get_relevant_warehouses()
	item_groups = item_group_filters or ["Compound", "Master Batch", "Batch", "Finished Product", "Plastisizer", "Rubber", "Carbon", "Chemicals", "Pre-Form", "Chemical", "Products", "Mat"]
	
	if isinstance(warehouses, str): warehouses = [warehouses]
	if isinstance(item_groups, str): item_groups = [item_groups]

	if not warehouses:
		return {"timestamp": now(), "warehouse_count": 0, "record_count": 0, "data": [], "checksum": ""}

	# Expand any group warehouses to their individual leaf children.
	# get_relevant_warehouses() may return parent group names (e.g. "Deflashing Vendors - SPP INDIA")
	# instead of listing 400+ individual children. We expand them here before building the SQL IN clause.
	if warehouses:
		wh_placeholders = ", ".join(["%s"] * len(warehouses))
		group_check = frappe.db.sql(f"""
			SELECT name FROM `tabWarehouse`
			WHERE name IN ({wh_placeholders}) AND is_group = 1
		""", tuple(warehouses), as_dict=True)
		group_names = {row.name for row in group_check}

		if group_names:
			# Remove group entries and replace with their leaf children
			non_group = [w for w in warehouses if w not in group_names]
			gp_placeholders = ", ".join(["%s"] * len(group_names))
			children = frappe.db.sql(f"""
				SELECT name FROM `tabWarehouse`
				WHERE parent_warehouse IN ({gp_placeholders})
				  AND is_group = 0 AND disabled = 0
			""", tuple(group_names), as_dict=True)
			warehouses = non_group + [c.name for c in children]

	# Check for custom Batch fields dynamically for site compatibility
	batch_meta = frappe.get_meta("Batch")
	spp_field = "batch.spp_batch_no" if batch_meta.has_field("spp_batch_no") else "NULL"
	
	# Select the best available barcode field
	barcode_field = "NULL"
	if batch_meta.has_field("barcode"):
		barcode_field = "batch.barcode"
	elif batch_meta.has_field("barcode_text"):
		barcode_field = "batch.barcode_text"

	warehouse_placeholders = ", ".join(["%s"] * len(warehouses))
	group_placeholders = ", ".join(["%s"] * len(item_groups))
	
	# INDEXED HYBRID QUERY: Aggregates from both Legacy SLE and v15 SABB tables
	# Refactored for speed (tabBin driver) and v15 robustness (SBE join)
	# ── THE ULTIMATE TRUTH QUERY (Mirroring Batch-Wise Balance History) ──────────
	# We avoid the tabBin shortcut as it often goes out of sync with v15 bundles.
	# We instead aggregate directly from the ledger sources.
	query = f"""
		SELECT 
			data.item_code,
			data.item_name,
			data.warehouse,
			SUM(data.actual_qty) as actual_qty,
			MAX(data.reserved_qty) as reserved_qty,
			MAX(data.ordered_qty) as ordered_qty,
			MAX(data.planned_qty) as planned_qty,
			MAX(data.projected_qty) as projected_qty,
			MAX(data.valuation_rate) as valuation_rate,
			data.batch_no,
			MAX(data.batch_expiry) as batch_expiry,
			MAX(data.batch_manufacturing_date) as batch_manufacturing_date,
			MAX(data.spp_batch_no) as spp_batch_no,
			MAX(data.barcode) as barcode,
			MAX(data.barcode) as mix_barcode,
			MAX(data.stock_uom) as stock_uom,
			MAX(data.has_batch_no) as has_batch_no,
			MAX(data.item_group) as item_group,
			MAX(data.warehouse_type) as warehouse_type
		FROM (
			-- A. Modern v15 SABB Entries (Quantities are already signed in DB)
			SELECT 
				sle.item_code,
				item.item_name,
				sle.warehouse,
				sbe.qty as actual_qty,
				bin.reserved_qty,
				bin.ordered_qty,
				bin.planned_qty,
				bin.projected_qty,
				item.valuation_rate,
				sbe.batch_no as batch_no,
				batch.expiry_date as batch_expiry,
				batch.manufacturing_date as batch_manufacturing_date,
				{spp_field} as spp_batch_no,
				{barcode_field} as barcode,
				item.stock_uom,
				item.has_batch_no,
				item.item_group,
				ware.warehouse_type
			FROM `tabStock Ledger Entry` sle
			INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sle.serial_and_batch_bundle
			INNER JOIN `tabItem` item ON sle.item_code = item.name
			INNER JOIN `tabWarehouse` ware ON sle.warehouse = ware.name
			LEFT JOIN `tabBatch` batch ON sbe.batch_no = batch.name
			LEFT JOIN `tabBin` bin ON sle.item_code = bin.item_code AND sle.warehouse = bin.warehouse
			WHERE 
				sle.warehouse IN ({warehouse_placeholders})
				AND item.item_group IN ({group_placeholders})
				AND sle.docstatus = 1 AND sle.is_cancelled = 0
				AND sle.has_batch_no = 1

			UNION ALL

			-- B. Legacy SLE Entries (Direct batch_no on SLE)
			SELECT 
				sle.item_code,
				item.item_name,
				sle.warehouse,
				sle.actual_qty as actual_qty,
				bin.reserved_qty,
				bin.ordered_qty,
				bin.planned_qty,
				bin.projected_qty,
				item.valuation_rate,
				sle.batch_no as batch_no,
				batch.expiry_date as batch_expiry,
				batch.manufacturing_date as batch_manufacturing_date,
				{spp_field} as spp_batch_no,
				{barcode_field} as barcode,
				item.stock_uom,
				item.has_batch_no,
				item.item_group,
				ware.warehouse_type
			FROM `tabStock Ledger Entry` sle
			INNER JOIN `tabItem` item ON sle.item_code = item.name
			INNER JOIN `tabWarehouse` ware ON sle.warehouse = ware.name
			LEFT JOIN `tabBatch` batch ON sle.batch_no = batch.name
			LEFT JOIN `tabBin` bin ON sle.item_code = bin.item_code AND sle.warehouse = bin.warehouse
			WHERE 
				sle.warehouse IN ({warehouse_placeholders})
				AND item.item_group IN ({group_placeholders})
				AND sle.docstatus = 1 AND sle.is_cancelled = 0
				AND (sle.serial_and_batch_bundle IS NULL OR sle.serial_and_batch_bundle = '')
				AND sle.batch_no IS NOT NULL AND sle.batch_no != ''
		) data
		GROUP BY 
			data.item_code, data.warehouse, data.batch_no
		HAVING 
			SUM(data.actual_qty) > 0.0001
		ORDER BY 
			data.item_code, data.warehouse
	"""
	
	params = []
	for _ in range(2):
		params.extend(warehouses)
		params.extend(item_groups)
	
	snapshot = frappe.db.sql(query, tuple(params), as_dict=True)
	
	# Fallback only for extremely old batches that have neither barcode nor spp_batch_no in tabBatch
	legacy_batch_nos = [r.batch_no for r in snapshot if r.batch_no and not r.get("barcode")]
	sed_info_map = {}
	if legacy_batch_nos:
		for i in range(0, len(legacy_batch_nos), 1000):
			chunk = legacy_batch_nos[i:i+1000]
			sed_info = frappe.db.sql(f"""
				SELECT 
					batch_no, mix_barcode, spp_batch_number
				FROM 
					`tabStock Entry Detail`
				WHERE 
					batch_no IN ({", ".join(["%s"] * len(chunk))})
					AND docstatus = 1
					AND creation > DATE_SUB(NOW(), INTERVAL 12 MONTH)
				ORDER BY creation DESC
			""", tuple(chunk), as_dict=True)
			
			for row in sed_info:
				if row.batch_no not in sed_info_map:
					sed_info_map[row.batch_no] = row
	
	# Final Processing and Cleanup
	for record in snapshot:
		# Convert date/datetime to string for JSON serialization
		for key, value in record.items():
			if isinstance(value, (datetime.date, datetime.datetime)):
				record[key] = str(value)
				
		record['available_qty'] = (record.get('actual_qty', 0) or 0) - (record.get('reserved_qty', 0) or 0)
		
		# Merge extremely legacy SED info map if missing from Batch table
		if not record.get('barcode'):
			sed_data = sed_info_map.get(record.get('batch_no'))
			if sed_data:
				record['barcode'] = sed_data.get('mix_barcode')
				record['mix_barcode'] = sed_data.get('mix_barcode')
				if not record.get('spp_batch_no'):
					record['spp_batch_no'] = sed_data.get('spp_batch_number')
	
	checksum = hashlib.md5(frappe.as_json(snapshot).encode()).hexdigest()
	
	return {
		"timestamp": now(),
		"warehouse_count": len(warehouses),
		"record_count": len(snapshot),
		"data": snapshot,
		"checksum": checksum
	}


@frappe.whitelist()
def get_stock_deltas(last_event_id=0, warehouse_filters=None):
	"""
	Cursor-based CDC (Change Data Capture) mechanism for stock synchronization.
	
	Args:
		last_event_id: The integer ID/name of the last synced Stock Sync Event
		warehouse_filters: Optional strict list of allowed warehouses, or None to fetch all.
	Returns:
		List of Stock Sync Event records that occurred after the given cursor.
	"""
	try:
		# Enforce input parameters
		last_event_id = int(last_event_id) if last_event_id else 0
	except ValueError:
		last_event_id = 0

	# Ensure warehouse_filters is a list if provided
	if isinstance(warehouse_filters, str):
		import json
		try:
			warehouse_filters = json.loads(warehouse_filters)
		except Exception:
			warehouse_filters = []

	# Build base query
	conditions = ["name > %s"]
	params = [last_event_id]

	# Apply warehouse filters if provided and not empty
	if warehouse_filters and isinstance(warehouse_filters, list):
		if len(warehouse_filters) == 1:
			conditions.append("warehouse = %s")
			params.append(warehouse_filters[0])
		else:
			in_placeholders = ", ".join(["%s"] * len(warehouse_filters))
			conditions.append(f"warehouse IN ({in_placeholders})")
			params.extend(warehouse_filters)

	# Build the final WHERE clause
	where_clause = " AND ".join(conditions)

	# Fetch up to 1000 events to prevent timeouts and payload limits
	query = f"""
		SELECT 
			name as event_id,
			item_code,
			warehouse,
			batch_no,
			mix_barcode as barcode,
			mix_barcode,
			spp_batch_number as spp_batch_no,
			available_qty,
			actual_qty,
			reserved_qty,
			creation
		FROM 
			`tabStock Sync Event`
		WHERE 
			{where_clause}
		ORDER BY 
			name ASC
		LIMIT 1000
	"""
	
	records = frappe.db.sql(query, tuple(params), as_dict=True)
	
	import datetime
	# Convert datetime for JSON serialization
	for record in records:
		if isinstance(record.creation, (datetime.date, datetime.datetime)):
			record.creation = str(record.creation)
			
	return records



@frappe.whitelist()
def get_batch_stock_details(barcode=None, batch_no=None, item_code=None, spp_batch_no=None):
	"""
	Quick lookup for scanned barcode or batch number.
	Returns stock availability across all warehouses.
	
	Args:
		barcode: Barcode to lookup
		batch_no: Batch number to lookup
		item_code: Item code (optional, helps narrow search)
		spp_batch_no: SPP batch number (internal tracking)
		
	Returns:
		{
			"status": "success",
			"batch_no": "BATCH-001",
			"item_code": "MB_EH0039",
			"total_available": 100.5,
			"warehouses": [...]
		}
	"""
	if not any([barcode, batch_no, item_code, spp_batch_no]):
		return {
			"status": "error",
			"message": "Provide at least one: barcode, batch_no, item_code, or spp_batch_no"
		}
	
	# Find batch from barcode or spp_batch_no
	if barcode:
		batch = frappe.db.get_value(
			"Batch",
			{"barcode": barcode},
			["name", "item", "spp_batch_no", "expiry_date", "manufacturing_date"],
			as_dict=True
		)
		if not batch:
			return {"status": "error", "message": f"Barcode '{barcode}' not found"}
		
		batch_no = batch.name
		item_code = batch.item
	
	elif spp_batch_no:
		batch = frappe.db.get_value(
			"Batch",
			{"spp_batch_no": spp_batch_no},
			["name", "item", "barcode", "expiry_date", "manufacturing_date"],
			as_dict=True
		)
		if not batch:
			return {"status": "error", "message": f"SPP Batch '{spp_batch_no}' not found"}
		
		batch_no = batch.name
		item_code = batch.item
	
	# Get stock balances for this batch across all warehouses
	balances_query = """
		SELECT 
			bin.warehouse,
			bin.actual_qty,
			bin.reserved_qty,
			bin.actual_qty - bin.reserved_qty as available_qty,
			bin.valuation_rate,
			ware.warehouse_type
		FROM 
			`tabBin` bin
		INNER JOIN
			`tabWarehouse` ware ON bin.warehouse = ware.name
		WHERE 
			bin.item_code = %s
			AND bin.batch_no = %s
			AND bin.actual_qty > 0
		ORDER BY
			bin.warehouse
	"""
	
	balances = frappe.db.sql(
		balances_query,
		(item_code, batch_no),
		as_dict=True
	)
	
	# Get item details
	item = frappe.db.get_value(
		"Item",
		item_code,
		["item_name", "item_group", "stock_uom"],
		as_dict=True
	)
	
	total_available = sum(b.get('available_qty', 0) for b in balances)
	
	return {
		"status": "success",
		"batch_no": batch_no,
		"item_code": item_code,
		"item_name": item.get('item_name') if item else None,
		"item_group": item.get('item_group') if item else None,
		"stock_uom": item.get('stock_uom') if item else None,
		"spp_batch_no": batch.get('spp_batch_no') if isinstance(batch, dict) else spp_batch_no,
		"barcode": batch.get('barcode') if isinstance(batch, dict) else barcode,
		"total_available": total_available,
		"warehouses": balances
	}


@frappe.whitelist()
def get_current_stock(item_code, warehouse, batch_no=None):
	"""
	Get current stock for specific item-warehouse-batch combination.
	Used for on-demand real-time lookup.
	
	Args:
		item_code: Item code
		warehouse: Warehouse name
		batch_no: Batch number (optional)
		
	Returns:
		Stock balance details or None
	"""
	balance = _get_current_bin_balance(item_code, warehouse, batch_no)
	
	if balance:
		return {"status": "success", "data": balance}
	else:
		return {
			"status": "not_found",
			"message": f"No stock found for {item_code} in {warehouse}" +
					  (f" batch {batch_no}" if batch_no else "")
		}


# Helper Functions for Stock Sync

def _get_current_bin_balance(item_code, warehouse, batch_no=None):
	"""
	Get current stock balance for item-warehouse-batch using Stock Ledger Entry aggregation.
	"""
	results = _get_all_batches_balance(item_code, warehouse, batch_no)
	return results[0] if results else None


def _get_batch_balance_via_bundle(item_code, warehouse, batch_no):
	"""
	Get stock balance for a specific batch using Serial and Batch Bundle system.
	This is used in newer ERPNext versions where batch info is in Serial and Batch Entry.
	
	Args:
		item_code: Item code
		warehouse: Warehouse name
		batch_no: Batch number
		
	Returns:
		dict with actual_qty, reserved_qty, etc. or None
	"""
	# Query: Join SLE -> Serial and Batch Bundle -> Serial and Batch Entry
	query = """
		SELECT 
			sle.item_code,
			sle.warehouse,
			sbe.batch_no,
			SUM(sbe.qty) as actual_qty,
			COALESCE(bin.reserved_qty, 0) as reserved_qty,
			COALESCE(bin.projected_qty, 0) as projected_qty
		FROM `tabStock Ledger Entry` sle
		INNER JOIN `tabSerial and Batch Bundle` sabb 
			ON sle.serial_and_batch_bundle = sabb.name
		INNER JOIN `tabSerial and Batch Entry` sbe 
			ON sabb.name = sbe.parent
		LEFT JOIN `tabBin` bin 
			ON bin.item_code = sle.item_code AND bin.warehouse = sle.warehouse
		WHERE sle.item_code = %s
		  AND sle.warehouse = %s
		  AND sbe.batch_no = %s
		  AND sle.is_cancelled = 0
		GROUP BY sle.item_code, sle.warehouse, sbe.batch_no
	"""
	
	result = frappe.db.sql(query, (item_code, warehouse, batch_no), as_dict=True)
	return result[0] if result else None


def _get_all_batches_balance(item_code, warehouse, batch_no=None):
	"""
	Get current stock balance for all batches of an item-warehouse using Stock Ledger Entry aggregation.
	Correctly distributes reserved_qty only to the first batch.
	
	Returns:
		List of stock balance dicts
	"""
	# Check which Batch fields exist (spp_batch_no and barcode are custom)
	batch_meta = frappe.get_meta("Batch")
	has_spp_batch_no = batch_meta.has_field("spp_batch_no")
	has_barcode = batch_meta.has_field("barcode")
	
	# Build batch field selection
	batch_fields = ["batch.expiry_date as batch_expiry", "batch.manufacturing_date as batch_manufacturing_date"]
	if has_spp_batch_no:
		batch_fields.append("batch.spp_batch_no")
	if has_barcode:
		batch_fields.append("batch.barcode")
	
	batch_select = ", " + ", ".join(batch_fields)
	
	# Query using Stock Ledger Entry aggregation
	# Note: We REMOVED the HAVING condition to allow zero balances if requested via delta
	query = f"""
		SELECT 
			sle.item_code,
			item.item_name,
			item.item_group,
			sle.warehouse,
			COALESCE(sbe.batch_no, sle.batch_no) as batch_no,
			SUM(CASE WHEN sle.serial_and_batch_bundle IS NOT NULL AND sle.serial_and_batch_bundle != '' THEN sbe.qty ELSE sle.actual_qty END) as actual_qty,
			CASE 
				WHEN ROW_NUMBER() OVER(PARTITION BY sle.item_code, sle.warehouse ORDER BY COALESCE(batch.creation, '1900-01-01') DESC, COALESCE(sbe.batch_no, sle.batch_no) DESC) = 1 
				THEN COALESCE(bin.reserved_qty, 0) 
				ELSE 0 
			END as reserved_qty,
			CASE 
				WHEN ROW_NUMBER() OVER(PARTITION BY sle.item_code, sle.warehouse ORDER BY COALESCE(batch.creation, '1900-01-01') DESC, COALESCE(sbe.batch_no, sle.batch_no) DESC) = 1 
				THEN COALESCE(bin.projected_qty, 0) 
				ELSE 0 
			END as projected_qty,
			sle.valuation_rate,
			item.stock_uom,
			item.has_batch_no
			{batch_select}
		FROM 
			`tabStock Ledger Entry` sle
		INNER JOIN 
			`tabItem` item ON sle.item_code = item.name
		LEFT JOIN 
			`tabSerial and Batch Entry` sbe ON sbe.parent = sle.serial_and_batch_bundle
		LEFT JOIN 
			`tabBatch` batch ON COALESCE(sbe.batch_no, sle.batch_no) = batch.name AND item.has_batch_no = 1
		LEFT JOIN
			`tabBin` bin ON bin.item_code = sle.item_code AND bin.warehouse = sle.warehouse
		WHERE 
			sle.item_code = %s
			AND sle.warehouse = %s
			AND sle.is_cancelled = 0
			{"AND COALESCE(sbe.batch_no, sle.batch_no) = %s" if batch_no else ""}
		GROUP BY 
			sle.item_code, sle.warehouse, COALESCE(sbe.batch_no, sle.batch_no)
		ORDER BY 
			sle.item_code, sle.warehouse, batch.creation DESC
	"""
	
	# Build params tuple - batch_no is now a parameter, not interpolated
	params = (item_code, warehouse)
	if batch_no:
		params = (item_code, warehouse, batch_no)
	
	records = frappe.db.sql(query, params, as_dict=True)
	
	# Bulk fetch barcodes/spp_batch_numbers from Stock Entry Detail for those batches
	# We also need to handle items where batch_no is NULL but they have a barcode in SED
	batch_nos = [r.batch_no for r in records if r.batch_no]
	item_codes = [r.item_code for r in records if not r.batch_no]
	
	sed_info_map = {} # Keyed by (item_code, batch_no) or (item_code, None)
	
	# Fetch for batched items
	if batch_nos:
		for i in range(0, len(batch_nos), 1000):
			chunk = batch_nos[i:i+1000]
			sed_info = frappe.db.sql(f"""
				SELECT 
					item_code, batch_no, mix_barcode, spp_batch_number, creation
				FROM 
					`tabStock Entry Detail`
				WHERE 
					batch_no IN ({", ".join(["%s"] * len(chunk))})
					AND docstatus = 1
					AND creation > DATE_SUB(NOW(), INTERVAL 12 MONTH)
					AND (mix_barcode IS NOT NULL AND mix_barcode != ''
						 OR spp_batch_number IS NOT NULL AND spp_batch_number != '')
				ORDER BY creation DESC
			""", tuple(chunk), as_dict=True)
			
			for row in sed_info:
				if isinstance(row.creation, (datetime.date, datetime.datetime)):
					row.creation = str(row.creation)
				key = (row.item_code, row.batch_no)
				if key not in sed_info_map or row.creation > sed_info_map[key].creation:
					sed_info_map[key] = row

	# Fetch for non-batched items (limited to 1:1 barcode mapping for now)
	if item_codes:
		for i in range(0, len(item_codes), 1000):
			chunk = item_codes[i:i+1000]
			# Find the latest barcode used in a Stock Entry for this item/warehouse
			unbatched_seds = frappe.db.sql(f"""
				SELECT 
					item_code, NULL as batch_no, mix_barcode, spp_batch_number, creation
				FROM 
					`tabStock Entry Detail`
				WHERE 
					item_code IN ({", ".join(["%s"] * len(chunk))})
					AND (batch_no IS NULL OR batch_no = '')
					AND (t_warehouse = %s OR s_warehouse = %s)
					AND docstatus = 1
					AND (mix_barcode IS NOT NULL AND mix_barcode != '')
				ORDER BY creation DESC
			""", (*chunk, warehouse, warehouse), as_dict=True)
			
			for row in unbatched_seds:
				if isinstance(row.creation, (datetime.date, datetime.datetime)):
					row.creation = str(row.creation)
				key = (row.item_code, None)
				if key not in sed_info_map or row.creation > sed_info_map[key].creation:
					sed_info_map[key] = row
	
	for record in records:
		# Convert date/datetime to string for JSON serialization
		for key, value in record.items():
			if isinstance(value, (datetime.date, datetime.datetime)):
				record[key] = str(value)
				
		# Calculate available qty
		record['available_qty'] = (record.get('actual_qty', 0) or 0) - (record.get('reserved_qty', 0) or 0)
		
		# Merge SED info using (item_code, batch_no)
		sed_data = sed_info_map.get((record.get('item_code'), record.get('batch_no')))
		if sed_data:
			record['sed_barcode'] = sed_data.get('mix_barcode')
			record['sed_spp_batch_no'] = sed_data.get('spp_batch_number')
			
		# Priority barcode: batch.barcode -> sed_barcode
		if not record.get('barcode') and record.get('sed_barcode'):
			record['barcode'] = record['sed_barcode']
			
		# Priority spp_batch_no: batch.spp_batch_no -> sed_spp_batch_no
		if not record.get('spp_batch_no') and record.get('sed_spp_batch_no'):
			record['spp_batch_no'] = record['sed_spp_batch_no']

		# Ensure optional fields have None if not present
		if not has_spp_batch_no and not record.get('spp_batch_no'):
			record['spp_batch_no'] = None
		if not has_barcode and not record.get('barcode'):
			record['barcode'] = None
	
	return records


@frappe.whitelist()
def get_relevant_warehouses():
	"""
	Get list of warehouses relevant for console sync, grouped intelligently.

	For large warehouse groups (e.g. Deflashing Vendors with 413 children,
	Unit3-Bin with 579 children), returns the PARENT group name instead of
	listing every individual child. This prevents a massive IN (...) clause
	with 2000+ entries in the snapshot query.

	For small/operational warehouses (U1-Store, U2-Store, etc.), returns them
	directly as leaf warehouses.

	Returns:
		List of warehouse names (mix of group + leaf warehouses)
	"""
	# Any parent with more children than this becomes a group-level entry
	GROUP_LEVEL_THRESHOLD = 10

	# Step 1: Find all parent groups that have many children
	large_group_rows = frappe.db.sql("""
		SELECT parent_warehouse, COUNT(*) as child_count
		FROM `tabWarehouse`
		WHERE is_group = 0
		  AND disabled = 0
		  AND (parent_warehouse IS NOT NULL AND parent_warehouse != '')
		GROUP BY parent_warehouse
		HAVING child_count > %s
	""", (GROUP_LEVEL_THRESHOLD,), as_dict=True)

	large_group_parents = {row["parent_warehouse"] for row in large_group_rows}

	# Step 2: Get all leaf warehouses NOT belonging to a large group
	all_leaves = frappe.get_all(
		"Warehouse",
		filters={"is_group": 0, "disabled": 0},
		fields=["name", "parent_warehouse"],
	)

	individual_warehouses = [
		w.name for w in all_leaves
		if w.parent_warehouse not in large_group_parents
	]

	# Step 3: Combine — individual leaves + large group parent names
	result = individual_warehouses + list(large_group_parents)
	return result


@frappe.whitelist()
def get_smart_stock_snapshot(warehouse_filters=None, since_days=30, include_zero_stock=True):
	"""
	Smart stock sync: Full positive stock snapshot + recent zero-stock barcoded entries.
	Enhanced with detailed per-stage diagnostics for staging debugging.
	"""
	import datetime
	import time
	import sys
	import hashlib
	from shree_polymer_ops.shree_polymer_ops.doctype.ops_sync_request_log.ops_sync_request_log import log_sync_request

	start_time = time.time()

	def _ts():
		return round(time.time() - start_time, 2)

	def _ops_log(stage, msg):
		"""Emit a structured log to frappe.logger for Ops-side diagnostics."""
		elapsed = _ts()
		full = f"[OPS_SYNC][+{elapsed}s][{stage}] {msg}"
		frappe.logger().info(full)
		print(full)

	try:
		warehouses = warehouse_filters or get_relevant_warehouses()
		if isinstance(warehouses, str):
			warehouses = [warehouses]

		_ops_log("START", f"Request for {len(warehouses)} warehouses | include_zero_stock={include_zero_stock}")

		# ── STAGE 1: Full positive stock snapshot ─────────────────────────────
		t1 = time.time()
		_ops_log("SNAPSHOT_START", f"Calling get_full_stock_snapshot for {len(warehouses)} warehouses...")
		full_snapshot_result = get_full_stock_snapshot(warehouse_filters=warehouses)
		all_data = full_snapshot_result.get("data", [])
		snap_ms = round((time.time() - t1) * 1000)

		# Per-item-group breakdown for diagnostics
		by_group = {}
		for r in all_data:
			g = r.get("item_group", "unknown")
			by_group[g] = by_group.get(g, 0) + 1
		neg_count = sum(1 for r in all_data if (r.get("actual_qty") or 0) < 0)

		_ops_log("SNAPSHOT_DONE",
			f"Full snapshot: {len(all_data)} records in {snap_ms}ms | "
			f"Groups: {dict(list(sorted(by_group.items(), key=lambda x: -x[1]))[:5])} | "
			f"Negative qty rows: {neg_count}"
		)

		if not include_zero_stock:
			checksum = hashlib.md5(frappe.as_json(all_data).encode()).hexdigest()
			response_time_ms = int((time.time() - start_time) * 1000)
			_ops_log("RESPONSE", f"Returning {len(all_data)} records (positive-only mode) | checksum: {checksum[:8]}... | total: {response_time_ms}ms")
			log_sync_request(
				request_type="Smart Snapshot",
				status="Success",
				record_count=len(all_data),
				warehouse_count=len(warehouses),
				response_time_ms=response_time_ms,
				data_size_kb=round(sys.getsizeof(str(all_data)) / 1024, 2),
				sync_mode="positive-only",
				warehouses_requested=", ".join(warehouses[:10]) + ("..." if len(warehouses) > 10 else "")
			)
			latest_event_id = frappe.db.get_value("Stock Sync Event", None, "name", order_by="name DESC") or 0
			return {
				"timestamp": now(),
				"warehouse_count": len(warehouses),
				"record_count": len(all_data),
				"data": all_data,
				"checksum": checksum,
				"latest_event_id": int(latest_event_id),
				"sync_mode": "positive stock only"
			}

		# ── STAGE 2: Zero-stock recent barcodes ───────────────────────────────
		existing_keys = set((r.get("item_code"), r.get("warehouse"), r.get("batch_no")) for r in all_data)

		if not warehouses:
			return {"timestamp": now(), "record_count": 0, "data": []}

		warehouse_placeholders = ", ".join(["%s"] * len(warehouses))

		t2 = time.time()
		_ops_log("ZERO_STOCK_START", f"Querying recent zero-stock barcoded entries (last {since_days} days)...")
		barcode_query = f"""
			SELECT DISTINCT
				SD.mix_barcode as barcode,
				SD.spp_batch_number as spp_batch_no,
				SD.batch_no,
				SD.item_code,
				SD.t_warehouse as warehouse,
				I.item_name,
				I.item_group,
				I.stock_uom,
				I.has_batch_no
			FROM `tabStock Entry Detail` SD
			INNER JOIN `tabStock Entry` SE ON SD.parent = SE.name
			INNER JOIN `tabItem` I ON SD.item_code = I.name
			WHERE SD.mix_barcode IS NOT NULL 
			  AND SD.mix_barcode != ''
			  AND SD.batch_no IS NOT NULL
			  AND SD.batch_no != ''
			  AND SE.docstatus = 1
			  AND SD.t_warehouse IN ({warehouse_placeholders})
			  AND SD.creation > DATE_SUB(NOW(), INTERVAL %s DAY)
			ORDER BY SD.creation DESC
		"""

		params = list(warehouses) + [since_days]
		barcode_data = frappe.db.sql(barcode_query, tuple(params), as_dict=True)
		zs_query_ms = round((time.time() - t2) * 1000)
		_ops_log("ZERO_STOCK_QUERY_DONE", f"Zero-stock barcode query: {len(barcode_data)} candidates in {zs_query_ms}ms")

		# ── STAGE 3: Merge ────────────────────────────────────────────────────
		zero_stock_appended = 0
		for record in barcode_data:
			key = (record.item_code, record.warehouse, record.batch_no)
			if key not in existing_keys:
				for k, v in record.items():
					if isinstance(v, (datetime.date, datetime.datetime)):
						record[k] = str(v)
				record['actual_qty'] = 0
				record['reserved_qty'] = 0
				record['available_qty'] = 0
				record['projected_qty'] = 0
				record['valuation_rate'] = 0
				record['batch_expiry'] = record.get('batch_expiry')
				record['batch_manufacturing_date'] = record.get('batch_manufacturing_date')
				all_data.append(record)
				existing_keys.add(key)
				zero_stock_appended += 1

		_ops_log("MERGE_DONE", f"Merged: {len(all_data) - zero_stock_appended} positive + {zero_stock_appended} zero-stock = {len(all_data)} total")

		# ── STAGE 4: Response ─────────────────────────────────────────────────
		response_time_ms = int((time.time() - start_time) * 1000)
		data_size_kb = sys.getsizeof(str(all_data)) / 1024
		checksum = hashlib.md5(frappe.as_json(all_data).encode()).hexdigest()
		latest_event_id = frappe.db.get_value("Stock Sync Event", None, "name", order_by="name DESC") or 0

		_ops_log("RESPONSE",
			f"✅ Returning {len(all_data)} records | checksum: {checksum[:8]}... | "
			f"size: {round(data_size_kb, 2)}KB | total: {response_time_ms}ms | event_id: {latest_event_id}"
		)

		log_sync_request(
			request_type="Smart Snapshot",
			status="Success",
			record_count=len(all_data),
			warehouse_count=len(warehouses),
			response_time_ms=response_time_ms,
			data_size_kb=round(data_size_kb, 2),
			sync_mode="smart",
			warehouses_requested=", ".join(warehouses[:10]) + ("..." if len(warehouses) > 10 else "")
		)

		return {
			"timestamp": now(),
			"has_changes": len(all_data) > 0,
			"change_count": len(all_data),
			"sync_mode": "smart",
			"latest_event_id": int(latest_event_id),
			"checksum": checksum,
			"data": all_data
		}

	except Exception as e:
		response_time_ms = int((time.time() - start_time) * 1000)
		_ops_log("ERROR", f"❌ Failed after {response_time_ms}ms: {str(e)[:200]}")
		log_sync_request(
			request_type="Smart Snapshot",
			status="Failed",
			response_time_ms=response_time_ms,
			error_message=str(e)
		)
		frappe.log_error(f"Smart stock snapshot failed: {str(e)}", "Sync API Error")
		raise



# ═══════════════════════════════════════════════════════════════
# COMPOUND INSPECTION SUPPORT APIs
# ═══════════════════════════════════════════════════════════════

@frappe.whitelist()
def get_batch_for_barcode(barcode, item_code=None):
	"""
	Resolve the native ERPNext batch name from a compound mix_barcode / spp_batch_number.

	The Mixing Process submits a Manufacture SE and ERPNext auto-generates the
	native batch (e.g. C_60103/26/03/02/001). The SPP barcode (e.g. C_26C02X001)
	is stored in the custom mix_barcode / spp_batch_number fields.

	This is the authoritative lookup for Compound Inspection — reads from
	SUBMITTED (docstatus=1) Stock Entry Details only.

	Returns: dict with native_batch_no, spp_batch_no, qty, item_code — or {}
	"""
	def _query(extra_filter):
		filters = {"is_finished_item": 1, "docstatus": 1}
		if item_code:
			filters["item_code"] = item_code
		filters.update(extra_filter)
		return frappe.db.get_value(
			"Stock Entry Detail", filters,
			["parent", "batch_no", "qty", "item_code", "spp_batch_number"],
			as_dict=True, order_by="creation desc"
		)

	row = (
		_query({"mix_barcode": barcode}) 
		or _query({"spp_batch_number": barcode})
		or _query({"batch_no": barcode})
	)

	if row:
		return {
			"stock_entry": row.parent,          # Stock Entry name (for legacy stock_id)
			"native_batch_no": row.batch_no,
			"spp_batch_no": row.spp_batch_number or barcode,
			"qty": row.qty,
			"item_code": row.item_code,
		}
	return {}


@frappe.whitelist()
def find_draft_stock_entry(barcode, item_code=None):
	"""
	Find a draft (docstatus=0) Manufacture Stock Entry containing this compound barcode.
	The SE was created by the Mixing Process but left as Draft for QC inspection.
	
	Returns: dict with stock_entry name, qty, dc_receipt_id, or None
	"""
	# Find Stock Entry Detail rows with this barcode as finished item
	se_items = frappe.db.sql("""
		SELECT 
			sed.parent as stock_entry,
			sed.item_code,
			sed.qty,
			sed.batch_no,
			sed.spp_batch_number,
			sed.mix_barcode,
			se.docstatus,
			se.stock_entry_type,
			se.purpose
		FROM `tabStock Entry Detail` sed
		INNER JOIN `tabStock Entry` se ON sed.parent = se.name
		WHERE (sed.mix_barcode = %(barcode)s OR sed.spp_batch_number = %(barcode)s)
		  AND sed.is_finished_item = 1
		  AND se.docstatus = 0
		  AND se.stock_entry_type = 'Manufacture'
		ORDER BY se.creation DESC
		LIMIT 1
	""", {"barcode": barcode}, as_dict=True)
	
	if not se_items:
		return None
	
	se_item = se_items[0]
	stock_entry_name = se_item.stock_entry
	work_order = frappe.db.get_value("Stock Entry", stock_entry_name, "work_order")

	return {
		"stock_entry": stock_entry_name,
		"item_code": se_item.item_code,
		"qty": float(se_item.qty),
		"batch_no": se_item.batch_no or se_item.spp_batch_number or barcode,
		"dc_receipt_id": "",
		"work_order": work_order or ""
	}


@frappe.whitelist()
def get_compound_qc_params(item_code):
	"""
	Get QC inspection parameter ranges for a compound item.
	Reads from the Quality Inspection Template linked to the Item.
	
	Returns: dict with min/max values for Hardness, SG, TS2, TC90
	"""
	if not item_code:
		return {}
	
	# Get Quality Inspection Template from Item
	qc_template = frappe.db.get_value("Item", item_code, "quality_inspection_template")
	if not qc_template:
		return {"message": f"No QC template linked to {item_code}"}
	
	# Get parameters from the template
	parameters = frappe.db.get_all(
		"Item Quality Inspection Parameter",
		filters={"parent": qc_template},
		fields=["specification", "min_value", "max_value"],
	)
	
	# Map specification names to our field names
	spec_map = {
		"HARDNESS":          {"min": "min_hardness", "max": "max_hardness"},
		"hardness":          {"min": "min_hardness", "max": "max_hardness"},
		"specific gravity":  {"min": "sg_min", "max": "sg_max"},
		"SG":                {"min": "sg_min", "max": "sg_max"},
		"Ts2":               {"min": "ts2_min", "max": "ts2_max"},
		"TS2":               {"min": "ts2_min", "max": "ts2_max"},
		"TC 90":             {"min": "tc_90_min", "max": "tc_90_max"},
		"TC90":              {"min": "tc_90_min", "max": "tc_90_max"},
	}
	
	result = {"qc_template": qc_template}
	
	for param in parameters:
		spec = param.specification
		if spec in spec_map:
			result[spec_map[spec]["min"]] = float(param.min_value or 0)
			result[spec_map[spec]["max"]] = float(param.max_value or 0)
	
	return result


@frappe.whitelist()
def get_compound_aging_info(compound_ref, stock_id=None, dc_receipt_id=None):
	"""
	Get aging requirement and mixing datetime for a compound.
	
	Returns:
		item_aging: hours required for maturation
		mixing_datetime: when the mixing happened (from DCR or Stock Entry)
	"""
	from frappe.utils import getdate
	
	if not compound_ref:
		return {}
	
	# Get aging hours from Item
	item_aging = frappe.db.get_value("Item", compound_ref, "item_aging")
	if not item_aging:
		return {}
	
	mixing_datetime = None

	# dc_receipt_id is accepted for backward-compat with the Console caller but
	# ignored — per ADR-006 Ops never resolves Legacy-only doctypes. Mixing
	# time comes from the Stock Entry posting date/time.
	if stock_id:
		se_data = frappe.db.get_value(
			"Stock Entry",
			stock_id,
			["posting_date", "posting_time"],
			as_dict=True
		)
		if se_data:
			date_part = str(getdate(se_data.posting_date)) if se_data.posting_date else None
			time_part = str(se_data.posting_time) if se_data.posting_time else None
			if date_part and time_part:
				if len(time_part) > 8:
					time_part = time_part.split('.')[0]
				mixing_datetime = f"{date_part} {time_part}"
	
	if not mixing_datetime:
		return {}
	
	return {
		"item_aging": float(item_aging),
		"mixing_datetime": mixing_datetime
	}

def log_stock_sync_event(doc, method):
	"""
	Hook called on after_insert of Stock Ledger Entry.
	Enqueues a background job to calculate absolute available qty and append to Stock Sync Event log.
	"""
	# Try to fetch barcode/batch info directly from the source Stock Entry Detail if applicable
	mix_barcode, spp_batch_number = None, None
	
	# Determine initial batch_no from SLE
	batch_no = doc.batch_no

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

	# v15 SABB fix: if batch_no is still NULL, resolve it from the Serial and Batch Bundle.
	# In ERPNext v15, SABB items (compound, MB) don't populate SLE.batch_no — the batch is
	# tracked via the bundle. Without this, the event falls back to Bin totals (not per-batch),
	# causing wrong/negative available_qty in the Console Stock Cache.
	if not batch_no and doc.get("serial_and_batch_bundle"):
		sabb_batch = frappe.db.get_value(
			"Serial and Batch Entry",
			{"parent": doc.serial_and_batch_bundle},
			"batch_no",
			order_by="idx ASC"
		)
		print(f"\n[SABB DEBUG] SLE: {doc.name}, Bundle: {doc.serial_and_batch_bundle}, Extracted Batch: {sabb_batch}\n")
		if sabb_batch:
			batch_no = sabb_batch

	# Fast async handover
	# In v15, a single SLE might be linked to a bundle containing MULTIPLE batches.
	# We must ensure each batch gets its own sync event.
	batches = [batch_no]
	if not batch_no and doc.get("serial_and_batch_bundle"):
		batches = frappe.db.get_all(
			"Serial and Batch Entry",
			filters={"parent": doc.serial_and_batch_bundle},
			fields=["batch_no"],
			pluck="batch_no"
		)
	
	for b in (batches or [None]):
		frappe.enqueue(
			"shree_polymer_ops.sync_api.process_stock_sync_event",
			queue="short",
			item_code=doc.item_code,
			warehouse=doc.warehouse,
			batch_no=b,
			mix_barcode=mix_barcode,
			spp_batch_number=spp_batch_number,
			now=frappe.flags.in_test or frappe.session.user == "Administrator" or getattr(frappe.local, 'request', None) is None,
			enqueue_after_commit=True
		)

def log_stock_sync_event_on_cancel(doc, method):
	"""
	Hook called on_cancel of Stock Entry.
	When a Stock Entry is cancelled, Frappe marks existing SLE rows as is_cancelled=1
	(no new inserts), so after_insert on SLE never fires. This handler explicitly
	queues StockSyncEvents for every affected item/warehouse/batch combination, so
	the Console cache is updated with the reversed quantities.
	"""
	for detail in doc.items:
		# Resolve batches for v15 bundles during cancellation
		batches = [detail.batch_no]
		if not detail.batch_no and hasattr(detail, "serial_and_batch_bundle") and detail.serial_and_batch_bundle:
			batches = frappe.db.get_all(
				"Serial and Batch Entry",
				filters={"parent": detail.serial_and_batch_bundle},
				fields=["batch_no"],
				pluck="batch_no"
			)
		elif not detail.batch_no and detail.get("serial_and_batch_bundle"):
			# Fallback for dict-like access if needed
			batches = frappe.db.get_all(
				"Serial and Batch Entry",
				filters={"parent": detail.get("serial_and_batch_bundle")},
				fields=["batch_no"],
				pluck="batch_no"
			)

		for b in (batches or [None]):
			# Target warehouse (where stock was received) — qty will reverse to 0 or lower
			if detail.t_warehouse:
				frappe.enqueue(
					"shree_polymer_ops.sync_api.process_stock_sync_event",
					queue="short",
					item_code=detail.item_code,
					warehouse=detail.t_warehouse,
					batch_no=b,
					mix_barcode=detail.mix_barcode,
					spp_batch_number=detail.spp_batch_number,
					enqueue_after_commit=True
				)
			# Source warehouse (where stock was consumed) — qty will reverse back up
			if detail.s_warehouse:
				frappe.enqueue(
					"shree_polymer_ops.sync_api.process_stock_sync_event",
					queue="short",
					item_code=detail.item_code,
					warehouse=detail.s_warehouse,
					batch_no=b,
					mix_barcode=detail.mix_barcode,
					spp_batch_number=detail.spp_batch_number,
					enqueue_after_commit=True
				)


def process_stock_sync_event(item_code, warehouse, batch_no=None, mix_barcode=None, spp_batch_number=None):
	"""
	Calculates true absolute balances and emits an event log for the console cache.
	"""
	if not batch_no:
		# Console app is entirely batch-driven. Skip events without a batch number.
		return

	# Calculate actual_qty
	if batch_no:
		# Ensure we ignore legacy batches (created before April 1, 2025) to match Stage 1 rules
		batch_creation = frappe.db.get_value("Batch", batch_no, "creation")
		if batch_creation and str(batch_creation) < "2025-04-01":
			return

		from erpnext.stock.get_item_details import get_batch_qty
		try:
			qty_data = get_batch_qty(batch_no, warehouse, item_code)
			actual_qty = qty_data.get("actual_batch_qty", 0.0) if qty_data else 0.0

			# ⚠️ get_batch_qty often fails or returns 0 for complex v15 items.
			# We now ALWAYS use the "Ultimate Truth Query" (Stage 1 logic)
			# to calculate the exact net balance from the ledger.
			actual_qty = frappe.db.sql("""
				SELECT SUM(data.qty) FROM (
					-- A. Modern v15 SABB Entries (Quantities already signed)
					SELECT SUM(sbe.qty) as qty 
					FROM `tabStock Ledger Entry` sle
					INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sle.serial_and_batch_bundle
					WHERE sle.item_code = %s AND sle.warehouse = %s AND sbe.batch_no = %s 
					  AND sle.docstatus = 1 AND sle.is_cancelled = 0 AND sle.has_batch_no = 1
					  
					UNION ALL
					
					-- B. Legacy SLE Entries
					SELECT SUM(actual_qty) as qty 
					FROM `tabStock Ledger Entry` 
					WHERE item_code = %s AND warehouse = %s AND batch_no = %s 
					  AND docstatus = 1 AND is_cancelled = 0 
					  AND (serial_and_batch_bundle IS NULL OR serial_and_batch_bundle = '')
				) data
			""", (item_code, warehouse, batch_no, item_code, warehouse, batch_no))[0][0] or 0.0

		except Exception as e:
			frappe.logger().error(f"[STOCK_SYNC] Error calculating real-time actual_qty for {item_code}/{batch_no}: {str(e)}")
			actual_qty = 0.0
				
		reserved_qty = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "reserved_qty") or 0.0
	else:
		bin_data = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, ["actual_qty", "reserved_qty"], as_dict=True)
		if bin_data:
			actual_qty = bin_data.actual_qty or 0.0
			reserved_qty = bin_data.reserved_qty or 0.0
		else:
			actual_qty, reserved_qty = 0.0, 0.0

	available_qty = actual_qty - reserved_qty
	
	# Fetch barcodes
	# If they weren't explicitly provided, we MUST enrich them from Stock Entry Details.
	# CRITICAL: We only want rows that actually HAVE a barcode, sorting by newest first.
	if batch_no and (not mix_barcode or not spp_batch_number):
		sed = frappe.db.sql("""
			SELECT mix_barcode, spp_batch_number 
			FROM `tabStock Entry Detail`
			WHERE batch_no = %s 
			  AND docstatus = 1 
			  AND (mix_barcode IS NOT NULL AND mix_barcode != '')
			ORDER BY creation DESC 
			LIMIT 1
		""", (batch_no,), as_dict=True)
		
		if sed:
			mix_barcode = mix_barcode or sed[0].get('mix_barcode')
			spp_batch_number = spp_batch_number or sed[0].get('spp_batch_number')
			
	elif not batch_no and (not mix_barcode or not spp_batch_number):
		# For unbatched items, try to find a recent usage in this warehouse
		sed = frappe.db.sql("""
			SELECT mix_barcode, spp_batch_number 
			FROM `tabStock Entry Detail`
			WHERE item_code = %s 
			  AND (t_warehouse = %s OR s_warehouse = %s)
			  AND docstatus = 1 
			  AND (batch_no IS NULL OR batch_no = '')
			  AND (mix_barcode IS NOT NULL AND mix_barcode != '')
			ORDER BY creation DESC 
			LIMIT 1
		""", (item_code, warehouse, warehouse), as_dict=True)
		
		if sed:
			mix_barcode = mix_barcode or sed[0].get('mix_barcode')
			spp_batch_number = spp_batch_number or sed[0].get('spp_batch_number')

	# Append-only log entry
	frappe.get_doc({
		"doctype": "Stock Sync Event",
		"item_code": item_code,
		"warehouse": warehouse,
		"batch_no": batch_no,
		"mix_barcode": mix_barcode,
		"spp_batch_number": spp_batch_number,
		"available_qty": available_qty,
		"actual_qty": actual_qty,
		"reserved_qty": reserved_qty
	}).insert(ignore_permissions=True)
	frappe.db.commit()


# ============================================================================
# SPP Quality Control master sync endpoints (consumed by Console sync_handler)
# ============================================================================

@frappe.whitelist()
def get_spp_defect_types(last_sync_time=None):
	"""Fetch SPP Defect Type master — defect category list used by inspection screens.

	Console writes these into `Console SPP Defect Type` (read-only cache).
	"""
	filters = {}
	if last_sync_time:
		filters["modified"] = (">=", last_sync_time)
	return frappe.get_all(
		"SPP Defect Type",
		filters=filters,
		fields=[
			"name", "defect_code", "defect_label", "defect_alias",
			"defect_category", "is_active", "description", "modified",
		],
	)


@frappe.whitelist()
def get_spp_inspection_templates(last_sync_time=None):
	"""Fetch SPP Inspection Template parent rows.

	Console writes these into `Console SPP Inspection Template`. Child rows
	are pulled via get_spp_inspection_template_defects.
	"""
	filters = {}
	if last_sync_time:
		filters["modified"] = (">=", last_sync_time)
	return frappe.get_all(
		"SPP Inspection Template",
		filters=filters,
		fields=[
			"name", "template_name", "inspection_type", "item_code", "is_active",
			"is_default_for_inspection_type",
			"id_target", "id_tolerance", "od_target", "od_tolerance",
			"hardness_target", "thickness_target", "modified",
		],
	)


@frappe.whitelist()
def get_spp_inspection_template_defects(last_sync_time=None, template_names=None):
	"""Fetch SPP Inspection Template Defect child rows.

	When `template_names` is provided (the common case from delta sync), returns
	only the children of those parents. Otherwise returns all rows modified since
	`last_sync_time` (initial fetch / cold sync).
	"""
	filters = {}
	if last_sync_time:
		filters["modified"] = (">=", last_sync_time)
	if template_names:
		filters["parent"] = ["in", template_names]
	return frappe.get_all(
		"SPP Inspection Template Defect",
		filters=filters,
		fields=[
			"name", "parent", "defect_type", "defect_label",
			"display_order", "modified",
		],
	)
