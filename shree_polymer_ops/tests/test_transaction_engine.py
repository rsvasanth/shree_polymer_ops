# -*- coding: utf-8 -*-
# Copyright (c) 2026, Shree Polymer and Contributors
# See license.txt
from __future__ import unicode_literals

import frappe
import unittest
import json
from unittest.mock import Mock, patch
from shree_polymer_ops.api import process_transaction, retry_transaction, TransactionEngine


class _FakeItem(dict):
	"""Stock Entry Detail stand-in supporting both dict-get and attribute access,
	mirroring how _clear_legacy_stock_fields reads (.get) and writes (item.x = ...)
	a child row. ``name`` defaults to None to model a pre-insert row."""

	def __init__(self, **kwargs):
		super().__init__(**kwargs)
		self.setdefault("name", None)

	def __getattr__(self, key):
		try:
			return self[key]
		except KeyError:
			raise AttributeError(key)

	def __setattr__(self, key, value):
		self[key] = value


class _FakeDoc:
	def __init__(self, items, doctype="Stock Entry"):
		self.doctype = doctype
		self.items = items
		self.docstatus = 1

	def as_dict(self):
		return {"doctype": self.doctype, "name": "EXISTING-DOC"}


class TestTransactionEngineBatchResolution(unittest.TestCase):
	def test_resolve_batch_identifiers_marks_outward_batch_rows_for_legacy_fields(self):
		"""Specific outward batches must use ERPNext's old batch-field submit path."""
		engine = TransactionEngine({"context": {}, "sequence": []})
		params = {
			"doctype": "Stock Entry",
			"items": [
				{
					"item_code": "C_TEST",
					"batch_no": "C_26E21X1",
					"s_warehouse": "Inspection - SPP",
					"t_warehouse": "Stores - SPP",
				},
				{
					"item_code": "C_TEST",
					"batch_no": "C_26E21X2",
					"t_warehouse": "Stores - SPP",
				},
			],
		}

		fake_db = Mock()
		fake_db.get_value.return_value = "C_TEST/26/05/21/001"
		with patch("shree_polymer_ops.api.frappe.db", fake_db):
			engine._resolve_batch_identifiers(params)

		self.assertEqual(params["items"][0]["batch_no"], "C_TEST/26/05/21/001")
		self.assertEqual(params["items"][0]["spp_batch_number"], "C_26E21X1")
		self.assertEqual(params["items"][0]["use_serial_batch_fields"], 1)
		self.assertNotIn("use_serial_batch_fields", params["items"][1])

	def test_marks_unresolved_outward_batch_rows_for_legacy_fields(self):
		"""MBM, FBM, and CI payloads must be protected even before batch lookup succeeds."""
		engine = TransactionEngine({"context": {}, "sequence": []})
		params = {
			"doctype": "Stock Entry",
			"items": [
				{
					"item_code": "C_TEST",
					"batch_no": "C_TEST/26/05/21/001",
					"s_warehouse": "Compound Inspection - SPP",
					"t_warehouse": "Compound - SPP",
					"use_serial_batch_fields": 0,
				},
				{
					"item_code": "C_TEST",
					"batch_no": "C_TEST/26/05/21/002",
					"t_warehouse": "Compound - SPP",
				},
			],
		}

		engine._mark_stock_entry_outward_rows_for_legacy_fields(params)

		self.assertEqual(params["items"][0]["use_serial_batch_fields"], 1)
		self.assertNotIn("use_serial_batch_fields", params["items"][1])

	def test_clear_legacy_stock_fields_keeps_deliberate_accumulation_batch(self):
		"""Cut Bit's produced row deliberately targets the existing Cutbit_<item>
		batch (use_serial_batch_fields=1 + explicit batch_no that exists). It must
		NOT be cleared, so stock accumulates into one canonical batch like legacy.
		Sheeting/MBE produced rows carry no batch_no and must still be cleared so
		ERPNext mints a fresh batch.
		"""
		engine = TransactionEngine({"context": {}, "sequence": []})

		cut_bit_target = _FakeItem(
			item_code="C_8010",
			t_warehouse="Cutbit - SPP",
			batch_no="Cutbit_C_8010",
			use_serial_batch_fields=1,
		)
		sheeting_target = _FakeItem(
			item_code="T3411",
			t_warehouse="Sheeting - SPP",
			spp_batch_number="C_26D28X6-1",
			use_serial_batch_fields=1,
		)
		doc = _FakeDoc([cut_bit_target, sheeting_target])

		fake_db = Mock()
		fake_db.exists.return_value = True  # Cutbit_C_8010 exists
		with patch("shree_polymer_ops.api.frappe.db", fake_db):
			engine._clear_legacy_stock_fields(doc)

		# Cut Bit target preserved → accumulates into Cutbit_C_8010
		self.assertEqual(cut_bit_target["batch_no"], "Cutbit_C_8010")
		self.assertEqual(cut_bit_target["use_serial_batch_fields"], 1)

		# Sheeting target cleared → ERPNext auto-creates a fresh batch
		self.assertIsNone(sheeting_target["batch_no"])
		self.assertEqual(sheeting_target["use_serial_batch_fields"], 0)


