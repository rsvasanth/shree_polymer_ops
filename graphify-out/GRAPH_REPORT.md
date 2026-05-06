# Graph Report - shree_polymer_ops  (2026-05-05)

## Corpus Check
- 125 files · ~45,775 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 666 nodes · 919 edges · 24 communities detected
- Extraction: 80% EXTRACTED · 20% INFERRED · 0% AMBIGUOUS · INFERRED: 181 edges (avg confidence: 0.58)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- [[_COMMUNITY_Community 0|Community 0]]
- [[_COMMUNITY_Community 1|Community 1]]
- [[_COMMUNITY_Community 2|Community 2]]
- [[_COMMUNITY_Community 3|Community 3]]
- [[_COMMUNITY_Community 4|Community 4]]
- [[_COMMUNITY_Community 5|Community 5]]
- [[_COMMUNITY_Community 6|Community 6]]
- [[_COMMUNITY_Community 7|Community 7]]
- [[_COMMUNITY_Community 8|Community 8]]
- [[_COMMUNITY_Community 9|Community 9]]
- [[_COMMUNITY_Community 10|Community 10]]
- [[_COMMUNITY_Community 11|Community 11]]
- [[_COMMUNITY_Community 12|Community 12]]
- [[_COMMUNITY_Community 13|Community 13]]
- [[_COMMUNITY_Community 21|Community 21]]
- [[_COMMUNITY_Community 22|Community 22]]
- [[_COMMUNITY_Community 23|Community 23]]
- [[_COMMUNITY_Community 25|Community 25]]
- [[_COMMUNITY_Community 26|Community 26]]
- [[_COMMUNITY_Community 28|Community 28]]
- [[_COMMUNITY_Community 29|Community 29]]
- [[_COMMUNITY_Community 30|Community 30]]
- [[_COMMUNITY_Community 38|Community 38]]
- [[_COMMUNITY_Community 39|Community 39]]

## God Nodes (most connected - your core abstractions)
1. `TransactionEngine` - 179 edges
2. `TransactionEngine` - 53 edges
3. `get_console_bootstrap_data()` - 22 edges
4. `process_transaction()` - 14 edges
5. `TestSyncAPI` - 12 edges
6. `submit_cut_bit_transfer()` - 11 edges
7. `_get_fields()` - 11 edges
8. `TestTransactionEngine` - 11 edges
9. `WorkPlanning` - 10 edges
10. `AddOnWorkPlanning` - 10 edges

## Surprising Connections (you probably didn't know these)
- `TransactionEngine` --uses--> `Main entry point for the Generic Transaction Engine. 	 	Args: 		payload (str/dic`  [INFERRED]
  api.py → api_backup.py
- `TransactionEngine` --uses--> `Orchestrates atomic execution of multi-step ERP transactions. 	 	The engine supp`  [INFERRED]
  api.py → api_backup.py
- `TransactionEngine` --uses--> `Initialize the engine with a structured payload. 		 		Args: 			payload (dict): T`  [INFERRED]
  api.py → api_backup.py
- `TransactionEngine` --uses--> `Execute the transaction sequence with atomic commit/rollback. 		 		Steps: 		0. A`  [INFERRED]
  api.py → api_backup.py
- `TransactionEngine` --uses--> `Save or insert a document with retries for TimestampMismatchError.`  [INFERRED]
  api.py → api_backup.py

## Communities

### Community 0 - "Community 0"
Cohesion: 0.02
Nodes (107): check_previous_rejection(), find_draft_stock_entry(), _get_all_batches_balance(), _get_batch_balance_via_bundle(), get_batch_settings(), get_batch_stock_details(), get_batches(), get_bom_items() (+99 more)

### Community 1 - "Community 1"
Cohesion: 0.04
Nodes (64): bulk_release_clips(), get_available_sheeting_clips(), get_rejected_compound_inspections(), process_transaction(), Specialized logic for Sheeting transactions. 		1. Validates selected clips are r, Creates multiple Item Clip Mapping records in one step. 		Expected params: 		- c, Post-submit logic for Sheeting. 		Creates the Item Clip Mapping records to lock, Helper to fetch and increment the serial suffix for a batch. 		Returns the integ (+56 more)

