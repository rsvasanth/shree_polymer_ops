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
def process_transaction(payload=None):
	"""
	Main entry point for the Generic Transaction Engine.
	
	Args:
		payload (str/dict): JSON payload containing context, sequence, and metadata
		
	Returns:
		dict: Response with status, log_name, and results
	"""
	# Handle payload from either form_dict or request JSON body
	if not payload:
		payload = frappe.request.json.get('payload') if frappe.request.json else None
	
	if not payload:
		frappe.throw("Payload is required")
	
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
		# 1. Create transaction log FIRST and commit it so it persists regardless of success/failure
		try:
			# Idempotency check BEFORE creating a new log
			existing_log = self._check_existing_transaction()
			if existing_log:
				if existing_log.status == "Success":
					# Return previous success results
					return {
						"status": "success",
						"log_name": existing_log.name,
						"results": json.loads(existing_log.step_results) if existing_log.step_results else {},
						"was_idempotent": True
					}
				elif existing_log.status == "In Progress":
					frappe.throw(_("Transaction already in progress: {0}").format(existing_log.name))

			self.log = self._create_log()
			frappe.db.commit()
		except Exception as log_error:
			# If we can't even log, we should still try to proceed but this is a critical state
			if not isinstance(log_error, frappe.ValidationError):
				frappe.log_error(f"Failed to create MES Transaction Log: {str(log_error)}")
			
			# Re-raise to prevent un-logged transactions
			raise

		try:
			# Start a savepoint for the BUSINESS logic
			frappe.db.savepoint('mes_transaction')
			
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
			
			# Commit business transaction
			frappe.db.commit()
			
			# Update log to success (persists because of final commit or separate logic)
			self._update_log_success()
			
			return {
				"status": "success",
				"log_name": self.log.name,
				"results": self.step_results
			}
			
		except Exception as e:
			# Rollback BUSINESS logic to savepoint
			frappe.db.rollback(save_point='mes_transaction')
			
			# Update log to failed (this will persist because we'll call commit or it's outside rollback)
			if self.log:
				self._update_log_failed(str(e))
			
			# Re-raise the exception for the caller
			frappe.throw(str(e))
	
	def _check_existing_transaction(self):
		"""Check for existing transaction with same reference."""
		if not self.reference_name:
			return None
			
		logs = frappe.get_all(
			"MES Transaction Log",
			filters={
				"reference_name": self.reference_name,
				"status": ["in", ["Success", "In Progress"]]
			},
			fields=["name", "status", "step_results"],
			order_by="creation desc",
			limit=1
		)

		return logs[0] if logs else None
	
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
			# Match all placeholders in the string
			pattern = r'\{\{([^}]+)\}\}'
			matches = re.findall(pattern, data)
			
			if not matches:
				return data
				
			# If it's a single exact match (e.g., "{{qty}}"), return the raw value to preserve type
			if len(matches) == 1 and data.strip() == "{{" + matches[0] + "}}":
				match = matches[0]
				parts = match.split('.')
				root_key = parts[0]
				
				if root_key in self.step_results:
					value = self.step_results[root_key]
				elif root_key in self.context:
					value = self.context[root_key]
				elif root_key == 'context':
					value = self.context
				else:
					frappe.throw(_("Reference not found: {0}").format(root_key))
				
				for part in parts[1:]:
					if isinstance(value, dict):
						value = value.get(part)
					else:
						value = getattr(value, part, None)
				return value
			
			# For multiple placeholders or concatenated text, convert results to strings
			for match in matches:
				parts = match.split('.')
				root_key = parts[0]
				
				if root_key in self.step_results:
					value = self.step_results[root_key]
				elif root_key in self.context:
					value = self.context[root_key]
				elif root_key == 'context':
					value = self.context
				else:
					frappe.throw(_("Reference not found: {0}").format(root_key))
				
				for part in parts[1:]:
					if isinstance(value, dict):
						value = value.get(part)
					else:
						value = getattr(value, part, None)
				
				data = data.replace("{{" + match + "}}", str(value) if value is not None else "")
			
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
		elif action == "set_value":
			return self._set_value(params)
		else:
			frappe.throw(_("Unknown action: {0}").format(action))
	
	def _create_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Create a new document."""
		# Determination of submission intent
		submit = params.pop('__submit', False)
		# Explicitly pop docstatus to prevent premature submission during get_doc/insert
		docstatus_in_params = params.pop('docstatus', 0)
		if docstatus_in_params == 1:
			submit = True
			
		set_missing = params.pop('__set_missing_values', False)
		run_methods = params.pop('__run_methods', [])
		
		doc = frappe.get_doc(params)
		
		# v15 Compatibility: Ensure we insert with docstatus 0
		doc.docstatus = 0
		for d in doc.get_all_children():
			d.docstatus = 0
			
		# User Recommendation: Allow batch_no priority by enabling use_serial_batch_fields
		if doc.doctype == "Stock Entry":
			try:
				# Aggressively identify and handle items
				for item in doc.items:
					# A produced item (finished good) has a Target Warehouse but usually no Source Warehouse
					is_produced = bool(item.get("t_warehouse") and not item.get("s_warehouse"))
					# A consumption item (raw material) has a Source Warehouse but usually no Target Warehouse
					is_consumed = bool(item.get("s_warehouse") and not item.get("t_warehouse"))
					
					if is_produced:
						# Clear batch_no for items being produced to ensure ERPNext handles it
						item.batch_no = None
						item.use_serial_batch_fields = 0
					elif is_consumed:
						# Map scanned barcodes to batch_no for consumption items ONLY
						if not item.get("batch_no"):
							if item.get("mix_barcode"):
								item.batch_no = item.get("mix_barcode")
							elif item.get("spp_batch_number"):
								item.batch_no = item.get("spp_batch_number")
								
						if item.get("batch_no") or item.get("serial_no"):
							item.use_serial_batch_fields = 1
			except Exception:
				pass
		
		if set_missing:
			if doc.doctype == "Stock Entry":
				# Ensure mandatory fields are set before set_missing_values
				for item in doc.items:
					if not item.uom or not item.stock_uom:
						item_info = frappe.db.get_value("Item", item.item_code, ["stock_uom"], as_dict=True)
						if item_info:
							if not item.uom: item.uom = item_info.stock_uom
							if not item.stock_uom: item.stock_uom = item_info.stock_uom
					if not item.conversion_factor:
						item.conversion_factor = 1.0
			doc.set_missing_values()
			
		# Aggressive cleanup before insert: 
		# If the payload already has SABBs or if set_missing_values created them,
		# we MUST clear the legacy fields to avoid the v15 validation error.
		self._clear_legacy_stock_fields(doc)
		doc.insert(ignore_permissions=True)
		
		for method in run_methods:
			if isinstance(method, str):
				doc.run_method(method)
			elif isinstance(method, dict):
				m_name = method.get('method')
				m_args = method.get('args', {})
				doc.run_method(m_name, **m_args)
		
		if run_methods:
			doc.save(ignore_permissions=True)
			
		# Handle explicit submission
		if submit:
			# Reload doc from database to get latest state (including any bundles created during insert)
			if doc.doctype == "Stock Entry":
				doc.reload()
			self._clear_legacy_stock_fields(doc)
			# Log for debugging (safely)
			if hasattr(doc, 'items'):
				for item in doc.items:
					frappe.logger().debug(f"DEBUG SABB: item={item.item_code}, bundle={getattr(item, 'serial_and_batch_bundle', 'N/A')}, batch={getattr(item, 'batch_no', 'N/A')}")
			doc.submit()
			
		return doc.as_dict()

	def _clear_legacy_stock_fields(self, doc):
		"""Helper to clear batch_no/serial_no if SABB is already linked."""
		# In ERPNext v15, providing both batch_no and serial_and_batch_bundle 
		# triggers a ValidationError "has already created. Please remove..."
		if doc.doctype in ["Stock Entry", "Purchase Receipt", "Delivery Note"]:
			for item in doc.items:
				# 1. ERPNext v15 Aggressive Clear: If bundle is linked
				if item.get("serial_and_batch_bundle"):
					item.batch_no = None
					item.serial_no = None
					item.use_serial_batch_fields = 0
				
				# 2. Project Clear: Produced items MUST NOT have batch_no pre-assigned
				# A produced item has a Target Warehouse but no Source Warehouse
				if item.get("t_warehouse") and not item.get("s_warehouse"):
					item.batch_no = None
					item.use_serial_batch_fields = 0

				# Persist to database immediately if we are in a save/submit cycle
				if item.name and (not item.batch_no or not item.use_serial_batch_fields):
					item.db_set({
						'batch_no': item.batch_no,
						'serial_no': item.serial_no,
						'use_serial_batch_fields': item.use_serial_batch_fields
					}, update_modified=False)
	
	def _submit_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Submit an existing document."""
		doctype = params.get('doctype')
		name = params.get('name')
		
		doc = frappe.get_doc(doctype, name)
		doc.submit()
		
		return doc.as_dict()
	
	def _set_value(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Set value directly in database."""
		doctype = params.get('doctype')
		name = params.get('name')
		values = params.get('values', {})
		
		frappe.db.set_value(doctype, name, values)
		
		# Return the updated doc as dict
		doc = frappe.get_doc(doctype, name)
		return doc.as_dict()

	def _update_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Update an existing document."""
		doctype = params.get('doctype')
		name = params.get('name')
		values = {k: v for k, v in params.get('values', {}).items() if not k.startswith('__')}
		run_methods = params.get('__run_methods', [])
		
		doc = frappe.get_doc(doctype, name)
		doc.update(values)
		
		if run_methods:
			for method_info in run_methods:
				if isinstance(method_info, str):
					doc.run_method(method_info)
				elif isinstance(method_info, dict):
					doc.run_method(method_info.get('method'), **method_info.get('args', {}))
			doc.save(ignore_permissions=True)
		else:
			doc.save(ignore_permissions=True)
			
		if params.get('__submit'):
			doc.submit()
		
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
		
		# If reference is missing, try to set it from the last successful document action
		if not self.log.reference_doctype or not self.log.reference_name:
			last_doc = None
			for result in self.step_results.values():
				if isinstance(result, dict) and result.get("doctype") and result.get("name"):
					last_doc = result
			
			if last_doc:
				self.log.reference_doctype = last_doc["doctype"]
				self.log.reference_name = last_doc["name"]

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
