"""Smoke + E2E coverage for the BDE Ops leg.

Guards the regression fixed in 6c60013: the TransactionEngine must accept
Console-only `reference_doctype` values (e.g. "Console Blanking DC Entry")
in metadata without tripping `_validate_links`, and must drive a real
Asset Movement transaction end-to-end with that metadata.
"""

import time

import frappe
from frappe.tests.utils import FrappeTestCase

from shree_polymer_ops.api import process_transaction


CONSOLE_BDE = "Console Blanking DC Entry"


def _ref(prefix):
	return f"{prefix}-{int(time.time() * 1000)}"


def _safe_delete_log(log_name):
	if log_name and frappe.db.exists("MES Transaction Log", log_name):
		frappe.delete_doc("MES Transaction Log", log_name, force=True, ignore_permissions=True)
		frappe.db.commit()


class TestBdeSmoke(FrappeTestCase):
	"""Drives `process_transaction` end-to-end with BDE-shaped metadata but a
	no-op sequence. Proves the entry path (idempotency check → _create_log →
	step loop → _update_log_success) survives the previously-broken case."""

	def setUp(self):
		self.reference_id = _ref("BDC-SMOKE")
		self.log_name = None

	def tearDown(self):
		_safe_delete_log(self.log_name)

	def test_bde_metadata_completes_with_success_log(self):
		res = process_transaction({
			"metadata": {
				"process_name": "Blanking DC Entry",
				"reference_doctype": CONSOLE_BDE,
				"reference_id": self.reference_id,
			},
			"sequence": [],
		})

		self.assertEqual(res.get("status"), "success", msg=res)
		self.log_name = res["log_name"]

		log = frappe.get_doc("MES Transaction Log", self.log_name)
		self.assertEqual(log.status, "Success")
		self.assertEqual(log.process_name, "Blanking DC Entry")
		# With no steps, the post-success stamper has nothing to attach, so the
		# Console-only reference must remain unstamped — proving the fix held.
		self.assertFalse(log.reference_doctype)
		self.assertFalse(log.reference_name)


class TestBdeE2EAssetMovement(FrappeTestCase):
	"""Drives a real Asset Movement create+submit through the engine, exactly
	like the BDE Ops leg does in production. Cleans up after itself so the
	asset's location is restored regardless of test outcome."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		asset = frappe.db.get_value(
			"Asset",
			{"docstatus": 1, "location": "Factory 1"},
			["name", "location"],
			as_dict=True,
		)
		if not asset:
			raise frappe.ValidationError("E2E precondition missing: no submitted Asset at Factory 1")
		cls.asset_name = asset.name
		cls.source_location = asset.location

		cls.target_location = "MES Test E2E Bay"
		if not frappe.db.exists("Location", cls.target_location):
			frappe.get_doc({
				"doctype": "Location",
				"location_name": cls.target_location,
				"is_group": 0,
			}).insert(ignore_permissions=True)
			frappe.db.commit()

	def setUp(self):
		self.reference_id = _ref("BDC-E2E")
		self.log_name = None
		self.am_name = None

	def tearDown(self):
		if self.am_name and frappe.db.exists("Asset Movement", self.am_name):
			doc = frappe.get_doc("Asset Movement", self.am_name)
			try:
				if doc.docstatus == 1:
					doc.cancel()
			except Exception:
				pass
			try:
				frappe.delete_doc("Asset Movement", self.am_name, force=True, ignore_permissions=True)
			except Exception:
				pass
			frappe.db.commit()
		_safe_delete_log(self.log_name)
		# Belt-and-braces: ensure asset location restored even if cancel didn't.
		if frappe.db.get_value("Asset", self.asset_name, "location") != self.source_location:
			frappe.db.set_value("Asset", self.asset_name, "location", self.source_location)
			frappe.db.commit()

	def test_asset_movement_transfer_e2e(self):
		payload = {
			"metadata": {
				"process_name": "Blanking DC Entry",
				"reference_doctype": CONSOLE_BDE,
				"reference_id": self.reference_id,
			},
			"sequence": [{
				"step_id": "ops_blanking_asset_movement",
				"action": "create_doc",
				"params": {
					"doctype": "Asset Movement",
					"company": "Shree Polymer Products",
					"purpose": "Transfer",
					"reference_doctype": CONSOLE_BDE,
					"reference_name": self.reference_id,
					"assets": [{
						"asset": self.asset_name,
						"source_location": self.source_location,
						"target_location": self.target_location,
					}],
					"__submit": 1,
				},
			}],
		}

		res = process_transaction(payload)

		# If _create_log had thrown "Reference DocType must be set first", we
		# would never reach success here — that's the implicit fix proof.
		self.assertEqual(res.get("status"), "success", msg=res)
		self.log_name = res["log_name"]

		step = res["results"]["ops_blanking_asset_movement"]
		self.am_name = step.get("name") or step.get("doc", {}).get("name")
		self.assertTrue(self.am_name, msg=f"No AM name in step result: {step}")

		log = frappe.get_doc("MES Transaction Log", self.log_name)
		self.assertEqual(log.status, "Success")
		# Post-success, the log links to the native doc created by the step,
		# NOT the Console-only metadata reference. This is the intended outcome.
		self.assertEqual(log.reference_doctype, "Asset Movement")
		self.assertEqual(log.reference_name, self.am_name)

		am = frappe.get_doc("Asset Movement", self.am_name)
		self.assertEqual(am.docstatus, 1)
		self.assertEqual(am.assets[0].asset, self.asset_name)
		self.assertEqual(am.assets[0].target_location, self.target_location)
		self.assertEqual(
			frappe.db.get_value("Asset", self.asset_name, "location"),
			self.target_location,
		)
