# -*- coding: utf-8 -*-
import frappe
import unittest
import json
from shree_polymer_ops.api import validate_cut_bit_asset, submit_cut_bit_transfer

class TestCutBitTransfer(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		"""Set up test fixtures once for all test methods."""
		frappe.set_user("Administrator")
		cls.create_fixtures()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		pass

	@classmethod
	def create_fixtures(cls):
		# 1. Company
		if not frappe.db.exists("Company", "Shree Polymer Products"):
			frappe.get_doc({
				"doctype": "Company",
				"company_name": "Shree Polymer Products",
				"abbr": "SPP",
				"default_currency": "INR",
				"gst_category": "Registered Regular"
			}).insert()

		# 2. Warehouses
		for wh in ["Sheeting - SPP", "Unit-2 - SPP", "Cutbit - SPP"]:
			if not frappe.db.exists("Warehouse", wh):
				frappe.get_doc({
					"doctype": "Warehouse",
					"warehouse_name": wh,
					"company": "Shree Polymer Products"
				}).insert()

		# 3. Items
		if not frappe.db.exists("Item", "TEST-COMPOUND-CB"):
			frappe.get_doc({
				"doctype": "Item",
				"item_code": "TEST-COMPOUND-CB",
				"item_name": "Test Compound for Cut Bit",
				"item_group": "Raw Material",
				"is_stock_item": 1,
				"has_batch_no": 1,
				"create_new_batch": 1,
				"gst_hsn_code": "999900"
			}).insert()

		# 4. Batch
		if not frappe.db.exists("Batch", "BATCH-CB-001"):
			frappe.get_doc({
				"doctype": "Batch",
				"batch_id": "BATCH-CB-001",
				"item": "TEST-COMPOUND-CB"
			}).insert()

		# 5. Stock Balance
		try:
			se = frappe.get_doc({
				"doctype": "Stock Entry",
				"purpose": "Material Receipt",
				"company": "Shree Polymer Products",
				"items": [
					{
						"item_code": "TEST-COMPOUND-CB",
						"t_warehouse": "Sheeting - SPP",
						"qty": 100,
						"batch_no": "BATCH-CB-001",
						"cost_center": "Main - SPP"
					},
					{
						"item_code": "TEST-COMPOUND-CB",
						"t_warehouse": "Unit-2 - SPP",
						"qty": 100,
						"batch_no": "BATCH-CB-001",
						"cost_center": "Main - SPP"
					}
				]
			})
			se.insert()
			se.submit()
		except Exception:
			pass

		# 6. Assets (Clip and Bin)
		if frappe.db.exists("DocType", "Sheeting Clip"):
			if not frappe.db.exists("Sheeting Clip", "CLIP-001"):
				frappe.get_doc({"doctype": "Sheeting Clip", "name": "CLIP-001", "barcode_text": "CLIP-001"}).insert()
		
		if frappe.db.exists("DocType", "Asset"):
			if not frappe.db.exists("Asset", "BIN-001"):
				frappe.get_doc({"doctype": "Asset", "name": "BIN-001", "barcode_text": "BIN-001"}).insert()

		# 7. Mappings
		# Clip Mapping
		if not frappe.db.get_value("Item Clip Mapping", {"sheeting_clip": "CLIP-001", "is_retired": 0}):
			frappe.get_doc({
				"doctype": "Item Clip Mapping",
				"sheeting_clip": "CLIP-001",
				"compound": "TEST-COMPOUND-CB",
				"spp_batch_number": "BATCH-CB-001",
				"qty": 10,
				"is_retired": 0
			}).insert()

		# Bin Mapping
		if not frappe.db.get_value("Item Bin Mapping", {"blanking__bin": "BIN-001", "is_retired": 0}):
			frappe.get_doc({
				"doctype": "Item Bin Mapping",
				"blanking__bin": "BIN-001",
				"compound": "TEST-COMPOUND-CB",
				"spp_batch_number": "BATCH-CB-001",
				"qty": 20,
				"is_retired": 0
			}).insert()

	def test_validate_clip(self):
		res = validate_cut_bit_asset("CLIP-001")
		self.assertEqual(res["status"], "Success")
		self.assertEqual(res["asset_type"], "Clip")
		self.assertEqual(res["item_code"], "TEST-COMPOUND-CB")
		self.assertEqual(res["source_warehouse"], "Sheeting - SPP")

	def test_validate_bin(self):
		res = validate_cut_bit_asset("BIN-001")
		self.assertEqual(res["status"], "Success")
		self.assertEqual(res["asset_type"], "Bin")
		self.assertEqual(res["item_code"], "TEST-COMPOUND-CB")
		self.assertEqual(res["source_warehouse"], "Unit-2 - SPP")

	def test_submit_transfer_polymorphic(self):
		# Validate first to get meta
		clip_info = validate_cut_bit_asset("CLIP-001")
		bin_info = validate_cut_bit_asset("BIN-001")

		payload = {
			"items": [
				{
					"item_code": clip_info["item_code"],
					"native_batch_no": clip_info["native_batch_no"],
					"qty": 5,
					"asset_id": "CLIP-001",
					"mapping_name": clip_info["mapping_name"],
					"source_warehouse": clip_info["source_warehouse"]
				},
				{
					"item_code": bin_info["item_code"],
					"native_batch_no": bin_info["native_batch_no"],
					"qty": 15,
					"asset_id": "BIN-001",
					"mapping_name": bin_info["mapping_name"],
					"source_warehouse": bin_info["source_warehouse"]
				}
			]
		}

		res = submit_cut_bit_transfer(json.dumps(payload))
		self.assertEqual(res["status"], "Success")
		
		# 1. Verify Stock Entry
		se_name = res["reference_name"]
		se = frappe.get_doc("Stock Entry", se_name)
		self.assertEqual(se.purpose, "Repack")
		
		# Should have 4 items (2 source, 2 target)
		self.assertEqual(len(se.items), 4)

		# Check target row has mix_barcode
		target_rows = [it for it in se.items if it.t_warehouse == "Cutbit - SPP"]
		for row in target_rows:
			self.assertEqual(row.mix_barcode, f"CB_{row.item_code}")
			self.assertEqual(row.batch_no, f"Cutbit_{row.item_code}")

		# 2. Verify Mappings are retired
		clip_retired = frappe.db.get_value("Item Clip Mapping", clip_info["mapping_name"], "is_retired")
		bin_retired = frappe.db.get_value("Item Bin Mapping", bin_info["mapping_name"], "is_retired")
		
		self.assertEqual(int(clip_retired), 1)
		self.assertEqual(int(bin_retired), 1)

		# 3. Verify Sync Data in Response
		self.assertIn("impacted_balances", res)
		self.assertIn("impacted_clips", res)
		self.assertIn("impacted_bins", res)
		
		# Confirm full objects are returned, not just names
		self.assertTrue(len(res["impacted_clips"]) > 0)
		self.assertEqual(res["impacted_clips"][0]["name"], clip_info["mapping_name"])
		self.assertIn("compound", res["impacted_clips"][0])
		
		self.assertTrue(len(res["impacted_bins"]) > 0)
		self.assertEqual(res["impacted_bins"][0]["name"], bin_info["mapping_name"])
		self.assertIn("blanking__bin", res["impacted_bins"][0])
