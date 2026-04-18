# -*- coding: utf-8 -*-
import frappe
import unittest
import json
from shree_polymer_ops.api import process_transaction

class TestAttachments(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.begin()

	def tearDown(self):
		frappe.db.rollback()

	def test_attachment_creation(self):
		payload = {
			"context": {"console_id": "TEST_ATTACH"},
			"metadata": {"process_name": "Test Attach"},
			"sequence": [
				{
					"step_id": "todo_1",
					"action": "create_doc",
					"params": {
						"doctype": "ToDo",
						"description": "Attachment Test",
						"__attachments": ["https://example.com/test1.pdf", "https://example.com/test2.png"]
					}
				}
			]
		}
		
		result = process_transaction(json.dumps(payload))
		print(f"\nResult: {frappe.as_json(result)}")
		self.assertEqual(result["status"], "success")
		
		todo_name = result["results"]["todo_1"]["name"]
		print(f"Created ToDo Name: {todo_name}")
		
		# Verify File records
		files = frappe.get_all("File", filters={
			"attached_to_doctype": "ToDo",
			"attached_to_name": todo_name
		}, fields=["*"])
		print(f"Files found: {json.dumps(files, indent=2)}")
		
		self.assertEqual(len(files), 2)
		urls = [f.file_url for f in files]
		self.assertIn("/files/test1.pdf", urls)
		self.assertIn("/files/test2.png", urls)