class TestTransactionEngineWorkOrderIdempotency(unittest.TestCase):
	def test_work_order_reference_id_lookup_includes_production_item(self):
		"""Work Planning sends one shared reference id for multiple line items.
		Each Work Order must be idempotent per produced item, otherwise all rows
		reuse the first Work Order and inherit the same Job Card.
		"""
		engine = TransactionEngine({"context": {}, "sequence": []})
		fake_db = Mock()
		fake_db.get_value.return_value = "MFG-WO-EXISTING"

		with (
			patch("shree_polymer_ops.api.frappe.db", fake_db),
			patch("shree_polymer_ops.api.frappe.get_doc", return_value=_FakeDoc([], doctype="Work Order")),
		):
			engine._create_doc({
				"doctype": "Work Order",
				"referenceid": "WP-TEST-001",
				"production_item": "T4012 TI",
				"qty": 160,
				"__submit": True,
			})

		fake_db.get_value.assert_called_once_with(
			"Work Order",
			{"referenceid": "WP-TEST-001", "production_item": "T4012 TI"},
			"name",
		)


class TestTransactionEngine(unittest.TestCase):
	"""Test cases for the Generic Transaction Engine."""
	
	@classmethod
	def setUpClass(cls):
		"""Set up test fixtures once for all test methods."""
		frappe.set_user("Administrator")
		create_test_fixtures()
	
	def setUp(self):
		"""Set up before each test."""
		frappe.set_user("Administrator")
		frappe.db.begin()
	
	def tearDown(self):
		"""Clean up after each test."""
		frappe.db.rollback()
		frappe.set_user("Administrator")
	
	def test_manufacturing_workflow_orchestration(self):
		"""
		Test a complete manufacturing orchestration:
		1. Create Work Order from existing BOM
		2. Create Job Card using Work Order placeholder {{step_1_wo.name}}
		3. Create Stock Entry (Material Transfer for Manufacture) using {{step_1_wo.name}}
		"""
		# Metadata should reference the trigger, e.g., a "Manufacturing Request"
		# For this test, we'll use a dummy reference or leave it blank
		payload = {
			"context": {"console_id": "CONSOLE_01", "operator": "mes_user"},
			"metadata": {
				"process_name": "Manufacturing Orchestration",
				"reference_doctype": "Warehouse", # Using an existing doc as reference to satisfy link validation
				"reference_name": "Stores - SPP"
			},
			"sequence": [
				{
					"step_id": "step_1_wo",
					"action": "create_doc",
					"params": {
						"doctype": "Work Order",
						"production_item": "TEST-MU-ITEM",
						"bom_no": self.bom_name,
						"qty": 5,
						"wip_warehouse": "WIP - SPP",
						"fg_warehouse": "Finished Goods - SPP",
						"source_warehouse": "Stores - SPP",
						"company": "Shree Polymer Products",
						"__submit": True
					}
				},
				{
					"step_id": "step_2_jc",
					"action": "create_doc",
					"params": {
						"doctype": "Job Card",
						"work_order": "{{step_1_wo.name}}",
						"operation": "Test Operation",
						"workstation": "TEST-WORKSTATION",
						"for_quantity": 5,
						"company": "Shree Polymer Products",
						"wip_warehouse": "WIP - SPP"
					}
				},
				{
					"step_id": "step_3_se",
					"action": "make_mapped_doc",
					"params": {
						"source_doctype": "Work Order",
						"source_name": "{{step_1_wo.name}}",
						"target_doctype": "Stock Entry",
						"mapping_function": "erpnext.manufacturing.doctype.work_order.work_order.make_stock_entry",
						"args": {"purpose": "Material Transfer for Manufacture"}
					}
				}
			]
		}
		
		result = process_transaction(json.dumps(payload))
		
		self.assertEqual(result["status"], "success")
		self.assertIn("step_1_wo", result["results"])
		self.assertIn("step_2_jc", result["results"])
		self.assertIn("step_3_se", result["results"])
		
		# Verify Job Card is linked to Work Order
		wo_name = result["results"]["step_1_wo"]["name"]
		jc_name = result["results"]["step_2_jc"]["name"]
		se_name = result["results"]["step_3_se"]["name"]
		
		jc = frappe.get_doc("Job Card", jc_name)
		self.assertEqual(jc.work_order, wo_name)
		
		se = frappe.get_doc("Stock Entry", se_name)
		self.assertEqual(se.work_order, wo_name)

	def test_dcr_orchestration(self):
		"""
		Test a complex DCR orchestration:
		1. Create Work Order (Submitted)
		2. Discover Job Card using filters
		3. Update Job Card with production details
		4. Create Stock Entry (Manufacture)
		"""
		payload = {
			"context": {"console_id": "CONSOLE_DCR", "operator": "mes_user"},
			"metadata": {
				"process_name": "DCR Orchestration",
				"reference_doctype": "Warehouse",
				"reference_name": "Stores - SPP"
			},
			"sequence": [
				{
					"step_id": "create_wo",
					"action": "create_doc",
					"params": {
						"doctype": "Work Order",
						"production_item": "TEST-MU-ITEM",
						"bom_no": self.bom_name,
						"qty": 10,
						"wip_warehouse": "WIP - SPP",
						"fg_warehouse": "Finished Goods - SPP",
						"source_warehouse": "Stores - SPP",
						"company": "Shree Polymer Products",
						"planned_start_date": frappe.utils.nowdate(),
						"__submit": True
					}
				},
				{
					"step_id": "create_jc",
					"action": "create_doc",
					"params": {
						"doctype": "Job Card",
						"work_order": "{{create_wo.name}}",
						"operation": "Test Operation",
						"workstation": "TEST-WORKSTATION",
						"for_quantity": 10,
						"company": "Shree Polymer Products",
						"wip_warehouse": "WIP - SPP"
					}
				},
				{
					"step_id": "create_se",
					"action": "make_mapped_doc",
					"params": {
						"source_doctype": "Work Order",
						"source_name": "{{create_wo.name}}",
						"target_doctype": "Stock Entry",
						"mapping_function": "erpnext.manufacturing.doctype.work_order.work_order.make_stock_entry",
						"args": {"purpose": "Material Transfer for Manufacture"}
					}
				}
			]
		}
		
		result = process_transaction(json.dumps(payload))
		self.assertEqual(result["status"], "success")
		
		# Verify Stock Entry
		se_name = result["results"]["create_se"]["name"]
		se = frappe.get_doc("Stock Entry", se_name)
		self.assertEqual(se.fg_completed_qty, 10.0)
		self.assertEqual(se.work_order, result["results"]["create_wo"]["name"])

	def test_atomic_rollback_complex_workflow(self):
		"""Test that a failed step in a manufacturing sequence rolls back everything."""
		payload = {
			"context": {"console_id": "CONSOLE_01"},
			"metadata": {
				"process_name": "Failed Orchestration",
				"reference_doctype": "Warehouse",
				"reference_name": "Stores - SPP"
			},
			"sequence": [
				{
					"step_id": "step_1_wo",
					"action": "create_doc",
					"params": {
						"doctype": "Work Order",
						"production_item": "TEST-MU-ITEM",
						"bom_no": self.bom_name,
						"qty": 10,
						"company": "Shree Polymer Products"
					}
				},
				{
					"step_id": "step_2_invalid",
					"action": "create_doc",
					"params": {
						"doctype": "Job Card",
						"work_order": "{{step_1_wo.name}}",
						"workstation": "NON-EXISTENT-WORKSTATION" # Should trigger error
					}
				}
			]
		}
		
		with self.assertRaises(Exception):
			process_transaction(json.dumps(payload))
		
		# Verify no Work Order was created due to rollback
		work_orders = frappe.get_all("Work Order", filters={"production_item": "TEST-MU-ITEM", "qty": 10})
		self.assertEqual(len(work_orders), 0)

	def test_create_bulk_clip_mappings(self):
		"""Test that _create_bulk_clip_mappings executes without UnboundLocalError."""
		# Ensure the table is dropped to test the existence check logic
		if frappe.db.table_exists("Item Clip Mapping"):
			frappe.db.sql("DROP TABLE `tabItem Clip Mapping`")
			
		payload = {
			"context": {"console_id": "TEST_CLIP_MAPPING", "operator": "mes_user"},
			"metadata": {
				"process_name": "Clip Mapping Test"
			},
			"sequence": [
				{
					"step_id": "map_clips",
					"action": "create_bulk_clip_mappings",
					"params": {
						"compound": "TEST-COMPOUND",
						"spp_batch_number": "TEST-BATCH-001",
						"clips": [
							{"sheeting_clip": "CLIP001", "qty": 10.5},
							{"sheeting_clip": "CLIP002", "qty": 5.0}
						]
					}
				}
			]
		}
		
		result = process_transaction(json.dumps(payload))
		
		self.assertEqual(result["status"], "success")
		self.assertIn("map_clips", result["results"])
		self.assertEqual(result["results"]["map_clips"]["created"], 2)
		
		# Verify records in the database
		mappings = frappe.db.get_all("Item Clip Mapping", filters={"spp_batch_number": "TEST-BATCH-001"}, fields=["sheeting_clip", "qty"])
		self.assertEqual(len(mappings), 2)
		clips_saved = [m.sheeting_clip for m in mappings]
		self.assertIn("CLIP001", clips_saved)
		self.assertIn("CLIP002", clips_saved)

	def test_create_doc_with_attachments(self):
		"""Test that __attachments parameter creates File records linked to the doc."""
		payload = {
			"context": {"console_id": "TEST_ATTACH", "operator": "mes_user"},
			"metadata": {
				"process_name": "Attachment Test"
			},
			"sequence": [
				{
					"step_id": "create_todo",
					"action": "create_doc",
					"params": {
						"doctype": "ToDo",
						"description": "Attachment Test ToDo",
						"__attachments": [
							"/files/test_doc_1.pdf",
							"/files/test_img_2.png"
						]
					}
				}
			]
		}
		
		result = process_transaction(json.dumps(payload))
		self.assertEqual(result["status"], "success")
		
		todo_name = result["results"]["create_todo"]["name"]
		
		# Verify File records
		files = frappe.get_all("File", filters={
			"attached_to_doctype": "ToDo",
			"attached_to_name": todo_name
		}, fields=["file_url"])
		
		self.assertEqual(len(files), 2)
		urls = [f.file_url for f in files]
		self.assertIn("/files/test_doc_1.pdf", urls)
		self.assertIn("/files/test_img_2.png", urls)

	def test_impacted_qi_capture(self):
		"""Test that Quality Inspection data is captured and returned in impacted_qi."""
		payload = {
			"context": {"console_id": "TEST_QI", "operator": "mes_user"},
			"metadata": {"process_name": "QI Test"},
			"sequence": [
				{
					"step_id": "create_qi",
					"action": "create_doc",
					"params": {
						"doctype": "Quality Inspection",
						"inspection_type": "In Process",
						"item_code": "TEST-MU-ITEM",
						"batch_no": "TEST-BATCH-001",
						"status": "Rejected",
						"deviation_reason": "Test Rejection",
						"sample_size": 1,
						"readings": [
							{
								"specification": "Hardness",
								"reading_1": "45",
								"status": "Rejected",
								"min_value": "50",
								"max_value": "60"
							}
						]
					}
				}
			]
		}
		
		result = process_transaction(json.dumps(payload))
		self.assertEqual(result["status"], "success")
		self.assertIn("impacted_qi", result)
		self.assertTrue(len(result["impacted_qi"]) > 0)
		
		qi_data = result["impacted_qi"][0]
		self.assertEqual(qi_data["status"], "Rejected")
		self.assertEqual(qi_data["item_code"], "TEST-MU-ITEM")
		self.assertEqual(len(qi_data["readings"]), 1)
		self.assertEqual(qi_data["readings"][0]["specification"], "Hardness")


