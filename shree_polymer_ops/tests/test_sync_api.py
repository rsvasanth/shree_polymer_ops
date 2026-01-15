# -*- coding: utf-8 -*-
# Copyright (c) 2026, Shree Polymer and Contributors
# See license.txt
from __future__ import unicode_literals

import frappe
import unittest
from shree_polymer_ops.sync_api import (
	get_console_bootstrap_data,
	get_items,
	get_boms,
	get_warehouses,
	get_workstations,
	get_item_details
)


class TestSyncAPI(unittest.TestCase):
	"""Test cases for Master Data Sync APIs."""
	
	@classmethod
	def setUpClass(cls):
		"""Set up test fixtures once for all test methods."""
		frappe.set_user("Administrator")
		create_sync_test_fixtures()
	
	def setUp(self):
		"""Set up before each test."""
		frappe.set_user("Administrator")
	
	def tearDown(self):
		"""Clean up after each test."""
		frappe.set_user("Administrator")
	
	def test_get_items(self):
		"""Test fetching items with manufacturing fields."""
		items = get_items()
		
		self.assertIsInstance(items, list)
		self.assertGreater(len(items), 0)
		
		# Verify required fields are present
		if items:
			item = items[0]
			self.assertIn("name", item)
			self.assertIn("item_code", item)
			self.assertIn("item_name", item)
			self.assertIn("stock_uom", item)
			self.assertIn("has_batch_no", item)
			self.assertIn("default_bom", item)
	
	def test_get_boms(self):
		"""Test fetching Bill of Materials."""
		boms = get_boms()
		
		self.assertIsInstance(boms, list)
		
		# Verify BOM fields
		if boms:
			bom = boms[0]
			self.assertIn("name", bom)
			self.assertIn("item", bom)
			self.assertIn("quantity", bom)
			self.assertIn("with_operations", bom)
	
	def test_get_warehouses(self):
		"""Test fetching warehouses with hierarchy."""
		warehouses = get_warehouses()
		
		self.assertIsInstance(warehouses, list)
		self.assertGreater(len(warehouses), 0)
		
		# Verify warehouse fields
		if warehouses:
			warehouse = warehouses[0]
			self.assertIn("name", warehouse)
			self.assertIn("warehouse_name", warehouse)
			self.assertIn("parent_warehouse", warehouse)
			self.assertIn("is_group", warehouse)
	
	def test_get_workstations(self):
		"""Test fetching workstations."""
		workstations = get_workstations()
		
		self.assertIsInstance(workstations, list)
		
		# Verify workstation fields
		if workstations:
			workstation = workstations[0]
			self.assertIn("name", workstation)
			self.assertIn("workstation_name", workstation)
			self.assertIn("production_capacity", workstation)
	
	def test_get_console_bootstrap_data(self):
		"""Test main bootstrap endpoint returns all data."""
		data = get_console_bootstrap_data()
		
		self.assertIsInstance(data, dict)
		
		# Verify all required keys
		required_keys = [
			"items", "item_groups", "boms", "warehouses",
			"workstations", "operations", "routing", "uoms",
			"quality_inspection_templates", "batch_settings",
			"open_work_orders", "open_delivery_notes"
		]
		
		for key in required_keys:
			self.assertIn(key, data)
			self.assertIsInstance(data[key], list)
	
	def test_get_item_details(self):
		"""Test fetching complete item details."""
		# Create a test item with BOM
		item = frappe.get_doc({
			"doctype": "Item",
			"item_code": "TEST-SYNC-ITEM-DETAILS",
			"item_name": "Test Item for Details",
			"stock_uom": "Nos",
			"item_group": "Products",
			"has_batch_no": 1,
			"batch_number_series": "BATCH-.####",
			"gst_hsn_code": "999900"
		}).insert()
		
		# Get item details
		details = get_item_details(item.name)
		
		self.assertIsInstance(details, dict)
		self.assertIn("item", details)
		self.assertIn("bom", details)
		self.assertIn("batch_settings", details)
		
		# Verify item data
		self.assertEqual(details["item"]["name"], item.name)
		
		# Verify batch settings
		self.assertIsNotNone(details["batch_settings"])
		self.assertEqual(details["batch_settings"]["batch_number_series"], "BATCH-.####")
		
		# Clean up
		item.delete()
	
	def test_item_fields_completeness(self):
		"""Test that items include all manufacturing-critical fields."""
		items = get_items()
		
		if items:
			item = items[0]
			
			# Critical manufacturing fields
			manufacturing_fields = [
				"default_material_request_type",
				"allow_alternative_item",
				"inspection_required_before_purchase",
				"quality_inspection_template",
				"default_bom",
				"is_stock_item",
				"is_sub_contracted_item"
			]
			
			for field in manufacturing_fields:
				self.assertIn(field, item)
	
	def test_api_rate_limits(self):
		"""Test that sync APIs have reasonable record limits."""
		data = get_console_bootstrap_data()
		
		# Ensure data volumes are within expected limits
		self.assertLessEqual(len(data["items"]), 5000)
		self.assertLessEqual(len(data["boms"]), 2000)
		self.assertLessEqual(len(data["warehouses"]), 500)
		self.assertLessEqual(len(data["workstations"]), 200)


def create_sync_test_fixtures():
	"""Create test data for sync API tests."""
	if frappe.flags.test_sync_fixtures_created:
		return
	
	frappe.set_user("Administrator")
	
	# Ensure test item group exists
	if not frappe.db.exists("Item Group", "Products"):
		frappe.get_doc({
			"doctype": "Item Group",
			"item_group_name": "Products",
			"is_group": 0,
			"parent_item_group": "All Item Groups"
		}).insert()
	
	# Create a test item
	if not frappe.db.exists("Item", "TEST-SYNC-ITEM"):
		frappe.get_doc({
			"doctype": "Item",
			"item_code": "TEST-SYNC-ITEM",
			"item_name": "Test Sync Item",
			"stock_uom": "Nos",
			"item_group": "Products",
			"gst_hsn_code": "999900"
		}).insert()
	
	# Create a test warehouse
	if not frappe.db.exists("Warehouse", "Test Warehouse - SPP"):
		frappe.get_doc({
			"doctype": "Warehouse",
			"warehouse_name": "Test Warehouse - SPP",
			"company": "Shree Polymer Products"
		}).insert()
	
	frappe.db.commit()
	frappe.flags.test_sync_fixtures_created = True
