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
from frappe.utils import flt, get_link_to_form, now_datetime, now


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

	# ── Process-specific routing ───────────────────────────────────────────────
	# Some processes have dedicated handlers with business logic the generic
	# TransactionEngine cannot replicate (e.g. batch auto-creation, SABB handling,
	# asset retirement).  Route them BEFORE building the engine so they use the
	# proven, fully-featured implementation.
	#
	# run_legacy_sync=False: the Console architecture calls Legacy Bridge
	# independently via execute_submission_step.  The dedicated handler must not
	# make a second Legacy call, or Legacy will receive a duplicate transaction.
	context = payload.get("context", payload)
	process_code = (
		context.get("metadata", {}).get("process_code")
		or payload.get("metadata", {}).get("process_code")
	)

	if process_code == "CUT_BIT_TRANSFER":
		return submit_cut_bit_transfer(context, run_legacy_sync=False)

	try:
		engine = TransactionEngine(payload)
		return engine.execute()
	except Exception as e:
		# Log error but return structured failed status to avoid non-200 responses 
		# for business logic failures (which prevents console from parsing result)
		frappe.log_error(title="MES Transaction Engine Failure", message=frappe.get_traceback())
		
		# Clear messages to prevent Frappe framework from overriding status code
		frappe.clear_messages()
		
		# Capture partial results and warnings if available on the exception
		partial_results = getattr(e, 'partial_results', {})
		log_name = getattr(e, 'log_name', None)
		warnings = getattr(e, 'warnings', [])
		reference_id = getattr(e, 'reference_id', None)
		
		# Ensure status is 'failed' if we caught an exception
		return {
			"status": "failed",
			"message": str(e),
			"results": partial_results,
			"log_name": log_name,
			"reference_id": reference_id,
			"warnings": warnings
		}


