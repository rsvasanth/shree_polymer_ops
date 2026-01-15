# Technical Specification: Generic Transaction Engine (GTE)

The `shree_polymer_ops` app implements a metadata-driven, atomic transaction orchestrator.

## The "Why"
Traditional Frappe apps require unique Python handlers for every new UI feature. The GTE eliminates this by allowing the frontend to define a *sequence* of ERP actions in a single payload. This ensures:
1.  **Uniform Logging**: All actions are logged in `MES Transaction Log`.
2.  **Guaranteed Atomicity**: All-or-nothing execution.
3.  **Low Code**: Adding a new process (e.g., QC Inspection) only requires updating the payload definition, not writing new Python backend code.

## 1. Core Functions

### `execute(payload: dict) -> dict`
The primary entry point. It wraps the entire sequence in a database transaction (`frappe.db.begin()`).
*   **Input**: A JSON payload with `context`, `sequence`, and `metadata`.
*   **Process**: 
    1. Validate the structure.
    2. Create a `MES Transaction Log` entry (Status: In Progress).
    3. Iterate through `sequence`.
    4. For each step: resolve placeholders -> execute action -> update step result.
    5. On success: `frappe.db.commit()` and mark Log as "Success".
    6. On error: `frappe.db.rollback()` and mark Log as "Failed" with traceback.

### `resolve_placeholders(data: dict, context: dict) -> dict`
Recursive function that finds `{{id.field}}` strings in the action `data` and replaces them with values from previous step results stored in `context`.

### `execute_action(action: str, params: dict) -> dict`
A dispatcher that maps action names to Python functions.
*   `create_doc`: Calls `frappe.get_doc(params).insert()`.
*   `submit_doc`: Calls `frappe.get_doc(doctype, name).submit()`.
*   `update_doc`: Calls `frappe.db.set_value(...)`.
*   `make_mapped_doc`: Calls specific Frappe mapping functions (e.g., `make_stock_entry` from a `Work Order`).

---

## 2. Integrated Features

### Smart Tracking
Every document created by the engine will be linked back to the `MES Transaction Log`.
*   The log will store the `process` name (e.g., `dcr_receipt`) and the `reference_name` (e.g., `DN-2024-001`).
*   A "Related Documents" list will be populated automatically in the log for full auditability.

### Context persistence
The engine maintains a `step_results` dictionary during execution:
```json
{
  "step_1_wo": { "name": "WO-0001", "status": "Draft" },
  "step_2_jc": { "name": "JC-0001", "status": "Submitted" }
}
```
This allow "Late Binding" of data where Step 3 needs an ID that didn't exist when the user clicked "Submit" on the console.

### Error Recovery & Visibility
*   **Traceback Injection**: Failed transactions will store the Python traceback directly in the `MES Transaction Log`.
*   **Payload Snapshots**: The exact payload sent by the console is preserved for re-simulation on a dev site if needed.

## 3. Data Flow & Confirmation

The engine provides a dual-layer confirmation mechanism to ensure the Console App is always in sync:

### 3.1 Synchronous Response (Instant Feedback)
When the request finishes, the `process_transaction` API returns a JSON response:
```json
{
  "message": {
    "status": "success",
    "log_name": "MES-LOG-2024-0042",
    "results": {
      "step_1_wo": "MFG-WO-2024-00102",
      "step_2_jc": "MFG-JC-2024-05512",
      "step_3_se": "MAT-STE-2024-09921"
    }
  }
}
```
The Console App uses this to show a "Success" toast and transition the UI.

### 3.2 Asynchronous Persistence (Audit & Recovery)
A `MES Transaction Log` record is created for every request.
1.  **Initial State**: Created with status `In Progress` as soon as the payload is received.
2.  **Success State**: Updated with the final document IDs and status `Success` before the DB commit.
3.  **Failure State**: If any step fails, the log is updated with a `Failed` status and the Python `traceback`.

## 4. Error Handling & Rollback
The entire process is atomic. If `step_3_se` fails:
1. `frappe.db.rollback()` is called (erasing steps 1 and 2 from the DB).
2. The `MES Transaction Log` is updated to `Failed`.
3. An HTTP 500/400 (depending on error type) is returned to the Console with the error message.
