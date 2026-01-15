# -*- coding: utf-8 -*-
# Copyright (c) 2026, Shree Polymer and contributors
# For license information, please see license.txt

"""
Master Data Sync APIs
Provides optimized data endpoints for console offline caching.
Based on ERPNext Manufacturing Dependencies Research.
"""

from __future__ import unicode_literals
import frappe


@frappe.whitelist()
def get_console_bootstrap_data():
	"""
	Get consolidated master data for console offline cache.
	Includes all manufacturing dependencies for offline MES operations.
	
	Returns:
		dict: Complete manufacturing master data
	"""
	return {
		"items": get_items(),
		"item_groups": get_item_groups(),
		"boms": get_boms(),
		"warehouses": get_warehouses(),
		"workstations": get_workstations(),
		"operations": get_operations(),
		"routing": get_routing(),
		"uoms": get_uoms(),
		"quality_inspection_templates": get_quality_templates(),
		"batch_settings": get_batch_settings(),
		"open_work_orders": get_open_work_orders(),
		"open_delivery_notes": get_open_delivery_notes()
	}


def get_items():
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
		"is_stock_item"
	])
	
	return frappe.get_all("Item", fields=fields, filters={"disabled": 0})


def get_item_groups():
	"""Get item groups with hierarchical structure."""
	return frappe.get_all(
		"Item Group",
		fields=["name", "parent_item_group", "is_group"],
		limit=500
	)


def get_boms():
	"""Get Bill of Materials with all manufacturing details."""
	return frappe.get_all(
		"BOM",
		filters={"is_active": 1, "is_default": 1},
		fields=[
			"name", "item", "item_name", "quantity", "uom", "with_operations",
			"routing", "allow_alternative_item", "transfer_material_against",
			"rm_cost_as_per", "process_loss_percentage", "process_loss_qty"
		],
		limit=2000
	)


def get_bom_items(bom_name=None):
	"""Get BOM items (raw materials) for specific BOM or all active BOMs."""
	filters = {}
	if bom_name:
		filters["parent"] = bom_name
	
	fields = _get_fields("BOM Item", [
		"parent", "item_code", "item_name", "qty", "rate", "amount",
		"stock_uom", "uom", "conversion_factor", "source_warehouse",
		"operation", "allow_alternative_item", "has_variants"
	])
	
	return frappe.get_all(
		"BOM Item",
		filters=filters,
		fields=fields,
		limit=10000
	)


def get_warehouses():
	"""Get warehouses with hierarchical structure and types."""
	fields = _get_fields("Warehouse", [
		"name", "warehouse_name", "parent_warehouse", "is_group",
		"warehouse_type", "company", "account"
	])
	return frappe.get_all(
		"Warehouse",
		filters={"disabled": 0},
		fields=fields,
		limit=500
	)


def get_workstations():
	"""Get workstations with production capacity details."""
	fields = _get_fields("Workstation", [
		"name", "workstation_name", "workstation_type", "production_capacity",
		"hour_rate", "hour_rate_electricity", "hour_rate_consumable", 
		"hour_rate_rent", "hour_rate_labour", "holiday_list", "description"
	])
	
	return frappe.get_all("Workstation", fields=fields)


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
def get_operations():
	"""Get manufacturing operations master."""
	meta = frappe.get_meta("Operation")
	filters = {}
	if meta.has_field("disabled"):
		filters["disabled"] = 0
		
	return frappe.get_all(
		"Operation",
		filters=filters,
		fields=[
			"name", "workstation", "description", "is_corrective_operation",
			"batch_size"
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


def get_uoms():
	"""Get Units of Measure with conversion factors."""
	return frappe.get_all(
		"UOM",
		fields=["name", "must_be_whole_number", "enabled"],
		limit=200
	)


def get_uom_conversions():
	"""Get UOM conversion factors."""
	return frappe.get_all(
		"UOM Conversion Factor",
		fields=["from_uom", "to_uom", "value"],
		limit=1000
	)


def get_quality_templates():
	"""Get Quality Inspection Templates."""
	fields = _get_fields("Quality Inspection Template", [
		"name", "quality_inspection_template_name", "description"
	])
	return frappe.get_all("Quality Inspection Template", fields=fields)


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


def _get_fields(doctype, fields):
	"""Filter fields that exist in the doctype, always including 'name'."""
	meta = frappe.get_meta(doctype)
	filtered = [f for f in fields if meta.has_field(f)]
	if "name" not in filtered:
		filtered.insert(0, "name")
	return filtered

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