class TransactionEngine:
	"""
	Orchestrates atomic execution of multi-step ERP transactions.
	
	The engine supports idempotency, placeholder resolution between steps,
	and atomic commit/rollback. Every transaction is logged in 'MES Transaction Log'.
	"""
	
	def __init__(self, payload: Dict[str, Any]):
		"""
		Initialize the engine with a structured payload.
		
		Args:
			payload (dict): The transaction specification including context, sequence, and metadata.
		"""
		self.payload = payload
		self.context = payload.get('context', {})
		self.sequence = payload.get('sequence', [])
		self.metadata = payload.get('metadata', {})
		
		# Metadata extraction - Prioritize top-level reference_id (sent by new Console)
		self.reference_id = payload.get('reference_id') or self.metadata.get('reference_id')
		self.process_name = self.metadata.get('process_name', 'Unknown Process')
		self.reference_doctype = self.metadata.get('reference_doctype')
		self.reference_name = self.reference_id or self.metadata.get('reference_name')
		
		# Inject target_system identify for conditional actions
		self.context['target_system'] = "Ops"
		
		# Internal state
		self.step_results = {}
		self.log = None
		self.impacted_keys = set() # Track (item_code, warehouse, batch_no)
		self.impacted_bundles = set() # Track Serial and Batch Bundle names
		self.impacted_clips = [] # Track Sheeting Clip Mappings created
		self.impacted_bins = [] # Track Item Bin Mappings created
		
	def execute(self) -> Dict[str, Any]:
		"""
		Execute the transaction sequence with atomic commit/rollback.
		
		Steps:
		0. Apply run_as user delegation (for offline retry attribution).
		1. Check for existing successful transactions (Idempotency).
		2. Create an 'In Progress' log.
		3. Run business logic steps with savepoints.
		4. Update log status and return results.
		
		Returns:
			dict: Execution summary with status and step results.
		"""
		# 0. User delegation: if a trusted device sent run_as, switch context
		#    so documents are attributed to the actual operator, not the service account.
		self._original_user = frappe.session.user
		self._apply_run_as()

		try:
			# 1. Idempotency Check
			existing_log = self._check_existing_transaction()
			if existing_log:
				if existing_log.status == "Success":
					return {
						"status": "success",
						"log_name": existing_log.name,
						"results": json.loads(existing_log.step_results) if existing_log.step_results else {},
						"was_idempotent": True
					}
				elif existing_log.status == "In Progress":
					frappe.throw(_("Transaction already in progress: {0}").format(existing_log.name))

			# 2. Initialize Persistent Log
			self.log = self._create_log()
			self._save_with_retry(self.log)
			frappe.db.commit() # Ensure log exists even if business logic fails
			
		except Exception as log_error:
			if not isinstance(log_error, frappe.ValidationError):
				frappe.log_error(f"Failed to initialize transaction log: {str(log_error)}")
			raise

		# 3. Business Logic Execution — MUST be outside the log-init try/except
		# so that a failed step doesn't prevent the log from being visible.
		try:
			frappe.db.savepoint('mes_transaction')
			
			for step in self.sequence:
				step_id = step.get('step_id')
				action = step.get('action')
				params = step.get('params', {})
				
				# G16: Conditional action support — skip step if condition is falsy
				condition = step.get('condition')
				if condition:
					if not self._eval_condition(condition):
						self.step_results[step_id] = {"skipped": True, "reason": f"Condition not met: {condition}"}
						frappe.log_error(
							title=f"TransactionEngine Step Skipped: {step_id}",
							message=f"Condition '{condition}' evaluated to False. Step skipped."
						)
						continue
				
				# Resolve placeholders (e.g., {{step_1.name}})
				resolved_params = self._resolve_placeholders(params)
				
				# Debug Log: Capture resolved parameters for each step
				frappe.log_error(
					title=f"TransactionEngine Step: {step_id}",
					message=frappe.as_json({
						"action": action,
						"params": resolved_params
					})
				)
				
				# Execute action and store results
				result = self._execute_action(action, resolved_params)
				self.step_results[step_id] = result
			
			frappe.db.commit()
			self._update_log_success()
			
			# Post-commit sync: Should NOT fail the entire transaction status if commit worked
			balances = []
			sync_error = None
			try:
				balances = self._fetch_impacted_balances()
			except Exception as sync_err:
				sync_error = str(sync_err)
				frappe.log_error(title="MES Post-Commit Sync Failure", message=frappe.get_traceback())

			return {
				"status": "success",
				"log_name": self.log.name,
				"reference_id": self.reference_id,
				"results": self.step_results,
				"impacted_balances": balances,
				"impacted_bundles": self._fetch_impacted_bundles(),
				"impacted_clips": self.get_impacted_clips(),
				"impacted_bins": self.get_impacted_bins(),
				"impacted_qi": self._fetch_impacted_qi(),
				"generated_barcodes": self._get_generated_barcodes(),
				"sync_error": sync_error,
				"warnings": self._get_frappe_messages(),
				"executed_as": frappe.session.user,
			}
			
		except Exception as e:
			try:
				frappe.db.rollback(save_point='mes_transaction')
			except Exception as rollback_err:
				if "1305" not in str(rollback_err):
					frappe.log_error(f"Rollback failed: {str(rollback_err)}")
			
			if self.log:
				self._update_log_failed(str(e))
			
			e.partial_results = self.step_results
			e.log_name = self.log.name if self.log else None
			e.reference_id = getattr(self, 'reference_id', None)
			e.warnings = self._get_frappe_messages()
			
			frappe.throw(str(e))

		finally:
			self._restore_user()

	def _save_with_retry(self, doc, action="save", max_retries=3):
		"""Save or insert a document with retries for TimestampMismatchError."""
		import time
		for i in range(max_retries):
			try:
				if action == "insert":
					doc.insert(ignore_permissions=True)
				elif action == "submit":
					doc.submit()
				else:
					doc.save(ignore_permissions=True)
				return doc
			except frappe.exceptions.TimestampMismatchError:
				if i == max_retries - 1:
					raise
				time.sleep(0.5)
				doc.reload()
			except Exception:
				raise

	def _get_frappe_messages(self):
		"""Retrieve and clear the Frappe message log."""
		messages = []
		try:
			from frappe.utils import strip_html
			message_log = frappe.get_message_log()
			for msg in message_log:
				if isinstance(msg, dict):
					messages.append(strip_html(msg.get("message", str(msg))))
				else:
					messages.append(strip_html(str(msg)))
			frappe.clear_messages()
		except:
			pass
		return messages
	
	def _apply_run_as(self):
		"""
		Apply user delegation for document attribution.

		When a console device submits via its API key (e.g., during offline retry),
		the session user is the service account. But the payload carries ``run_as``
		with the actual operator's email.  If that user exists on this site, we
		temporarily switch ``frappe.session.user`` so all documents created in this
		transaction are owned by the operator — not the service account.

		This is ONLY applied when:
		- The current session is NOT the run_as user (i.e., device API key was used)
		- The run_as user exists as an active User on this site
		- The request is authenticated (never from guest)
		"""
		run_as = self.context.get("run_as")

		if not run_as:
			return

		if run_as == frappe.session.user:
			# OAuth token was used — identity is already correct
			return

		if frappe.session.user == "Guest":
			# Never delegate from an unauthenticated session
			return

		# Validate the target user exists and is active
		if not frappe.db.exists("User", run_as):
			frappe.log_error(
				title="TransactionEngine run_as: user not found",
				message=f"run_as={run_as}, session_user={frappe.session.user}"
			)
			return

		user_enabled = frappe.db.get_value("User", run_as, "enabled")
		if not user_enabled:
			frappe.log_error(
				title="TransactionEngine run_as: user disabled",
				message=f"run_as={run_as}"
			)
			return

		# Switch context
		frappe.set_user(run_as)

	def _restore_user(self):
		"""Restore the original session user after transaction execution."""
		if hasattr(self, '_original_user') and self._original_user != frappe.session.user:
			frappe.set_user(self._original_user)

	def _check_existing_transaction(self):
		"""
		Check for existing transaction with same reference name and status.
		
		This prevents duplicate processing if the same request is sent multiple times.
		
		Returns:
			dict/None: Existing log entry if found.
		"""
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
		"""
		Create a new persistent 'MES Transaction Log' entry.
		
		This log is the source of truth for transaction status and history.
		
		Returns:
			Document: The created log doc.
		"""
		log_data = {
			"doctype": "MES Transaction Log",
			"process_name": self.process_name,
			"status": "In Progress",
			"payload": json.dumps(self.payload, indent=2),
			"retry_count": 0
		}
		
		# Set dynamic link reference if provided
		if self.reference_doctype and self.reference_name:
			log_data["reference_doctype"] = self.reference_doctype
			log_data["reference_name"] = self.reference_name
			
		log = frappe.get_doc(log_data)
		log.insert(ignore_permissions=True)
		return log
	
	def _resolve_placeholders(self, data: Any) -> Any:
		"""
		Recursively resolve jinja-like placeholders (e.g., {{step_1.name}}).
		
		Supports:
		- {{step_id.key}}: Result from a previous step
		- {{context.key}}: Manual context provided in payload
		- {{context}}: The entire context object
		
		Args:
			data: Any data structure containing placeholders.
			
		Returns:
			Resolved data structure with placeholders replaced by actual values.
		"""
		if isinstance(data, dict):
			return {k: self._resolve_placeholders(v) for k, v in data.items()}
		elif isinstance(data, list):
			return [self._resolve_placeholders(item) for item in data]
		elif isinstance(data, str):
			pattern = r'\{\{([^}]+)\}\}'
			matches = re.findall(pattern, data)
			
			if not matches:
				return data
				
			# Exact match: Preserve the original type (e.g., int, float, dict)
			if len(matches) == 1 and data.strip() == "{{" + matches[0] + "}}":
				return self._get_placeholder_value(matches[0])
			
			# Partial match or multiple: Convert everything to string for concatenation
			for match in matches:
				value = self._get_placeholder_value(match)
				data = data.replace("{{" + match + "}}", str(value) if value is not None else "")
			
			return data
		
		return data

	def _get_placeholder_value(self, expression: str) -> Any:
		"""
		Helper to extract value from context or step results based on dot-path.
		Supports array indexing like items[0].fieldname.
		"""
		# Regular expression to catch part_name[index]
		index_pattern = re.compile(r"^(.+)\[(\d+)\]$")
		
		parts = expression.split('.')
		root_key = parts[0]
		
		# Root resolution
		value = None
		if root_key in self.step_results:
			value = self.step_results[root_key]
		elif root_key in self.context:
			value = self.context[root_key]
		elif root_key == 'context':
			value = self.context
		else:
			# NEW: Flex search by doctype name if direct step_id match fails
			for res in self.step_results.values():
				if isinstance(res, dict) and res.get('doctype') and res['doctype'].lower().replace(" ", "_") == root_key.lower():
					value = res
					break
			
			if value is None:
				frappe.throw(_("Reference not found: {0}").format(root_key))
		
		# Path resolution (e.g., step_1.doc.items[0].name)
		for part in parts[1:]:
			if value is None:
				return None
				
			# Check for array indexing: part[0]
			match = index_pattern.match(part)
			idx = None
			if match:
				part = match.group(1)
				idx = int(match.group(2))
			
			# Get the property value
			if isinstance(value, dict):
				value = value.get(part)
			else:
				value = getattr(value, part, None)
				
			# If we have an index, extract from list
			if idx is not None and isinstance(value, list):
				if idx < len(value):
					value = value[idx]
				else:
					value = None
					
		return value
	
	def _eval_condition(self, condition: str) -> bool:
		"""
		Safely evaluate a condition expression against the current context + step results.
		
		Supported patterns:
		  - Simple equality:  status == 'Accepted'
		  - Truthy check:     no_enough_aging
		  - Boolean OR:       no_enough_hardness OR no_enough_sg
		
		The evaluation context includes:
		  - All keys from self.context (e.g., status, operator_id)
		  - All step_id keys from self.step_results
		
		Returns True if condition passes, False if it does not.
		Fails SAFE: returns True on evaluation error (step will execute).
		"""
		try:
			# Build a flat evaluation namespace from context + step results
			eval_ctx = {}
			eval_ctx.update(self.context)
			for k, v in self.step_results.items():
				if isinstance(v, dict):
					# Expose step result fields directly AND as step_id.field
					for field, val in v.items():
						eval_ctx[field] = val
				eval_ctx[k] = v
			
			# Replace OR/AND with Python operators for eval
			py_condition = condition.replace(" OR ", " or ").replace(" AND ", " and ")
			
			# Restrict builtins for safety
			result = eval(py_condition, {"__builtins__": {}}, eval_ctx)  # noqa: S307
			return bool(result)
		except Exception as e:
			# Fail safe: if we can't evaluate, allow the step to run
			frappe.log_error(
				title="TransactionEngine _eval_condition failed",
				message=f"condition='{condition}' error={str(e)} — defaulting to True (step will execute)"
			)
			return True

	def _execute_action(self, action: str, params: Dict[str, Any]) -> Any:
		"""
		Dispatches the requested action to the appropriate handler.
		
		Args:
			action (str): The name of the action (e.g., 'create_doc').
			params (dict): Parameters for the action.
			
		Returns:
			Any: The result of the action handler.
		"""
		handlers = {
			"create_doc": self._create_doc,
			"create_bulk_clip_mappings": self._create_bulk_clip_mappings,
			"submit_doc": self._submit_doc,
			"update_doc": self._update_doc,
			"cancel_doc": self._cancel_doc,
			"make_mapped_doc": self._make_mapped_doc,
			"get_doc": self._get_doc,
			"call_method": self._call_method,
			"set_value": self._set_value,
			"create_bulk_clip_mappings": self._create_bulk_clip_mappings
		}
		
		handler = handlers.get(action)
		if not handler:
			frappe.throw(_("Unknown action: {0}").format(action))
			
		return handler(params)

	def _create_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""
		Create a new ERPNext document.
		
		Special Params:
		- __submit (bool): If True, submit the doc after creation.
		- __set_missing_values (bool): If True, call doc.set_missing_values().
		- __run_methods (list): List of methods to run before/after insert.
		- __attachments (list): List of file URLs to attach to the document.
		"""
		submit = params.pop('__submit', False)
		attachments = params.pop('__attachments', [])
		docstatus_in_params = params.pop('docstatus', 0)
		if docstatus_in_params == 1:
			submit = True
			
		set_missing = params.pop('__set_missing_values', False)
		run_methods = params.pop('__run_methods', [])
		
		# CRITICAL: Resolve batch identifiers BEFORE frappe.get_doc() which will
		# wipe any batch_no that doesn't match an existing Batch primary key.
		if params.get('doctype') == 'Stock Entry':
			self._resolve_batch_identifiers(params)
		
		doc = frappe.get_doc(params)
		
		# Compatibility: v15 requires docstatus 0 for initial insert
		doc.docstatus = 0
		
		# RESILIENCE: Fix field mapping for Work Order referenceid
		if doc.doctype == "Work Order":
			ref_id = (
				doc.get("referenceid") or 
				doc.get("reference_id") or 
				self.context.get("reference_id") or 
				self.context.get("metadata", {}).get("reference_id") or
				self.context.get("metadata", {}).get("referenceid") or
				self.context.get("payload", {}).get("reference_id") or
				self.context.get("payload", {}).get("work_order_data", {}).get("referenceid")
			)
			if ref_id:
				doc.referenceid = ref_id
				
			# Diagnostic Log to trace why mapping might fail
			frappe.log_error(
				title="Work Order Mapping Diagnostic",
				message=frappe.as_json({
					"provided_params": params,
					"context_ref": self.context.get("reference_id"),
					"resolved_ref": ref_id,
					"doc_ref": doc.referenceid
				})
			)
		for d in doc.get_all_children():
			d.docstatus = 0

		# RESILIENCE: Quality Inspection — auto-enrich from context, following legacy pattern
		# Reference: shree_polymer_custom_app/doctype/compound_inspection/compound_inspection.py
		# create_quality_inspection_entry() shows the required field structure.
		if doc.doctype == "Quality Inspection":
			qi_data = self.context.get("quality_inspection_data") or {}
			ci_data = self.context.get("compound_inspection_data") or {}

			# inspected_by — resolved from context (DocField default 'user' was a bad literal)
			if not doc.get("inspected_by"):
				doc.inspected_by = (
					self.context.get("inspected_by")
					or self.context.get("run_as")
					or frappe.session.user
				)

			# reference_type + reference_name — legacy always links QI to the Stock Entry
			# Priority 1: Find the original manufacturing SE where this batch was produced
			if not doc.get("reference_type"):
				stock_entry_name = None
				
				# Try resolving barcode from context first (best chance of finding the Manufacture SE)
				# The scan_compound field in compound_inspection_data holds the SPP barcode (C_26C07X1)
				search_barcode = (
					doc.get("spp_batch_number") 
					or ci_data.get("scan_compound") 
					or doc.get("batch_no")
				)

				if search_barcode:
					from shree_polymer_ops.sync_api import get_batch_for_barcode
					batch_info = get_batch_for_barcode(search_barcode, doc.item_code)
					if batch_info and batch_info.get("stock_entry"):
						stock_entry_name = batch_info["stock_entry"]
				
				# Priority 2: Fallback to any Stock Entry created in previous steps of THIS transaction
				if not stock_entry_name:
					for step_result in self.step_results.values():
						if isinstance(step_result, dict) and step_result.get("doctype") == "Stock Entry":
							stock_entry_name = step_result.get("name")
							break

				if stock_entry_name:
					doc.reference_type = "Stock Entry"
					doc.reference_name = stock_entry_name

			# quality_inspection_template — fetch from Item master (same as legacy)
			if not doc.get("quality_inspection_template") and doc.get("item_code"):
				template = frappe.db.get_value(
					"Item", doc.item_code, "quality_inspection_template"
				)
				if template:
					doc.quality_inspection_template = template

			# batch_no, status, spp_batch_number
			if not doc.get("batch_no"):
				doc.batch_no = (
					qi_data.get("batch_no")
					or ci_data.get("batch_no")
					or self.context.get("batch_no")
				)
			if not doc.get("status") and qi_data.get("status"):
				doc.status = qi_data["status"]
			if not doc.get("spp_batch_number"):
				doc.spp_batch_number = (
					ci_data.get("batch_no")
					or qi_data.get("batch_no")
					or self.context.get("batch_no")
				)

			# Retest Reason & Additional Remarks mapping
			remarks_val = qi_data.get("custom_additional_remarks") or ci_data.get("remarks")
			if not doc.get("retest_reason"):
				doc.retest_reason = qi_data.get("retest_reason") or ci_data.get("retest_reason")
			
			if not doc.get("custom_additional_remarks"):
				doc.custom_additional_remarks = remarks_val
			
			if not doc.get("remarks"):
				doc.remarks = remarks_val

			# Auto-populate readings (only if not already set in params)
			# IMPORTANT: If the console template resolver failed to expand the
			# {{quality_inspection_data.readings}} token, it arrives as a literal
			# string. Detect that and discard it so we fall back to context data.
			current_readings = doc.get("readings")
			if isinstance(current_readings, str) and "{{" in current_readings:
				# Unresolved template token — clear it
				doc.set("readings", [])
				current_readings = []

			if not current_readings and qi_data.get("readings"):
				for rdg in qi_data["readings"]:
					r1 = str(rdg["reading_1"]) if rdg.get("reading_1") is not None else None
					mn = rdg.get("min_value")
					mx = rdg.get("max_value")
					# `value` is a mandatory field on QI Reading — set as "min-max" range string
					# (same pattern as legacy compound_inspection.create_quality_inspection_entry)
					range_str = f"{mn or 0}-{mx or 0}"
					doc.append("readings", {
						"specification": rdg.get("specification"),
						"numeric":       rdg.get("numeric", 1),
						"min_value":     mn,
						"max_value":     mx,
						"value":         range_str,  # mandatory field
						"reading_1":     r1,          # numeric path
						"reading_value": r1,          # non-numeric path (safety)
						"status":        rdg.get("status", "Accepted"),
					})

			# Ensure mandatory `value` field is set on ALL reading rows
			# AND ensure numeric values are strings to avoid AttributeError: 'int' has no attribute 'strip'
			# Covers both direct-from-params path and enrichment fallback.
			for row in doc.get("readings") or []:
				if not row.get("value"):
					mn = row.get("min_value") or 0
					mx = row.get("max_value") or 0
					row.value = f"{mn}-{mx}"
				
				# ERPNext v15 .validate() calls .strip() on reading_value/reading_1.
				# Console placeholder resolution might turn them into ints. Cast to string.
				if row.get("reading_1") is not None:
					row.reading_1 = str(row.reading_1)
				if row.get("reading_value") is not None:
					row.reading_value = str(row.reading_value)

		# Specialized logic for Stock Entry (Batch mapping, etc.)
		if doc.doctype == "Stock Entry":
			self._process_stock_entry_pre_save(doc)
			# Specialized Log for Stock Entry structure before save
			frappe.log_error(
				title="TransactionEngine Stock Entry Data",
				message=frappe.as_json({
					"doc_name": doc.name,
					"items": [d.as_dict() for d in doc.items]
				})
			)
		
		# SHEETING: Pre-submission for Sheeting Stock Entry
		if doc.doctype == "Stock Entry" and doc.get("is_sheeting"):
			self._handle_sheeting_pre_save(doc)

		if set_missing:
			if doc.doctype == "Stock Entry":
				self._fix_missing_stock_entry_fields(doc)
			doc.set_missing_values()
			
		# ERPNext v15 SABB Cleanup
		self._clear_legacy_stock_fields(doc)
		self._save_with_retry(doc, action="insert")
		
		# Handle Attachments
		if attachments:
			self._attach_files_to_doc(doc, attachments)
			
		# Pre-submission methods
		for method in run_methods:
			if isinstance(method, str):
				doc.run_method(method)
			elif isinstance(method, dict):
				doc.run_method(method.get('method'), **method.get('args', {}))
		
		if run_methods:
			self._save_with_retry(doc, action="save")
			
		# Track impacted keys from the final document after insert
		self._track_impacted_keys(doc)

		if submit:
			# ERPNext v15: Ensure bundles are clean before submission
			self._clear_legacy_stock_fields(doc)
			self._save_with_retry(doc, action="submit")
			
			# Re-track after submit to catch any batch numbers generated during submission
			self._track_impacted_keys(doc)
			
			# SHEETING: Post-submission for Sheeting Stock Entry
			if doc.doctype == "Stock Entry" and doc.get("is_sheeting"):
				self._handle_sheeting_post_submit(doc)
			
		return doc.as_dict()

	def capture_impact(self, doc):
		"""
		Manually trigger impact capture for a document not created via execute().
		Used by standalone whitelisted methods to gather data for console sync.
		"""
		if not doc:
			return
			
		# 1. Track Stock Impact
		self._track_impacted_keys(doc)
		
		# 2. Track Mapping Impact (Clips & Bins)
		# Look for any mapping created or modified during this transaction that matches
		# items and batches in this document.
		batches = []
		for item in doc.items:
			if item.get("batch_no"):
				batches.append(item.batch_no)
			if item.get("spp_batch_number"):
				batches.append(item.spp_batch_number)
				
		if batches:
			# Clip Mappings
			clips = frappe.get_all("Item Clip Mapping", 
				filters={"spp_batch_number": ["in", batches], "modified": [">=", doc.creation]},
				fields=["*"]
			)
			for c in clips:
				if not any(dc["name"] == c.name for dc in self.impacted_clips):
					self.impacted_clips.append(c)
					
			# Bin Mappings
			bins = frappe.get_all("Item Bin Mapping", 
				filters={"spp_batch_number": ["in", batches], "modified": [">=", doc.creation]},
				fields=["*"]
			)
			for b in bins:
				if not any(db["name"] == b.name for db in self.impacted_bins):
					self.impacted_bins.append(b)

	def get_impacted_balances(self):
		"""Public wrapper for balance retrieval."""
		return self._fetch_impacted_balances()

	def get_impacted_clips(self):
		"""Return all captured clip mappings."""
		return self.impacted_clips

	def get_impacted_bins(self):
		"""Return all captured bin mappings."""
		return self.impacted_bins

	def _attach_files_to_doc(self, doc, file_urls):
		"""
		Attach external file URLs to a recently created document.
		Useful for linking shop-floor photos/PDFs uploaded via Console.
		"""
		if not file_urls:
			return
			
		if isinstance(file_urls, str):
			file_urls = [file_urls]
			
		for url_or_data in file_urls:
			if not url_or_data: continue
			
			file_url = None
			file_name = None
			base64_content = None
			
			if isinstance(url_or_data, dict):
				file_name = url_or_data.get("file_name")
				base64_content = url_or_data.get("content")
			else:
				file_url = url_or_data
				file_name = url_or_data.split('/')[-1]
			
			# Check if already attached
			if file_url and frappe.db.exists("File", {"file_url": file_url, "attached_to_name": doc.name}):
				continue
				
			try:
				if base64_content:
					import base64
					from frappe.utils.file_manager import save_file
					# Use standard Frappe utility to save file from content
					save_file(file_name, base64.b64decode(base64_content), doc.doctype, doc.name, is_private=0)
				else:
					file_doc = frappe.get_doc({
						"doctype": "File",
						"file_url": file_url,
						"file_name": file_name,
						"attached_to_doctype": doc.doctype,
						"attached_to_name": doc.name,
						"is_private": 0
					})
					file_doc.insert(ignore_permissions=True)
			except Exception as e:
				frappe.log_error(title="TransactionEngine Attachment Failure", message=f"Failed to attach {file_name} to {doc.doctype} {doc.name}: {str(e)}\n{frappe.get_traceback()}")

	def _track_impacted_keys(self, doc):
		"""Extract item/warehouse/batch keys from any stock-affecting child table."""
		# Reload to capture generated fields (like batch_no or bundles) after submit/save
		if doc.name:
			doc.reload()
			
		# Tables to check for stock impact
		child_tables = ["items", "required_items", "packed_items", "supplied_items"]
		
		for table_name in child_tables:
			if not hasattr(doc, table_name):
				continue
				
			for item in doc.get(table_name):
				item_code = item.get("item_code")
				
				# v15 Compatibility: Extract ALL batches from bundle if it exists
				batches = set()
				if item.get("batch_no"):
					batches.add(item.batch_no)
				
				if item.get("serial_and_batch_bundle"):
					self.impacted_bundles.add(item.serial_and_batch_bundle)
					bundle_batches = frappe.get_all("Serial and Batch Entry", 
						filters={"parent": item.serial_and_batch_bundle}, 
						pluck="batch_no"
					)
					for b in bundle_batches:
						if b: batches.add(b)
				
				# EXTRA TRACKING: Search for any bundles created for THIS document (voucher_no)
				# This catches bundles created during submit/before doc was reloaded
				if doc.name:
					untracked_bundles = frappe.get_all("Serial and Batch Bundle",
						filters={"voucher_no": doc.name, "item_code": item_code},
						pluck="name"
					)
					for b_name in untracked_bundles:
						if b_name not in self.impacted_bundles:
							self.impacted_bundles.add(b_name)
							b_batches = frappe.get_all("Serial and Batch Entry", 
								filters={"parent": b_name}, 
								pluck="batch_no"
							)
							for b in b_batches:
								if b: batches.add(b)
				
				# If still no batch, add None to represent the "No Batch"/Sum balance
				if not batches:
					batches.add(None)
				
				# Gather all possible warehouse fields from both child row and parent doc
				warehouses = set()
				for f in [
					"warehouse", "s_warehouse", "t_warehouse", "wip_warehouse", 
					"fg_warehouse", "source_warehouse", "target_warehouse"
				]:
					# Row level takes precedence, Fallback to parent
					val = item.get(f) or doc.get(f)
					if val and isinstance(val, str):
						warehouses.add(val)
				
				for wh in warehouses:
					for batch in batches:
						if item_code and wh:
							self.impacted_keys.add((item_code, wh, batch))

	def _process_stock_entry_pre_save(self, doc):
		"""
		Apply project-specific batch mapping and identification for Stock Entry.
		
		For Consumed items (RM):
		- If the provided batch_no is invalid for the item, tries to resolve the 
		  correct ERPNext batch name using the mix_barcode or spp_batch_number.
		- This is critical for Master Batches which obtain a new unique batch 
		  name during their own production that differs from their mix barcode.
		
		For Produced items (FG):
		- If item_group is Compound, generate a unique mix_barcode
		- This barcode is used for Compound Inspection scanning
		"""
		try:
			for item in doc.items:
				# Identify if produced or consumed
				is_produced = bool(item.get("t_warehouse") and not item.get("s_warehouse"))
				is_consumed = bool(item.get("s_warehouse")) # True for both 'Material Issue' and 'Material Transfer'
				
				if is_produced:
					# Produced items: Check if we need to generate mix_barcode for Compounds
					item_group = frappe.db.get_value("Item", item.item_code, "item_group")
					
					if item_group == "Compound":
						if item.get("mix_barcode"):
							# Console-provided barcode — use it directly (no auto-generation)
							item.spp_batch_number = item.mix_barcode
						else:
							# Fallback: Ops generates the barcode
							generated_barcode = self._generate_mix_barcode(item.item_code)
							item.mix_barcode = generated_barcode
							item.spp_batch_number = generated_barcode
							frappe.publish_realtime(
								event="mix_barcode_generated",
								message={"item": item.item_code, "barcode": generated_barcode},
								after_commit=True
							)

					# Produced items MUST have self-generated batches in step 3. 
					# We clear them to avoid v15 SABB conflicts.
					item.batch_no = None
					item.use_serial_batch_fields = 0
				
				if is_consumed:
					# RM items: Validate and resolve batch
					barcode = item.get("mix_barcode") or item.get("spp_batch_number")
					current_batch = item.get("batch_no")
					
					# 1. If batch_no is missing or invalid for this item_code, resolve it
					if not self._is_valid_batch(item.item_code, current_batch):
						resolved = self._resolve_batch_from_barcode(item.item_code, barcode)
						if resolved:
							item.batch_no = resolved
						elif self._is_valid_batch(item.item_code, barcode):
							item.batch_no = barcode
						else:
							# No valid batch identifier found. 
							# We clear it to let ERPNext fail with a clear msg if mandatory,
							# or try to pick one automatically during set_missing_values.
							item.batch_no = None
							
					if item.get("batch_no"):
						item.use_serial_batch_fields = 1
		except Exception as e:
			frappe.log_error(title="TransactionEngine Stock Entry Pre-Save Error", message=str(e))

	def _handle_sheeting_pre_save(self, doc):
		"""
		Specialized logic for Sheeting transactions.
		1. Validates selected clips are released.
		2. Identifies the primary source batch (ignoring cut bits).
		3. Generates the next batch serial suffix (e.g., -1, -2).
		4. Aggregates quantity from all consumed items.
		"""
		# 1. Validate Clips
		clips = doc.get("sheeting_clip")
		if not clips:
			frappe.throw(_("At least one Sheeting Clip is required for the Sheeting Process."))
		
		for clip in clips:
			occupied = frappe.db.get_value("Item Clip Mapping", 
				{"sheeting_clip": clip.sheeting_clip, "is_retired": 0}, "name")
			if occupied:
				frappe.throw(_("Sheeting Clip {0} is currently occupied by another batch.").format(clip.sheeting_clip))

		# 2. Identify Source Batch and Total Consumption
		# Cut bit items are identified by warehouse name or CB_ spp_batch_number prefix.
		# No SPP Settings dependency — warehouse name is the stable identifier.
		CUTBIT_WH = "Cutbit - SPP"

		source_batch = None
		source_item = None
		total_consumed_qty = 0

		for item in doc.items:
			s_wh = item.get("s_warehouse")
			t_wh = item.get("t_warehouse")

			# Case A: Consumed Item (Source)
			if s_wh and not t_wh:
				total_consumed_qty += flt(item.qty)

				# Identify PRIMARY batch — skip cut bit items (from Cutbit WH or CB_ barcode)
				is_cut_bit = (s_wh == CUTBIT_WH) or \
					(item.get("spp_batch_number") or "").upper().startswith("CB_")
				if not is_cut_bit and not source_batch:
					actual_source_batch = item.get("batch_no")
					source_batch = item.get("spp_batch_number") or actual_source_batch
					source_item = item.get("item_code")
					
					# BATCH NAMING FIX: Resolve ERPNext internal batch to Mix Barcode if needed
					if source_batch and source_batch.startswith("C_") and "/" in source_batch:
						barcode_ref = frappe.db.get_value("Stock Entry Detail", {"batch_no": source_batch}, "mix_barcode")
						if barcode_ref:
							source_batch = barcode_ref
					
					if source_batch and source_item:
						self._ensure_batch_exists(source_item, source_batch)
		
		if not source_batch:
			# Diagnostic logging
			items_state = [{"idx": it.idx, "item": it.item_code, "s_wh": it.s_warehouse, "t_wh": it.t_warehouse} for it in doc.items]
			frappe.log_error(title="Sheeting Source Identification Failure", message=frappe.as_json({"items": items_state}))
			frappe.throw(_("No primary source compound batch found in the stock entry items."))

		# 3. Generate Suffix and Target Batch ID
		suffix = self._generate_sheeting_serial(source_item, source_batch, clips)
		target_batch_id = f"{source_batch}-{suffix}"

		# 4. Assign to Produced Item
		produced_item_found = False
		for item in doc.items:
			if item.t_warehouse and not item.s_warehouse:
				item.spp_batch_number = target_batch_id
				item.qty = total_consumed_qty
				item.transfer_qty = total_consumed_qty
				# LEGACY ALIGNMENT: mix_barcode must be [ItemCode]_[MixID]
				item.mix_barcode = f"{item.item_code}_{source_batch}"
				
				# Ensure Batch record exists in ERPNext for validation
				if not frappe.db.exists("Batch", {"batch_id": item.spp_batch_number, "item": item.item_code}):
					batch = frappe.get_doc({
						"doctype": "Batch",
						"batch_id": item.spp_batch_number,
						"item": item.item_code
					})
					batch.insert(ignore_permissions=True)
				produced_item_found = True
		
		if not produced_item_found:
			frappe.throw(_("No produced item row found in the sheeting stock entry."))


	def _create_bulk_clip_mappings(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""
		Creates multiple Item Clip Mapping records in one step.
		Expected params:
		- clips: List of clip dicts (sheeting_clip, qty)
		- compound: Item Code
		- spp_batch_number: Batch ID
		"""
		clips = params.get("clips") or []
		compound = params.get("compound")
		spp_batch_number = params.get("spp_batch_number")
		
		# Validation
		if not compound or not spp_batch_number:
			frappe.throw(_("Compound and SPP Batch Number are required for clip mapping."))
			
		created_names = []
		for clip_data in clips:
			clip_name = clip_data.get("sheeting_clip")
			qty = clip_data.get("qty")
			
			if not clip_name: continue
			
			# Check for existing active mapping
			existing = frappe.db.get_value("Item Clip Mapping", 
				{"sheeting_clip": clip_name, "is_retired": 0}, 
				["name", "spp_batch_number"], as_dict=True)
				
			if existing:
				# If it's already mapped to THIS batch, skip
				if existing.spp_batch_number == spp_batch_number:
					created_names.append(existing.name)
					continue
				else:
					frappe.throw(_("Clip {0} is already active for batch {1}").format(clip_name, existing.spp_batch_number))
			
			mapping = frappe.get_doc({
				"doctype": "Item Clip Mapping",
				"compound": compound,
				"sheeting_clip": clip_name,
				"spp_batch_number": spp_batch_number,
				"qty": qty,
				"is_retired": 0
			})
			mapping.insert(ignore_permissions=True)
			created_names.append(mapping.name)
			self.impacted_clips.append(mapping.as_dict())
			
		return {"status": "Success", "mappings": created_names}

	def _handle_sheeting_post_submit(self, doc):
		"""
		Post-submit logic for Sheeting.
		Creates the Item Clip Mapping records to lock the clips.
		"""
		# Get the produced batch ID
		target_batch_id = None
		target_item = None
		total_qty = 0
		for item in doc.items:
			if item.t_warehouse and not item.s_warehouse:
				target_batch_id = item.spp_batch_number
				target_item = item.item_code
				total_qty = item.qty
				break
		
		if not target_batch_id:
			return # Should not happen given pre-save checks
			
		# Create Mappings
		for clip in doc.get("sheeting_clip"):
			mapping = frappe.get_doc({
				"doctype": "Item Clip Mapping",
				"compound": target_item,
				"sheeting_clip": clip.sheeting_clip,
				"is_retired": 0,
				"spp_batch_number": target_batch_id,
				"qty": total_qty
			})
			mapping.insert(ignore_permissions=True)
			self.impacted_clips.append(mapping.as_dict())

	def _generate_sheeting_serial(self, item_code, batch_no, clips=None):
		"""
		Helper to fetch and increment the serial suffix for a batch.
		Returns the integer serial number (1, 2, ...).
		"""
		# Get latest serial
		current_serial = frappe.db.sql("""
			SELECT MAX(serial_no) 
			FROM `tabWarming Batch Serial No` 
			WHERE spp_batch_number = %s
		""", (batch_no,))[0][0] or 0
		
		new_serial = current_serial + 1
		
		# Create/Update Serial record
		serial_doc = frappe.get_doc({
			"doctype": "Warming Batch Serial No",
			"posting_date": frappe.utils.nowdate(),
			"compound": item_code,
			"spp_batch_number": batch_no,
			"serial_no": new_serial
		})
		
		if clips:
			for clip in clips:
				serial_doc.append("sheeting_clips", {
					"sheeting_clip": clip.sheeting_clip
				})
		
		serial_doc.insert(ignore_permissions=True)
		
		return new_serial

	def _is_valid_batch(self, item_code: str, batch_no: str) -> bool:
		"""Check if a batch exists and belongs to the specified item."""
		if not batch_no:
			return False
		return frappe.db.exists("Batch", {"name": batch_no, "item": item_code})

	def _resolve_batch_from_barcode(self, item_code: str, barcode: str) -> str:
		"""
		Find the latest ERPNext batch name for an item based on its custom barcode.
		Searches previous successful 'Manufacture' Stock Entries.
		"""
		if not barcode:
			return None
			
		return frappe.db.get_value(
			"Stock Entry Detail",
			{
				"item_code": item_code,
				"mix_barcode": barcode,
				"is_finished_item": 1,
				"docstatus": 1
			},
			"batch_no",
			order_by="creation desc"
		)

	def _generate_mix_barcode(self, item_code: str) -> str:
		"""
		Generate a unique mix barcode for compound items.
		Format: C_YYMMDDXXX (e.g., C_260225001)
		Or legacy format: C_YYMMDXNNN (e.g., C_26B17X14)
		
		This is used when a compound is produced - the generated barcode
		becomes the identifier for the next Compound Inspection step.
		"""
		from datetime import datetime
		from frappe.utils import cint
		
		today = datetime.now()
		year_short = today.strftime("%y")  # 26
		month_letter = chr(ord('A') + today.month - 1)  # A=Jan, B=Feb...
		day = today.strftime("%d")  # 25
		
		# Get sequence number for today
		seq_key = f"mix_barcode_{today.strftime('%Y%m%d')}"
		seq = frappe.cache().get_value(seq_key) or 0
		seq += 1
		frappe.cache().set_value(seq_key, seq)
		
		# Generate两种格式
		# Format 1: C_YYMMDDNNN (new)
		new_format = f"C_{year_short}{today.strftime('%m%d')}{seq:03d}"
		
		# Format 2: C_YYMMDXNNN (legacy compatible)  
		# Month: A=Jan, B=Feb... so 1=A, 2=B...
		legacy_format = f"C_{year_short}{month_letter}{day}X{seq:03d}"
		
		# Check if item is Compound type
		item_group = frappe.db.get_value("Item", item_code, "item_group")
		
		if item_group == "Compound":
			# Return legacy format for Compounds (to match legacy inspection scanning)
			return legacy_format
		
		return new_format

	def _fix_missing_stock_entry_fields(self, doc):
		"""
		Ensure mandatory UOM/Conversion fields are set for Stock Entry items.
		"""
		# Default missing stock entry details based on Work Order
		if doc.work_order and not doc.bom_no:
			doc.bom_no = frappe.db.get_value("Work Order", doc.work_order, "bom_no")
			if doc.bom_no:
				doc.from_bom = 1
				doc.use_multi_level_bom = 1
		for item in doc.items:
			if not item.uom or not item.stock_uom:
				val = frappe.db.get_value("Item", item.item_code, "stock_uom")
				if val:
					item.uom = item.uom or val
					item.stock_uom = item.stock_uom or val
			if not item.conversion_factor:
				item.conversion_factor = 1.0

	def _clear_legacy_stock_fields(self, doc):
		"""Helper to clear batch_no/serial_no if SABB is already linked.

		ERPNext v15: providing both batch_no and serial_and_batch_bundle triggers
		"SABB already created" ValidationError.  We must clear batch_no at both
		the in-memory level AND the DB level before submit().

		Covers three cases:
		1. item.serial_and_batch_bundle is already set in-memory (post-reload).
		2. A SABB exists in DB for this item row (not yet reloaded into memory).
		3. Produced items (t_warehouse only) must never have a pre-assigned batch_no.
		"""
		if doc.doctype in ["Stock Entry", "Purchase Receipt", "Delivery Note"]:
			for item in doc.items:
				needs_clear = False

				# 1. In-memory: bundle already linked
				if item.get("serial_and_batch_bundle"):
					needs_clear = True

				# 2. DB lookup: bundle was created during insert but not yet in memory
				#    This is the common case for Material Transfer rows on v15 sites.
				if not needs_clear and item.name and item.get("batch_no"):
					sabb_exists = frappe.db.exists(
						"Serial and Batch Bundle",
						{"voucher_no": doc.name, "item_code": item.item_code}
					)
					if sabb_exists:
						needs_clear = True

				# 3. Produced items must never carry a pre-assigned batch_no
				if item.get("t_warehouse") and not item.get("s_warehouse"):
					needs_clear = True

				if needs_clear:
					item.batch_no = None
					item.serial_no = None
					item.use_serial_batch_fields = 0

					# Persist to DB immediately so subsequent submit() reads clean rows
					if item.name:
						frappe.db.set_value(
							"Stock Entry Detail", item.name,
							{
								"batch_no": None,
								"serial_no": None,
								"use_serial_batch_fields": 0
							},
							update_modified=False
						)
	
	def _submit_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Submit an existing document."""
		doc = frappe.get_doc(params.get('doctype'), params.get('name'))
		doc.submit()
		self._track_impacted_keys(doc)
		return doc.as_dict()
	
	def _update_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Update an existing document and optionally submit it."""
		doc = frappe.get_doc(params.get('doctype'), params.get('name'))
		
		attachments = params.pop('__attachments', [])
		
		# Filter out special parameters
		values = {k: v for k, v in params.get('values', {}).items() if not k.startswith('__')}
		doc.update(values)
		
		# Handle custom method execution
		run_methods = params.get('__run_methods', [])
		for m_info in run_methods:
			if isinstance(m_info, str):
				doc.run_method(m_info)
			elif isinstance(m_info, dict):
				doc.run_method(m_info.get('method'), **m_info.get('args', {}))
		
		self._save_with_retry(doc, action="save")
		if params.get('__submit'):
			self._save_with_retry(doc, action="submit")
			
		# Handle Attachments
		if attachments:
			self._attach_files_to_doc(doc, attachments)
		
		self._track_impacted_keys(doc)
		return doc.as_dict()

	def _set_value(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Set value directly in database for speed."""
		doctype, name = params.get('doctype'), params.get('name')
		frappe.db.set_value(doctype, name, params.get('values', {}))
		return frappe.get_doc(doctype, name).as_dict()

	def _create_bulk_clip_mappings(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""
		Create Item Clip Mapping records for each tagged sheeting clip.
		Uses direct SQL to bypass 'Module import failed' errors if DocType files are missing.
		"""
		clips = params.get("clips") or []
		compound = params.get("compound")
		spp_batch_number = params.get("spp_batch_number")

		if not clips:
			frappe.log_error(title="create_bulk_clip_mappings", message="No clips provided — skipping.")
			return {"created": 0}

		# Ensure table exists
		try:
			if not frappe.db.table_exists("Item Clip Mapping"):
				frappe.db.sql("""
					CREATE TABLE IF NOT EXISTS `tabItem Clip Mapping` (
						name VARCHAR(255) PRIMARY KEY,
						creation DATETIME(6),
						modified DATETIME(6),
						modified_by VARCHAR(255),
						owner VARCHAR(255),
						docstatus INT(1) DEFAULT 0,
						idx INT(8) DEFAULT 0,
						compound VARCHAR(255),
						sheeting_clip VARCHAR(255),
						is_retired INT(1) DEFAULT 0,
						spp_batch_number VARCHAR(255),
						qty DECIMAL(21, 9) DEFAULT 0
					) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
				""")
				
				frappe.db.commit()
		except Exception as e:
			frappe.log_error("Failed to ensure Item Clip Mapping table exists", str(e))

		created = 0
		for clip in clips:
			clip_name = clip.get("sheeting_clip") or clip.get("clip_no") or clip.get("name")
			if not clip_name:
				continue
			
			qty = clip.get("qty") or 0
			try:
				# Direct SQL insert to bypass module checks
				current_time = now()
				name = frappe.generate_hash(length=10)
				
				frappe.db.sql("""
					INSERT INTO `tabItem Clip Mapping` 
					(name, creation, modified, modified_by, owner, docstatus, idx, compound, sheeting_clip, is_retired, spp_batch_number, qty)
					VALUES (%s, %s, %s, %s, %s, 0, 0, %s, %s, 0, %s, %s)
				""", (name, current_time, current_time, frappe.session.user, frappe.session.user, compound, clip_name, spp_batch_number, qty))
				
				created += 1
			except Exception as e:
				frappe.log_error(
					title=f"Clip Mapping (SQL) Failed: {clip_name}",
					message=str(e)
				)

		
			frappe.db.commit()
		return {"created": created, "total": len(clips)}


	def _cancel_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Cancel a submitted document."""
		doc = frappe.get_doc(params.get('doctype'), params.get('name'))
		self._track_impacted_keys(doc)
		doc.cancel()
		self._track_impacted_keys(doc) # Re-track after cancellation
		return doc.as_dict()

	def _fetch_impacted_balances(self) -> List[Dict[str, Any]]:
		"""Fetch current stock levels for all impacted item/warehouse/batch keys."""
		balances = []
		if not self.impacted_keys:
			return balances
		
		# Processing impacted keys to fetch latest balances and metadata
			
		for item_code, warehouse, batch_no in self.impacted_keys:
			# Get latest qty from Bin or Stock Ledger
			if batch_no:
				# v15 Compatibility: Use a query that handles both direct batch_no and bundle-based batches
				# We sum from Serial and Batch Entry (SBE) but must respect the sign of the parent Stock Ledger Entry (SLE)
				qty = frappe.db.sql("""
					SELECT SUM(sbe.qty)
					FROM `tabStock Ledger Entry` sle
					LEFT JOIN `tabSerial and Batch Bundle` sbb ON sle.serial_and_batch_bundle = sbb.name
					INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sbb.name
					WHERE sle.item_code = %s 
					  AND sle.warehouse = %s 
					  AND sbe.batch_no = %s 
					  AND sle.is_cancelled = 0
				""", (item_code, warehouse, batch_no))[0][0] or 0
				
				# Fallback for legacy records or records with direct batch_no (primarily for non-v15 or special transitions)
				if not qty:
					qty = frappe.db.get_value("Stock Ledger Entry", 
						{"item_code": item_code, "warehouse": warehouse, "batch_no": batch_no, "is_cancelled": 0},
						"SUM(actual_qty)"
					) or 0
			else:
				# Use Bin for general warehouse balance (or sum of all batches)
				qty = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty") or 0
				
			# Fetch metadata with field existence checks
			item_meta = frappe.get_meta("Item")
			item_fields = ["item_name", "item_group", "stock_uom", "has_batch_no", "shelf_life_in_days"]
			# Possible barcode fields on Item
			item_barcode_field = next((f for f in ["barcode", "mixed_barcode", "mix_barcode", "custom_barcode"] if item_meta.has_field(f)), None)
			if item_barcode_field: item_fields.append(item_barcode_field)
			# Possible spp fields on Item
			item_spp_field = next((f for f in ["spp_batch_no", "spp_batch_number", "custom_spp_batch_no", "custom_sppref"] if item_meta.has_field(f)), None)
			if item_spp_field: item_fields.append(item_spp_field)
			
			item_info = frappe.db.get_value("Item", item_code, item_fields, as_dict=True)
			
			barcode = item_info.get(item_barcode_field) if item_info and item_barcode_field else None
			spp_batch_no = item_info.get(item_spp_field) if item_info and item_spp_field else None
			
			if batch_no:
				# Try fetching from Batch master
				batch_meta = frappe.get_meta("Batch")
				batch_fields = ["expiry_date", "manufacturing_date"]
				batch_barcode_field = next((f for f in ["barcode", "barcode_text", "mixed_barcode", "mix_barcode"] if batch_meta.has_field(f)), None)
				if batch_barcode_field: batch_fields.append(batch_barcode_field)
				batch_spp_field = next((f for f in ["spp_batch_no", "spp_batch_number", "custom_spp_batch_no"] if batch_meta.has_field(f)), None)
				if batch_spp_field: batch_fields.append(batch_spp_field)
				
				batch_data = frappe.db.get_value("Batch", batch_no, batch_fields, as_dict=True)
				if batch_data:
					if not barcode and batch_barcode_field: barcode = batch_data.get(batch_barcode_field)
					if not spp_batch_no and batch_spp_field: spp_batch_no = batch_data.get(batch_spp_field)
					batch_expiry = batch_data.get("expiry_date")
					batch_mfg = batch_data.get("manufacturing_date")
				else:
					batch_expiry = None
					batch_mfg = None


				# Final Fallback: Stock Entry Detail lookup
				# v15 Compatibility: Join with Bundles to find the record even if batch_no is NULL on the row
				if not barcode or not spp_batch_no:
					sed_info = frappe.db.sql("""
						SELECT sed.mix_barcode, sed.spp_batch_number
						FROM `tabStock Entry Detail` sed
						LEFT JOIN `tabSerial and Batch Bundle` sbb ON sed.serial_and_batch_bundle = sbb.name
						LEFT JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sbb.name
						WHERE (sed.batch_no = %s OR sbe.batch_no = %s)
						  AND sed.docstatus = 1
						ORDER BY sed.creation DESC LIMIT 1
					""", (batch_no, batch_no), as_dict=True)
					
					if sed_info:
						if not barcode: barcode = sed_info[0].get('mix_barcode')
						if not spp_batch_no: spp_batch_no = sed_info[0].get('spp_batch_number')
			else:
				batch_expiry = None
				batch_mfg = None
				
				# FIX: Even when batch_no is NULL, try to find the batch using Stock Entry Detail info
				# This handles the case where impacted_keys has (item_code, warehouse, None) for 
				# pre-existing stock, but we can still look up the Batch via spp_batch_number/mix_barcode
				if item_info:
					sed_batch_info = frappe.db.sql("""
						SELECT sbe.batch_no, b.expiry_date, b.manufacturing_date
						FROM `tabStock Entry Detail` sed
						INNER JOIN `tabSerial and Batch Bundle` sbb ON sed.serial_and_batch_bundle = sbb.name
						INNER JOIN `tabSerial and Batch Entry` sbe ON sbe.parent = sbb.name
						INNER JOIN `tabBatch` b ON b.name = sbe.batch_no
						WHERE sed.item_code = %s 
						  AND sed.t_warehouse = %s
						  AND sbe.batch_no IS NOT NULL
						  AND sed.docstatus = 1
						ORDER BY sed.creation DESC LIMIT 1
					""", (item_code, warehouse), as_dict=True)
					
					if sed_batch_info and sed_batch_info[0].get("batch_no"):
						resolved_batch = sed_batch_info[0].get("batch_no")
						batch_expiry = sed_batch_info[0].get("expiry_date")
						batch_mfg = sed_batch_info[0].get("manufacturing_date")
						
						# Apply shelf_life fallback if expiry_date is still NULL
						if not batch_expiry and item_info.get("shelf_life_in_days"):
							from frappe.utils import add_to_date, nowdate
							base_date = batch_mfg or nowdate()
							batch_expiry = add_to_date(base_date, days=item_info.shelf_life_in_days)
						
						batch_no = resolved_batch
			
			# Fetch current projected_qty and valuation_rate from Bin
			bin_data = frappe.db.get_value("Bin", {"item_code": item_code, "warehouse": warehouse}, ["projected_qty", "valuation_rate"], as_dict=True) or {}

			balances.append({
				"item_code": item_code,
				"warehouse": warehouse,
				"batch_no": batch_no,
				"spp_batch_no": spp_batch_no,
				"barcode": barcode,
				"batch_expiry": batch_expiry,
				"batch_manufacturing_date": batch_mfg,
				"actual_qty": flt(qty),
				"available_qty": flt(qty),
				"item_name": item_info.item_name if item_info else None,
				"item_group": item_info.item_group if item_info else None,
				"stock_uom": item_info.stock_uom if item_info else None,
				"has_batch_no": item_info.has_batch_no if item_info else 0,
				"valuation_rate": flt(bin_data.get("valuation_rate", 0)),
				"projected_qty": flt(bin_data.get("projected_qty", 0))
			})
		return balances
	
	def _fetch_impacted_qi(self) -> List[dict]:
		"""Extract all Quality Inspection records created/updated in the transaction."""
		qi_records = []
		for step_id, result in self.step_results.items():
			if isinstance(result, dict) and result.get("doctype") == "Quality Inspection":
				qi_records.append(result)
		return qi_records

	def _fetch_impacted_bundles(self) -> List[Dict[str, Any]]:
		"""Return full Serial and Batch Bundle data with child entries."""
		bundles = []
		for bundle_name in self.impacted_bundles:
			try:
				doc = frappe.get_doc("Serial and Batch Bundle", bundle_name)
				bundle_data = doc.as_dict()
				bundle_data["entries"] = [e.as_dict() for e in doc.entries]
				bundles.append(bundle_data)
			except Exception:
				continue
		return bundles
	
	def _get_generated_barcodes(self) -> List[Dict[str, Any]]:
		"""Return generated mix_barcodes from Stock Entry items (for compounds)."""
		barcodes = []
		for step_name, result in self.step_results.items():
			if isinstance(result, dict) and result.get("doctype") == "Stock Entry":
				ste_name = result.get("name")
				if ste_name:
					try:
						ste = frappe.get_doc("Stock Entry", ste_name)
						for item in ste.items:
							if item.get("mix_barcode"):
								barcodes.append({
									"item_code": item.item_code,
									"mix_barcode": item.mix_barcode,
									"spp_batch_number": item.get("spp_batch_number"),
									"warehouse": item.t_warehouse,
									"stock_entry": ste_name
								})
					except Exception:
						continue
		return barcodes
	
	def _make_mapped_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Create a mapped document (e.g., Work Order -> Job Card)."""
		source_dt = params.get('source_doctype')
		source_nm = params.get('source_name')
		target_dt = params.get('target_doctype')
		mapper_fn = params.get('mapping_function')
		args = params.get('args', {})
		
		if mapper_fn:
			doc = frappe.get_attr(mapper_fn)(source_nm, **args)
		else:
			from frappe.model.mapper import get_mapped_doc
			doc = get_mapped_doc(source_dt, source_nm, target_dt, **args)
		
		if isinstance(doc, dict):
			doc = frappe.get_doc(doc)
			
		doc.insert(ignore_permissions=True)
		return doc.as_dict()

	def create_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Generic document creation handler with inbound parameter normalization."""
		doctype = params.get('doctype')
		
		# Proactively resolve batch identifiers for Stock Entries to prevent ERPNext
		# from wiping scanned barcodes that it doesn't recognize as primary keys.
		if doctype == "Stock Entry":
			self._resolve_batch_identifiers(params)
			
		doc = frappe.get_doc(params)
		if self.is_dry_run:
			return doc.as_dict()
		doc.insert(ignore_permissions=True)
		return doc.as_dict()

	def _get_doc(self, params: Dict[str, Any]) -> Dict[str, Any]:
		"""Fetch an existing document by name or filters."""
		doctype = params.get('doctype')
		name = params.get('name') or frappe.db.get_value(doctype, params.get('filters'), "name")
		
		if not name:
			frappe.throw(_("{0} not found").format(doctype))
			
		return frappe.get_doc(doctype, name).as_dict()

	def _ensure_batch_exists(self, item_code: str, batch_id: str):
		"""Create a Batch record if it doesn't exist to satisfy SE validation."""
		if not frappe.db.exists("Batch", batch_id):
			try:
				batch = frappe.get_doc({
					"doctype": "Batch",
					"batch_id": batch_id,
					"item": item_code
				})
				batch.insert(ignore_permissions=True)
				
				frappe.db.commit()
				frappe.logger().info(f"TransactionEngine: Created missing batch {batch_id} for item {item_code}")
			except Exception as e:
				frappe.log_error(title="TransactionEngine: Failed to auto-create batch", message=str(e))

	def _resolve_batch_identifiers(self, params: Dict[str, Any]):
		"""
		Normalize batch_no from scanned barcode to internal ERPNext Name.
		Searches by batch_id field FIRST to find the real batch, avoiding
		ghost batches that may have been auto-created with the barcode as name.
		"""
		items = params.get("items", [])
		for item in items:
			batch_id = item.get("batch_no") or item.get("spp_batch_number")
			item_code = item.get("item_code")
			
			if batch_id and item_code:
				real_batch_name = None
				
				# 1. FIRST: Search by batch_id field (the short barcode stored on the real batch)
				# This is the most reliable lookup — it finds the REAL batch, not a ghost.
				real_batch_name = frappe.db.get_value("Batch", 
					{"item": item_code, "batch_id": batch_id}, "name")
				
				# 2. FALLBACK: Check if the provided ID is already the real primary key
				# (e.g., user passed "C_EH0039/26/04/17/001" directly)
				if not real_batch_name and frappe.db.exists("Batch", batch_id):
					# Only use it if it's the LONG format (contains '/'), not a short barcode
					if "/" in batch_id:
						real_batch_name = batch_id
				
				if real_batch_name:
					item["batch_no"] = real_batch_name
					item["spp_batch_number"] = batch_id
				else:
					# No batch found — log but do NOT auto-create ghost batches
					frappe.log_error(
						title="Sheeting Batch Resolution Failed",
						message=f"Could not resolve batch for item={item_code}, barcode={batch_id}"
					)

	def _call_method(self, params: Dict[str, Any]) -> Any:
		"""Run a custom method on a document."""
		doc = frappe.get_doc(params.get('doctype'), params.get('name'))
		return doc.run_method(params.get('method'), **params.get('args', {}))
	
	def _update_log_success(self):
		"""Finalize log on transaction success."""
		self.log.status = "Success"
		self.log.step_results = json.dumps(self.step_results, indent=2, default=str)
		
		# Set dynamic reference from the last processed document if missing
		if not self.log.reference_name:
			for res in reversed(list(self.step_results.values())):
				if isinstance(res, dict) and res.get("name") and res.get("doctype"):
					self.log.reference_doctype = res["doctype"]
					self.log.reference_name = res["name"]
					break

		self.log.save(ignore_permissions=True)
		
		frappe.db.commit()
	
	def _update_log_failed(self, error_message: str):
		"""Record failure details in log."""
		self.log.status = "Failed"
		self.log.error_message = f"{error_message}\n\n{tb.format_exc()}"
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

def remove_spl_characters(string):
	char = ''.join(e for e in string if e.isalnum())
	return char

@frappe.whitelist()
def get_available_sheeting_clips():
	"""
	Returns a list of all Sheeting Clips with their current availability status.
	A clip is 'Available' if it has no active (is_retired=0) Item Clip Mapping.
	"""
	try:
		# Get all clips
		all_clips = frappe.get_all("Sheeting Clip", fields=["name", "clip_name", "barcode_text"])
		
		# Get occupied clips (is_retired = 0)
		occupied_clips = frappe.get_all("Item Clip Mapping", 
			filters={"is_retired": 0}, 
			pluck="sheeting_clip"
		)
		
		results = []
		for clip in all_clips:
			is_occupied = clip.name in occupied_clips
			results.append({
				"sheeting_clip": clip.name,
				"clip_no": clip.barcode_text or clip.clip_name, # Map to barcode_text for scanning
				"clip_name": clip.clip_name,
				"status": "Occupied" if is_occupied else "Available",
				"is_available": not is_occupied
			})
			
		return {
			"status": "Success",
			"clips": results
		}
	except Exception as e:
		frappe.log_error(title="get_available_sheeting_clips error", message=frappe.get_traceback())
		return {"status": "Failed", "message": str(e)}

@frappe.whitelist()
def validate_clip_for_release(barcode):
	"""
	Validates a clip barcode for release.
	Returns current material mapping if occupied.
	"""
	try:
		# 1. Resolve Clip Name from Barcode
		clip_name = frappe.db.get_value("Sheeting Clip", {"barcode_text": barcode}, "name")
		if not clip_name:
			# Fallback to direct name lookup
			if frappe.db.exists("Sheeting Clip", barcode):
				clip_name = barcode
			else:
				return {"status": "Failed", "message": _("Invalid Clip Barcode: {0}").format(barcode)}
		
		# 2. Check for active mapping
		mapping = frappe.get_all("Item Clip Mapping", 
			filters={"sheeting_clip": clip_name, "is_retired": 0},
			fields=["name", "compound", "spp_batch_number", "qty"],
			limit=1
		)
		
		if not mapping:
			return {"status": "Failed", "message": _("Clip {0} is already available.").format(clip_name)}
		
		return {
			"status": "Success",
			"clip_name": clip_name,
			"material": mapping[0]
		}
	except Exception as e:
		frappe.log_error(title="validate_clip_for_release error", message=frappe.get_traceback())
		return {"status": "Failed", "message": str(e)}

@frappe.whitelist()
def bulk_release_clips(barcodes=None):
	"""
	Retires multiple clip mappings at once.
	barcodes: List of barcode strings or JSON string of list.
	"""
	if not barcodes:
		frappe.throw(_("No barcodes provided"))
	
	if isinstance(barcodes, str):
		barcodes = json.loads(barcodes)
		
	impacted_clips = []
	try:
		for barcode in barcodes:
			# Get clip name
			clip_name = frappe.db.get_value("Sheeting Clip", {"barcode_text": barcode}, "name")
			if not clip_name and frappe.db.exists("Sheeting Clip", barcode):
				clip_name = barcode
				
			if clip_name:
				# Retire all active mappings for this clip
				frappe.db.sql(""" 
					UPDATE `tabItem Clip Mapping` 
					SET is_retired = 1 
					WHERE sheeting_clip = %s AND is_retired = 0 
				""", (clip_name,))
				impacted_clips.append(clip_name)
		
		
		frappe.db.commit()
		return {
			"status": "Success",
			"impacted_clips": impacted_clips,
			"message": _("Successfully released {0} clips.").format(len(impacted_clips))
		}
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error(title="bulk_release_clips error", message=frappe.get_traceback())
		return {"status": "Failed", "message": str(e)}

def _get_sabb_qty(item_code, batch_no, warehouse):
	"""
	Returns net qty for a batch in a warehouse using Serial and Batch Bundle (ERPNext v15).
	SLE.batch_no is NULL in v15 — SABB is the authoritative source.
	"""
	result = frappe.db.sql("""
		SELECT
			SUM(CASE WHEN sabb.type_of_transaction = 'Inward'  THEN  sbe.qty ELSE 0 END) -
			SUM(CASE WHEN sabb.type_of_transaction = 'Outward' THEN ABS(sbe.qty) ELSE 0 END)
			AS net_qty
		FROM `tabSerial and Batch Entry` sbe
		JOIN `tabSerial and Batch Bundle` sabb ON sbe.parent = sabb.name
		WHERE sabb.item_code = %s
		  AND sbe.batch_no   = %s
		  AND sabb.warehouse = %s
		  AND sabb.docstatus = 1
	""", (item_code, batch_no, warehouse))
	return flt((result[0][0] if result else None) or 0)


@frappe.whitelist()
def validate_cut_bit_asset(barcode):
	"""
	Validates an asset barcode (Clip or Bin) for Cut Bit Transfer.
	Ensures it is occupied and has corresponding stock in the appropriate warehouse.
	"""
	try:
		spp_settings = frappe.get_single("SPP Settings")
		
		# 1. Resolve Asset Mapping (Prefer Clip, fallback to Bin)
		asset_type = "Clip"
		mapping = None
		asset_id = None
		
		# Check Sheeting Clips
		clip_name = frappe.db.get_value("Sheeting Clip", {"barcode_text": barcode}, "name")
		if not clip_name and frappe.db.exists("Sheeting Clip", barcode):
			clip_name = barcode
			
		if clip_name:
			mapping = frappe.db.get_all("Item Clip Mapping", 
				filters={"sheeting_clip": clip_name, "is_retired": 0},
				fields=["name", "compound as item_code", "spp_batch_number", "qty"],
				limit=1
			)
			if mapping:
				asset_id = clip_name
				mapping = mapping[0]
		
		# Fallback to Blanking Bins
		if not mapping:
			bin_name = frappe.db.get_value("Blanking Bin", {"barcode_text": barcode}, "name")
			if not bin_name and frappe.db.exists("Blanking Bin", barcode):
				bin_name = barcode
				
			if bin_name:
				mapping = frappe.db.get_all("Item Bin Mapping", 
					filters={"blanking__bin": bin_name, "is_retired": 0},
					fields=["name", "compound as item_code", "spp_batch_number", "qty"],
					limit=1
				)
				if mapping:
					asset_type = "Bin"
					asset_id = bin_name
					mapping = mapping[0]

		if not mapping:
			return {"status": "Failed", "message": _("Barcode {0} is not occupied or invalid.").format(barcode)}
			
		# 2. Resolve Source Warehouse
		source_warehouse = spp_settings.default_sheeting_warehouse or "Sheeting - SPP"
		if asset_type == "Bin":
			# For Blanking Bins, the source is usually the Blanking floor (Unit-2)
			source_warehouse = spp_settings.unit_2_warehouse or "Unit-2 - SPP"

		# 3. Check actual stock in Native ERPNext
		from shree_polymer_ops.sync_api import get_batch_for_barcode
		batch_info = get_batch_for_barcode(mapping.spp_batch_number, mapping.item_code)

		if not batch_info or not batch_info.get("native_batch_no"):
			return {"status": "Failed", "message": _("Could not find native ERPNext batch for {0}").format(mapping.spp_batch_number)}

		# ERPNext v15 tracks batch qty in Serial and Batch Bundle, not SLE.batch_no
		native_batch_no = batch_info["native_batch_no"]
		actual_qty = _get_sabb_qty(mapping.item_code, native_batch_no, source_warehouse)
		
		return {
			"status": "Success",
			"asset_type": asset_type,
			"asset_id": asset_id,
			"mapping_name": mapping.name,
			"item_code": mapping.item_code,
			"item_name": frappe.db.get_value("Item", mapping.item_code, "item_name"),
			"spp_batch_number": mapping.spp_batch_number,
			"native_batch_no": native_batch_no,
			"source_warehouse": source_warehouse,
			"available_qty": flt(actual_qty),
			"uom": "Kg"
		}
	except Exception as e:
		frappe.log_error(title="validate_cut_bit_asset error", message=frappe.get_traceback())
		return {"status": "Failed", "message": str(e)}

@frappe.whitelist()
def submit_cut_bit_transfer(payload, run_legacy_sync=True):
	"""
	Handles Cut Bit Transfer (Polymorphic: Clip or Bin):
	1. Creates a Repack Stock Entry (Source -> Cut Bit Warehouse).
	2. Sets legacy-compatible mix_barcode (CB_ prefix).
	3. Retires the source asset mapping (is_retired = 1).

	Args:
		payload: items + metadata dict (or JSON string).
		run_legacy_sync: When True (default, direct call) this function also
		    calls the Legacy Bridge.  Set False when invoked from
		    process_transaction so the Console's execute_submission_step
		    handles the Legacy step independently (prevents duplicate sync).
	"""
	if isinstance(payload, str):
		payload = json.loads(payload)
		
	# Allow bulk items (standard Console pattern)
	items_to_process = payload.get("items", [])
	if not items_to_process:
		# Fallback for single item integration tests
		if all([payload.get("item_code"), payload.get("native_batch_no"), payload.get("qty")]):
			items_to_process = [payload]

	if not items_to_process:
		return {"status": "Failed", "message": _("No items provided for transfer.")}
		
	try:
		spp_settings = frappe.get_single("SPP Settings")
		CUTBIT_WH = spp_settings.default_cut_bit_warehouse or "Cutbit - SPP"
		COMPANY = spp_settings.get("default_company") or "Shree Polymer Products"
		
		if not frappe.db.exists("Company", COMPANY):
			COMPANY = frappe.db.get_value("Company", {}, "name") # Fallback to first available company
		
		# Creates a single Repack Stock Entry for all scanned assets
		se = frappe.new_doc("Stock Entry")
		se.purpose = "Repack"
		se.stock_entry_type = "Repack"
		se.company = COMPANY
		
		impacted_mappings = []
		impacted_clips = [] # To keep compatibility with console's expectation of 'impacted_clips'
		
		for it in items_to_process:
			i_code = it.get("item_code")
			s_batch = it.get("native_batch_no") or it.get("batch_no")
			i_qty = flt(it.get("qty") or it.get("available_qty"))
			m_name = it.get("mapping_name")
			s_wh = it.get("source_warehouse")
			a_id = it.get("asset_id") or it.get("clip_name")
			
			if not all([i_code, s_batch, i_qty, s_wh]):
				frappe.throw(_("Incomplete item data for {0}").format(i_code))

			# 1. Resolve/Create the Cutbit batch
			cutbit_batch_id = f"Cutbit_{i_code}"
			if not frappe.db.exists("Batch", cutbit_batch_id):
				batch = frappe.get_doc({
					"doctype": "Batch",
					"batch_id": cutbit_batch_id,
					"item": i_code
				})
				batch.insert(ignore_permissions=True)
			
			# Row 1: Consume (Source) — use_serial_batch_fields=1 locks the specific
			# sheeting batch via legacy SLE mode, bypassing v15 SABB auto-selection.
			se.append("items", {
				"item_code": i_code,
				"s_warehouse": s_wh,
				"qty": i_qty,
				"transfer_qty": i_qty,
				"batch_no": s_batch,
				"use_serial_batch_fields": 1,
				"is_finished_item": 0
			})

			# Row 2: Produce (Target) — same legacy mode so ERPNext uses our
			# Cutbit_<item> batch directly instead of auto-generating a new one.
			se.append("items", {
				"item_code": i_code,
				"t_warehouse": CUTBIT_WH,
				"qty": i_qty,
				"transfer_qty": i_qty,
				"batch_no": cutbit_batch_id,
				"use_serial_batch_fields": 1,
				"is_finished_item": 1,
				"mix_barcode": f"CB_{i_code}"
			})

			if m_name:
				impacted_mappings.append(m_name)
			if a_id:
				impacted_clips.append(a_id)

		# ERPNext v15: use_serial_batch_fields=1 on both rows uses the legacy
		# SLE batch path, avoiding the insert→SABB→submit conflict entirely.
		# If ERPNext still creates SABBs (site config), clear them before submit.
		se.company = COMPANY
		se.insert(ignore_permissions=True)
		frappe.db.commit()
		se.reload()

		needs_clear = any(item.get("serial_and_batch_bundle") for item in se.items)
		if needs_clear:
			for item in se.items:
				if item.get("serial_and_batch_bundle"):
					frappe.db.set_value(
						"Stock Entry Detail", item.name,
						{"batch_no": None, "serial_no": None, "use_serial_batch_fields": 0},
						update_modified=False
					)
			se.reload()

		se.submit()
		
		# 3. Retire Asset Mappings
		# Business rule: Sheeting Clips are retired at Blanking DC Entry (when their
		# compound is fully consumed into a Blanking Bin), NOT here. Cut Bit Transfer
		# only moves the physical trimmings/waste — the clip still holds the remaining
		# compound for the next Blanking DC cycle. Only Blanking Bin mappings are
		# retired immediately when their full cut bit content is transferred out.
		for mapping_name in impacted_mappings:
			if frappe.db.exists("Item Bin Mapping", mapping_name):
				frappe.db.set_value("Item Bin Mapping", mapping_name, "is_retired", 1)
		
		
		frappe.db.commit()
		
		# Orchestrate impact for sync
		from shree_polymer_ops.api import TransactionEngine
		engine = TransactionEngine({})
		engine.capture_impact(se)
		
		# Explicitly add retired mappings to the engine for sync
		for m_name in impacted_mappings:
			clip_map = frappe.get_all("Item Clip Mapping", filters={"name": m_name}, fields=["*"])
			if clip_map:
				engine.impacted_clips.append(clip_map[0])
			else:
				bin_map = frappe.get_all("Item Bin Mapping", filters={"name": m_name}, fields=["*"])
				if bin_map:
					engine.impacted_bins.append(bin_map[0])
		
		# 4. Synchronize with Legacy Bridge (Double-Hop Mirroring)
		# Skipped when run_legacy_sync=False (Console architecture calls Legacy
		# Bridge independently via execute_submission_step to avoid duplicates).
		if run_legacy_sync:
			try:
				from shree_polymer_legacy_bridge.sync_api import sync_process_transaction
				bridge_payload = {
					"reference_id": se.name,
					"operator": frappe.session.user,
					"items": items_to_process,
					"cut_bit_item": items_to_process[0].get("item_code") if items_to_process else None
				}
				sync_process_transaction(bridge_payload, "CUT_BIT_TRANSFER", reference_id=se.name)
			except Exception as bridge_err:
				frappe.log_error(title="Cut Bit Legacy Sync Failure", message=frappe.get_traceback())

		return {
			"status": "Success",
			"message": _("Cut Bit Transfer completed successfully."),
			"reference_name": se.name,
			"reference_doctype": "Stock Entry",
			"impacted_balances": engine.get_impacted_balances(),
			"impacted_clips": engine.get_impacted_clips(),
			"impacted_bins": engine.get_impacted_bins()
		}
	except Exception as e:
		frappe.log_error(title="submit_cut_bit_transfer error", message=frappe.get_traceback())
		return {"status": "Failed", "message": str(e)}
		
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error(title="submit_cut_bit_transfer error", message=frappe.get_traceback())
		return {"status": "Failed", "message": str(e)}


@frappe.whitelist()
def get_rejected_compound_inspections():
	"""
	Fetches rejected compound Quality Inspections that are still located in 
	the Compound Inspection Warehouse, along with their parameters.
	"""
	try:
		# Fetch latest rejected QIs
		rejected_qis = frappe.db.sql("""
			SELECT 
				name as qi_name,
				item_code,
				batch_no,
				sample_size as qty,
				status,
				deviation_reason,
				creation
			FROM `tabQuality Inspection` qi
			WHERE status = 'Rejected' 
			  AND docstatus = 1
			  AND inspection_type = 'In Process'
			  AND NOT EXISTS (
				  SELECT 1 FROM `tabQuality Inspection` qi2
				  WHERE qi2.batch_no = qi.batch_no 
				    AND qi2.docstatus = 1
				    AND qi2.creation > qi.creation
			  )
			ORDER BY creation DESC
		""", as_dict=1)

		if not rejected_qis:
			return {"status": "Success", "data": []}

		valid_qis = []
		for qi in rejected_qis:
			# Verify the batch is still in Compound Inspection - SPP in Ops
			stock_bin = frappe.db.get_value(
				"Bin",
				{"batch_no": qi.batch_no, "warehouse": "Compound Inspection - SPP", "actual_qty": (">", 0), "item_code": qi.item_code},
				["actual_qty"],
				as_dict=True
			)
			if not stock_bin:
				continue
				
			readings = frappe.db.get_all(
				"Quality Inspection Reading", 
				filters={"parent": qi.qi_name, "parenttype": "Quality Inspection"},
				fields=["specification", "min_value", "max_value", "reading_1", "status"]
			)
			
			compound_info = {
				"item_code": qi.item_code,
				"compound_ref": qi.item_code,
				"batch_no": qi.batch_no,
				"qty": stock_bin.actual_qty,
				"available_qty": stock_bin.actual_qty,
				"warehouse": "Compound Inspection - SPP",
				"stock_id": qi.batch_no, # Return batch_no as stock_id since we check Bin directly
				"qi_name": qi.qi_name,
				"creation": qi.creation,
				"readings": readings
			}
			valid_qis.append(compound_info)
				
		return {"status": "Success", "data": valid_qis}

	except Exception as e:
		frappe.log_error("get_rejected_compound_inspections failed", str(e))
		return {"status": "Failed", "message": str(e)}

