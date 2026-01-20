# -*- coding: utf-8 -*-
# Copyright (c) 2026, Shree Polymer and contributors
# For license information, please see license.txt

"""
Generic Transaction Engine API
Provides atomic orchestration of ERPNext workflows via action sequences.
"""

from __future__ import unicode_literals
import frappe
from frappe import _
import json
import re
import traceback as tb
from typing import Dict, Any, List


@frappe.whitelist()
def process_transaction(payload):
	"""
	Main entry point for the Generic Transaction Engine.
	
	Args:
		payload (str/dict): JSON payload containing context, sequence, and metadata
		
	Returns:
		dict: Response with status, log_name, and results
	"""
	if isinstance(payload, str):
		payload = json.loads(payload)
	
	engine = TransactionEngine(payload)
	return engine.execute()


class TransactionEngine:
	"""
	Orchestrates atomic execution of multi-step ERP transactions.
	"""
	
	def __init__(self, payload: Dict[str, Any]):
		self.payload = payload
		self.context = payload.get('context', {})
		self.sequence = payload.get('sequence', [])
		self.metadata = payload.get('metadata', {})
		self.process_name = self.metadata.get('process_name', 'Unknown Process')
		self.reference_doctype = self.metadata.get('reference_doctype')
		self.reference_name = self.metadata.get('reference_name')
		self.step_results = {}
		self.log = None
		
	def execute(self) -> Dict[str, Any]:
		"""
		Execute the transaction sequence with atomic commit/rollback.
		
		Returns:
			dict: Transaction result with status and details
		"""
		try:
			# Idempotency check
			existing_log = self._check_existing_transaction()
			if existing_log:
				frappe.throw(_("Transaction already in progress: {0}").format(existing_log.name))
			
			# Create transaction log
			self.log = self._create_log()
			
			# Begin database transaction
			frappe.db.begin()
			
			# Execute each step in sequence
			for idx, step in enumerate(self.sequence, start=1):
				step_id = step.get('step_id')
				action = step.get('action')
				params = step.get('params', {})
				
				# Resolve placeholders in params
				resolved_params = self._resolve_placeholders(params)
				
				# Execute the action
				result = self._execute_action(action, resolved_params)
				
				# Store result for future steps
				self.step_results[step_id] = result
			
			# Commit transaction
			frappe.db.commit()
			
			# Update log to success
			self._update_log_success()
			
			return {
				"status": "success",
				"log_name": self.log.name,
				"results": self.step_results
			}
			
		except Exception as e:
			# Rollback on any error
			frappe.db.rollback()
			
			# Update log to failed
			if self.log:
				self._update_log_failed(str(e))
			
			# Re-raise the exception
			frappe.throw(str(e))
	
	def _check_existing_transaction(self):
		"""Check for existing in-progress transaction with same reference."""
		if not self.reference_name:
			return None
			
		return frappe.db.get_value(
			"MES Transaction Log",
			{
				"reference_name": self.reference_name,
				"status": "In Progress"
			},
			"name"
		)
	
	def _create_log(self):
		"""Create a new MES Transaction Log entry."""
		log_data = {
			"doctype": "MES Transaction Log",
			"process_name": self.process_name,
			"status": "In Progress",
			"payload": json.dumps(self.payload, indent=2),
			"retry_count": 0
		}
		
		# Only set reference if both are present to satisfy Dynamic Link validation
		if self.reference_doctype and self.reference_name:
			log_data["reference_doctype"] = self.reference_doctype
			log_data["reference_name"] = self.reference_name
			
		log = frappe.get_doc(log_data)
		log.insert(ignore_permissions=True)
		frappe.db.commit()  # Commit log creation separately
		return log
	
	def _resolve_placeholders(self, data: Any) -> Any:
		"""
		Recursively resolve placeholders like {{step_1.name}} in the data.
		
		Args:
			data: Data structure to resolve (dict, list, or string)
			
		Returns:
			Resolved data structure
		"""
		if isinstance(data, dict):
			return {k: self._resolve_placeholders(v) for k, v in data.items()}
		elif isinstance(data, list):
			return [self._resolve_placeholders(item) for item in data]
		elif isinstance(data, str):
			# Find all placeholders in format {{step_id.field}}
			pattern = r'\{\{([^}]+)\}\}'
			matches = re.findall(pattern, data)
			
			for match in matches:
				parts = match.split('.')
				step_id = parts[0]
				
				if step_id not in self.step_results:
					frappe.throw(_("Step result not found: {0}").format(step_id))
				
				# Navigate nested fields
				value = self.step_results[step_id]
				for part in parts[1:]:
					if isinstance(value, dict):
						value = value.get(part)
					else:
						value = getattr(value, part, None)
				
				# Replace placeholder with value
				data = data.replace("{{" + match + "}}", str(value))
			
			return data
		else:
			return data
	
	def _execute_action(self, action: str, params: Dict[str, Any]) -> Any:
		"""
		Execute a specific action.
		
		Args:
			action: Action type (create_doc, submit_doc, update_doc, etc.)
			params: Action parameters
			
		Returns:
			Action result
		"""
		if action == "create_doc":
			return self._create_doc(params)
		elif action == "submit_doc":
			return self._submit_doc(params)
		elif action == "update_doc":
			return self._update_doc(params)
		elif action == "cancel_doc":
			return self._cancel_doc(params)
		elif action == "make_mapped_doc":
			return self._make_mapped_doc(params)
		elif action == "get_doc":
			return self._get_doc(params)
		elif action == "call_method":
			return self._call_method(params)
		else:
			frappe.throw(_("Unknown action: {0}").format(action))
	
	def _create_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Create a new document."""
		submit = params.pop('__submit', False)
		doc = frappe.get_doc(params)
		doc.insert(ignore_permissions=True)
		
		if submit:
			doc.submit()
			
		return doc.as_dict()
	
	def _submit_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Submit an existing document."""
		doctype = params.get('doctype')
		name = params.get('name')
		
		doc = frappe.get_doc(doctype, name)
		doc.submit()
		
		return doc.as_dict()
	
	def _update_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Update an existing document."""
		doctype = params.get('doctype')
		name = params.get('name')
		values = params.get('values', {})
		
		doc = frappe.get_doc(doctype, name)
		for key, value in values.items():
			setattr(doc, key, value)
		doc.save(ignore_permissions=True)
		
		return doc.as_dict()
	
	def _cancel_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Cancel a submitted document."""
		doctype = params.get('doctype')
		name = params.get('name')
		
		doc = frappe.get_doc(doctype, name)
		doc.cancel()
		
		return doc.as_dict()
	
	def _make_mapped_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Create a mapped document using Frappe's mapping functions."""
		source_doctype = params.get('source_doctype')
		source_name = params.get('source_name')
		target_doctype = params.get('target_doctype')
		mapping_function = params.get('mapping_function')
		
		# Dynamically import the mapping function
		args = params.get('args', {})
		
		doc = None
		if mapping_function:
			mapper = frappe.get_attr(mapping_function)
			doc = mapper(source_name, **args)
		else:
			# Use generic get_mapped_doc
			from frappe.model.mapper import get_mapped_doc
			doc = get_mapped_doc(source_doctype, source_name, target_doctype, **args)
		
		if not doc:
			frappe.throw(_("Mapping function {0} returned None for {1} {2}").format(
				mapping_function or "get_mapped_doc", source_doctype, source_name
			))
			
		# Handle cases where mapper returns a dict instead of a Doc object
		if isinstance(doc, dict):
			doc = frappe.get_doc(doc)
			
		doc.insert(ignore_permissions=True)
		
		return doc.as_dict()

	def _get_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Fetch an existing document."""
		doctype = params.get('doctype')
		name = params.get('name')
		filters = params.get('filters')
		
		if name:
			doc = frappe.get_doc(doctype, name)
		elif filters:
			name = frappe.db.get_value(doctype, filters, "name")
			if not name:
				frappe.throw(_("{0} not found for filters {1}").format(doctype, json.dumps(filters)))
			doc = frappe.get_doc(doctype, name)
		else:
			frappe.throw(_("Missing 'name' or 'filters' for get_doc"))
			
		return doc.as_dict()

	def _call_method(self, params: Dict[str, Any]) -> Any:
		"""Call a method on a document."""
		doctype = params.get('doctype')
		name = params.get('name')
		method = params.get('method')
		args = params.get('args', {})
		
		doc = frappe.get_doc(doctype, name)
		return doc.run_method(method, **args)
	
	def _update_log_success(self):
		"""Update transaction log to Success status."""
		self.log.status = "Success"
		self.log.step_results = json.dumps(self.step_results, indent=2, default=str)
		self.log.save(ignore_permissions=True)
		frappe.db.commit()
	
	def _update_log_failed(self, error_message: str):
		"""Update transaction log to Failed status."""
		self.log.status = "Failed"
		self.log.error_message = error_message + "\n\n" + tb.format_exc()
		self.log.retry_count = (self.log.retry_count or 0) + 1
		self.log.save(ignore_permissions=True)
		frappe.db.commit()


@frappe.whitelist()
def retry_transaction(log_name):
	"""
	Retry a failed transaction using stored payload.
	
	Args:
		log_name: Name of the MES Transaction Log to retry
		
	Returns:
		dict: Transaction result
	"""
	log = frappe.get_doc("MES Transaction Log", log_name)
	
	if log.status != "Failed":
		frappe.throw(_("Can only retry failed transactions"))
	
	payload = json.loads(log.payload)
	engine = TransactionEngine(payload)
	
	# Update retry reference
	engine.log = log
	log.status = "In Progress"
	log.save(ignore_permissions=True)
	
		return engine.execute()


@frappe.whitelist()
def process_mixing_payload(payload):
	"""
	Process Mixing Process Entry payload from console app.
	Now using the template-driven architecture for flexibility.
	"""
	from shree_polymer_ops.api_dynamic import process_mixing_payload_dynamic
	return process_mixing_payload_dynamic(payload)


def _build_stock_entry_items(consumption_items, fg_item, fg_qty):
	"""
	Build stock entry items array for consumption and finished goods.
	
	Args:
		consumption_items: List of scanned consumption items
		fg_item: Finished goods item code
		fg_qty: Finished goods quantity
		
	Returns:
		list: Stock Entry Detail items
	"""
	items = []
	
	# Add consumption items (source)
	for item in consumption_items:
		items.append({
			"item_code": item.get('item_code'),
			"qty": item.get('qty'),
			"batch_no": item.get('batch_no'),
			"s_warehouse": "Stores - SPP",  # Source warehouse, can be dynamic
			"t_warehouse": None  # Pure consumption
		})
	
	# Add finished goods item (target)
	items.append({
		"item_code": fg_item,
		"qty": fg_qty,
		"is_finished_item": 1,
		"s_warehouse": None,
		"t_warehouse": "Finished Goods - SPP"  # Target warehouse, can be dynamic
	})
	
	return items
