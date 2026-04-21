# -*- coding: utf-8 -*-
import frappe
import unittest
from frappe.utils import add_to_date, nowdate, getdate
from shree_polymer_ops.api import TransactionEngine

class TestExpiryCalculation(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        
        # 1. Create a Test Item with Shelf Life
        self.item_code = "TEST-EXP-ITEM-001"
        if not frappe.db.exists("Item", self.item_code):
            item = frappe.get_doc({
                "doctype": "Item",
                "item_code": self.item_code,
                "item_name": "Test Expiry Item",
                "item_group": "All Item Groups",
                "stock_uom": "Kg",
                "is_stock_item": 1,
                "has_batch_no": 1,
                "has_expiry_date": 1,
                "shelf_life_in_days": 30
            }).insert()
        else:
            frappe.db.set_value("Item", self.item_code, "shelf_life_in_days", 30)
            
        # 2. Create a Batch WITHOUT an Expiry Date
        self.batch_no = "BATCH-EXP-001"
        if frappe.db.exists("Batch", self.batch_no):
            frappe.delete_doc("Batch", self.batch_no)
            
        self.mfg_date = nowdate()
        self.batch = frappe.get_doc({
            "doctype": "Batch",
            "item_code": self.item_code,
            "batch_id": self.batch_no,
            "manufacturing_date": self.mfg_date,
            "expiry_date": None # Explicitly None to test the fallback
        }).insert()
        
        # 3. Create a Dummy Warehouse if not exists
        self.warehouse = "Test Warehouse - EXP"
        if not frappe.db.exists("Warehouse", self.warehouse):
            frappe.get_doc({
                "doctype": "Warehouse",
                "warehouse_name": self.warehouse,
                "company": "Shree Polymer Products"
            }).insert()

    def tearDown(self):
        frappe.db.rollback()

    def test_fallback_expiry_calculation(self):
        """Verify that _fetch_impacted_balances calculates expiry if missing from Batch."""
        engine = TransactionEngine()
        
        # Manually add the key to impacted_keys
        engine.impacted_keys.add((self.item_code, self.warehouse, self.batch_no))
        
        # Execute balance fetch
        balances = engine._fetch_impacted_balances()
        
        # Find the relevant balance entry
        test_balance = next((b for b in balances if b["batch_no"] == self.batch_no), None)
        
        self.assertIsNotNone(test_balance, "Balance entry for test batch not found")
        
        # Calculated Expected Expiry: Mfg Date + 30 Days
        expected_expiry = getdate(add_to_date(self.mfg_date, days=30))
        returned_expiry = getdate(test_balance["batch_expiry"])
        
        self.assertEqual(returned_expiry, expected_expiry, f"Expiry date fallback calculation failed. Expected {expected_expiry}, got {returned_expiry}")
        print(f"\n✅ Fallback Expiry Verified: {returned_expiry}")

    def test_no_expiry_if_no_shelf_life(self):
        """Verify that it returns None if both Batch expiry and Item shelf life are missing."""
        # Update item to have 0 shelf life
        frappe.db.set_value("Item", self.item_code, "shelf_life_in_days", 0)
        
        engine = TransactionEngine()
        engine.impacted_keys.add((self.item_code, self.warehouse, self.batch_no))
        
        balances = engine._fetch_impacted_balances()
        test_balance = next((b for b in balances if b["batch_no"] == self.batch_no), None)
        
        self.assertIsNone(test_balance["batch_expiry"], "Expiry should be None if shelf life is 0 and batch expiry is missing")
        print("✅ No Shelf Life case verified (returns None)")
