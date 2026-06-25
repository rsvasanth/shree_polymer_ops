import frappe
from frappe.tests.utils import FrappeTestCase

from shree_polymer_ops.api import TransactionEngine


def _engine(metadata):
	return TransactionEngine({"metadata": metadata, "sequence": []})


class TestCreateLogReference(FrappeTestCase):
	"""Guards the BDE-blocking bug: _create_log must not stamp a Dynamic Link
	reference whose DocType does not exist on Ops (e.g. Console-only doctypes),
	otherwise _validate_links throws 'Reference DocType must be set first'."""

	def tearDown(self):
		frappe.db.rollback()

	def test_console_only_doctype_is_skipped(self):
		# "Console Blanking DC Entry" lives on Console, never on Ops.
		self.assertFalse(
			frappe.db.exists("DocType", "Console Blanking DC Entry"),
			"Precondition failed: Console doctype unexpectedly present on Ops",
		)
		eng = _engine({
			"process_name": "Blanking DC Entry",
			"reference_doctype": "Console Blanking DC Entry",
			"reference_id": "BDC-UNITTEST-1",
		})
		# Must not raise; reference fields must be left blank.
		log = eng._create_log()
		self.assertTrue(log.name)
		self.assertFalse(log.reference_doctype)
		self.assertFalse(log.reference_name)

	def test_existing_doctype_reference_is_preserved(self):
		# A DocType that DOES exist on Ops, with a real record, still gets stamped.
		eng = _engine({
			"process_name": "Regression Guard",
			"reference_doctype": "User",
			"reference_name": "Administrator",
		})
		log = eng._create_log()
		self.assertEqual(log.reference_doctype, "User")
		self.assertEqual(log.reference_name, "Administrator")