def create_test_fixtures():
	"""Create a complete manufacturing setup for orchestration tests."""
	if frappe.flags.test_transaction_fixtures_created:
		return
	
	frappe.set_user("Administrator")
	
	# 1. Company
	if frappe.db.exists("DocType", "Company"):
		if not frappe.db.exists("Company", "Shree Polymer Products"):
			frappe.get_doc({
				"doctype": "Company",
				"company_name": "Shree Polymer Products",
				"abbr": "SPP",
				"default_currency": "INR"
			}).insert()
	
	# 2. Warehouses
	if frappe.db.exists("DocType", "Warehouse"):
		for wh in ["Stores - SPP", "WIP - SPP", "Finished Goods - SPP"]:
			if not frappe.db.exists("Warehouse", wh):
				frappe.get_doc({
					"doctype": "Warehouse",
					"warehouse_name": wh,
					"company": "Shree Polymer Products"
				}).insert()
			
	# 3. Item Group
	if frappe.db.exists("DocType", "Item Group"):
		if not frappe.db.exists("Item Group", "Products"):
			frappe.get_doc({
				"doctype": "Item Group",
				"item_group_name": "Products",
				"is_group": 0,
				"parent_item_group": "All Item Groups"
			}).insert()
		
	# 4. Raw Material Item
	if frappe.db.exists("DocType", "Item"):
		if not frappe.db.exists("Item", "TEST-RM-ITEM"):
			frappe.get_doc({
				"doctype": "Item",
				"item_code": "TEST-RM-ITEM",
				"item_name": "Test Raw Material",
				"stock_uom": "Kg",
				"item_group": "Products",
				"is_stock_item": 1,
				"valuation_rate": 10.0,
				"standard_rate": 10.0,
				"gst_hsn_code": "999900"
			}).insert()
		
	# 5. Finished Good Item
	if frappe.db.exists("DocType", "Item"):
		if not frappe.db.exists("Item", "TEST-MU-ITEM"):
			frappe.get_doc({
				"doctype": "Item",
				"item_code": "TEST-MU-ITEM",
				"item_name": "Test Manufacturing Item",
				"stock_uom": "Nos",
				"item_group": "Products",
				"is_stock_item": 1,
				"standard_rate": 100.0,
				"gst_hsn_code": "999900"
			}).insert()
		
		# Force update rates if items already existed
		frappe.db.set_value("Item", "TEST-RM-ITEM", "valuation_rate", 10.0)
		frappe.db.set_value("Item", "TEST-RM-ITEM", "standard_rate", 10.0)
		frappe.db.set_value("Item", "TEST-MU-ITEM", "valuation_rate", 100.0)
		frappe.db.set_value("Item", "TEST-MU-ITEM", "standard_rate", 100.0)
	
	# 5.5 Operation
	if frappe.db.exists("DocType", "Operation"):
		if not frappe.db.exists("Operation", "Test Operation"):
			frappe.get_doc({
				"doctype": "Operation",
				"operation": "Test Operation",
				"name": "Test Operation"
			}).insert()

	# 6. Workstation
	if frappe.db.exists("DocType", "Workstation"):
		if not frappe.db.exists("Workstation", "TEST-WORKSTATION"):
			frappe.get_doc({
				"doctype": "Workstation",
				"workstation_name": "TEST-WORKSTATION",
				"name": "TEST-WORKSTATION",
				"production_capacity": 1,
				"company": "Shree Polymer Products"
			}).insert()
		
	# 7. BOM
	if frappe.db.exists("DocType", "BOM"):
		bom_name = frappe.db.get_value("BOM", {"item": "TEST-MU-ITEM", "is_active": 1})
		if not bom_name:
			bom = frappe.get_doc({
				"doctype": "BOM",
				"item": "TEST-MU-ITEM",
				"is_default": 1,
				"is_active": 1,
				"quantity": 1,
				"with_operations": 1,
				"items": [{
					"item_code": "TEST-RM-ITEM",
					"qty": 2
				}],
				"operations": [{
					"operation": "Test Operation",
					"workstation": "TEST-WORKSTATION",
					"time_in_mins": 60,
					"operating_cost": 100
				}]
			}).insert()
			bom.reload() # Reload to avoid TimestampMismatchError
			bom.submit()
			bom_name = bom.name
			
		# Store BOM name for use in tests
		TestTransactionEngine.bom_name = bom_name
	
	frappe.db.commit()
	frappe.flags.test_transaction_fixtures_created = True