### Community 2 - "Community 2"
Cohesion: 0.03
Nodes (48): Creates multiple Item Clip Mapping records in one step. 		Expected params: 		- c, Execute the transaction sequence with atomic commit/rollback. 		 		Steps: 		0. A, Post-submit logic for Sheeting. 		Creates the Item Clip Mapping records to lock, Helper to fetch and increment the serial suffix for a batch. 		Returns the integ, Check if a batch exists and belongs to the specified item., Find the latest ERPNext batch name for an item based on its custom barcode. 		Se, Generate a unique mix barcode for compound items. 		Format: C_YYMMDDXXX (e.g., C, Ensure mandatory UOM/Conversion fields are set for Stock Entry items. (+40 more)

### Community 3 - "Community 3"
Cohesion: 0.03
Nodes (30): AddOnWorkPlanItem, BlankSpecification, ConsoleRegistry, DeflashingVendor, Document, ExcludeWarehouse, FChemBinMap, Item_Alternative (+22 more)

### Community 4 - "Community 4"
Cohesion: 0.08
Nodes (17): process_transaction(), Main entry point for the Generic Transaction Engine. 	 	Args: 		payload (str/dic, run_test(), TestAttachments, create_test_fixtures(), Test a complex DCR orchestration: 		1. Create Work Order (Submitted) 		2. Discov, Test cases for the Generic Transaction Engine., Test that a failed step in a manufacturing sequence rolls back everything. (+9 more)

### Community 5 - "Community 5"
Cohesion: 0.1
Nodes (20): Validates an asset barcode (Clip or Bin) for Cut Bit Transfer. 	Ensures it is oc, Handles Cut Bit Transfer (Polymorphic: Clip or Bin): 	1. Creates a Repack Stock, submit_cut_bit_transfer(), validate_cut_bit_asset(), _get_sabb_qty(), Returns net qty for a batch in a warehouse using Serial and Batch Bundle (ERPNex, Validates an asset barcode (Clip or Bin) for Cut Bit Transfer. 	Ensures it is oc, validate_cut_bit_asset() (+12 more)

### Community 6 - "Community 6"
Cohesion: 0.12
Nodes (9): AddOnWorkPlanning, generate_barcode(), get_spp_batch_date(), getmonth(), Store target item qty and bom for work order creation and validation, update_job_cards(), validate_bom(), validate_get_serial_no() (+1 more)

### Community 7 - "Community 7"
Cohesion: 0.1
Nodes (14): BlankingBin, generate_barcode(), generate_barcode(), SheetingClip, bulk_release_clips(), get_available_sheeting_clips(), get_rejected_compound_inspections(), Returns a list of all Sheeting Clips with their current availability status. 	A (+6 more)

### Community 8 - "Community 8"
Cohesion: 0.15
Nodes (8): generate_barcode(), get_spp_batch_date(), getmonth(), Store target item qty and bom for work order creation and validation, update_job_cards(), validate_bom(), validate_get_serial_no(), WorkPlanning

### Community 9 - "Community 9"
Cohesion: 0.13
Nodes (17): log_sync_request(), OpsSyncRequestLog, Helper function to create a sync request log entry.     Called by sync_api funct, _build_snapshot(), generate_web_snapshot(), get_snapshot_info(), Offline Snapshot Export — Shree Polymer Ops ====================================, Web endpoint — returns the snapshot as a browser-downloadable .json.gz file. (+9 more)

### Community 10 - "Community 10"
Cohesion: 0.11
Nodes (3): set_mould_filter(), set_filters(), set_mould_filter()

### Community 11 - "Community 11"
Cohesion: 0.15
Nodes (6): Fetch current stock levels for all impacted item/warehouse/batch keys., Public wrapper for balance retrieval., verify(), Verify that _fetch_impacted_balances calculates expiry if missing from Batch., Verify that it returns None if both Batch expiry and Item shelf life are missing, TestExpiryCalculation

### Community 12 - "Community 12"
Cohesion: 0.25
Nodes (5): check_mould_spec_calculation(), fix_mould_specification_calculations(), MouldSpecification, Check the calculation for a specific mould specification, Data migration function to fix existing mould specification calculations 	Remove

### Community 13 - "Community 13"
Cohesion: 0.22
Nodes (5): TestFChemBinMap, FrappeTestCase, TestMixingCenterMaster, TestRMCommonCode, TestStockSyncEvent

### Community 21 - "Community 21"
Cohesion: 1.0
Nodes (1): TestBlankingBin

### Community 22 - "Community 22"
Cohesion: 1.0
Nodes (1): TestMESTransactionLog

### Community 23 - "Community 23"
Cohesion: 1.0
Nodes (1): TestWorkPlanItemTarget

### Community 25 - "Community 25"
Cohesion: 1.0
Nodes (1): TestWorkPlanning

### Community 26 - "Community 26"
Cohesion: 1.0
Nodes (1): TestSheetingClip

### Community 28 - "Community 28"
Cohesion: 1.0
Nodes (1): TestSPPSettings

### Community 29 - "Community 29"
Cohesion: 1.0
Nodes (1): TestItemBinMapping

### Community 30 - "Community 30"
Cohesion: 1.0
Nodes (1): TestAddOnWorkPlanning

### Community 38 - "Community 38"
Cohesion: 1.0
Nodes (1): Set up test fixtures once for all test methods.

### Community 39 - "Community 39"
Cohesion: 1.0
Nodes (1): Set up test fixtures once for all test methods.

## Knowledge Gaps
- **86 isolated node(s):** `Offline Snapshot Export — Shree Polymer Ops ====================================`, `Web endpoint — returns the snapshot as a browser-downloadable .json.gz file.`, `Returns metadata about what the snapshot would contain (record counts, size esti`, `bench execute entry point — writes to a local file.      bench --site sppmaster.`, `Creates a fresh sheeting entry so CLIP-LIVE-01 has an active mapping.     Return` (+81 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **Thin community `Community 21`** (2 nodes): `TestBlankingBin`, `test_blanking_bin.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 22`** (2 nodes): `test_mes_transaction_log.py`, `TestMESTransactionLog`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 23`** (2 nodes): `test_work_plan_item_target.py`, `TestWorkPlanItemTarget`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 25`** (2 nodes): `test_work_planning.py`, `TestWorkPlanning`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 26`** (2 nodes): `test_sheeting_clip.py`, `TestSheetingClip`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 28`** (2 nodes): `test_spp_settings.py`, `TestSPPSettings`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 29`** (2 nodes): `test_item_bin_mapping.py`, `TestItemBinMapping`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 30`** (2 nodes): `TestAddOnWorkPlanning`, `test_add_on_work_planning.py`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 38`** (1 nodes): `Set up test fixtures once for all test methods.`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.
- **Thin community `Community 39`** (1 nodes): `Set up test fixtures once for all test methods.`
  Too small to be a meaningful cluster - may be noise or needs more connections extracted.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `TransactionEngine` connect `Community 1` to `Community 2`, `Community 4`, `Community 5`, `Community 7`, `Community 11`?**
  _High betweenness centrality (0.328) - this node is a cross-community bridge._
- **Why does `get_batch_for_barcode()` connect `Community 5` to `Community 0`, `Community 1`, `Community 2`?**
  _High betweenness centrality (0.188) - this node is a cross-community bridge._
- **Are the 130 inferred relationships involving `TransactionEngine` (e.g. with `Orchestrates atomic execution of multi-step ERP transactions. 	 	The engine supp` and `TransactionEngine`) actually correct?**
  _`TransactionEngine` has 130 INFERRED edges - model-reasoned connections that need verification._
- **Are the 4 inferred relationships involving `TransactionEngine` (e.g. with `TransactionEngine` and `verify()`) actually correct?**
  _`TransactionEngine` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Are the 3 inferred relationships involving `get_console_bootstrap_data()` (e.g. with `log_sync_request()` and `.test_get_console_bootstrap_data()`) actually correct?**
  _`get_console_bootstrap_data()` has 3 INFERRED edges - model-reasoned connections that need verification._
- **Are the 10 inferred relationships involving `process_transaction()` (e.g. with `_setup_sheeting()` and `run_test()`) actually correct?**
  _`process_transaction()` has 10 INFERRED edges - model-reasoned connections that need verification._
- **What connects `Offline Snapshot Export — Shree Polymer Ops ====================================`, `Web endpoint — returns the snapshot as a browser-downloadable .json.gz file.`, `Returns metadata about what the snapshot would contain (record counts, size esti` to the rest of the system?**
  _86 weakly-connected nodes found - possible documentation gaps or missing edges._