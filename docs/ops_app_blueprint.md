# Blueprint: shree_polymer_ops (ERP Gateway)

This document serves as the final technical specification for the backend of the Shree Polymer MES refactoring.

## 1. Core Philosophy: The Generic Engine
The Ops app will NOT have hardcoded endpoints for "DCR" or "Production Entry". Instead, it will expose a **Generic Transaction Orchestrator** that executes sequences of predefined **Actions**.

## 2. Feature List

| Category | Feature | Description |
| :--- | :--- | :--- |
| **Orchestration** | **Generic Dispatcher** | Executes a list of actions (create, submit, update) in a single request. |
| **Integrity** | **Atomic Commits** | Full DB rollback if any step in a sequence fails. |
| **Dynamics** | **Placeholder Resolution** | Supports recursive binding of data between steps (e.g., uses ID from Step 1 in Step 2). |
| **Auditing** | **Unified Transaction Log** | A custom DocType `MES Transaction Log` to track every console request and its results. |
| **Sync** | **Resource-Based Pull** | High-performance APIs to fetch master data (Items, BOMs, Warehouses) for offline console use. |

## 3. Function Specification (`api.py`)

### 3.1 Transaction Orchestration
*   `@frappe.whitelist() process_transaction(payload: dict)` 
    *   *Entry point for the console.*
    *   Validates payload authentication and schema.
    *   Instantiates `TransactionEngine`.
*   `class TransactionEngine`:
    *   `execute()`: Loops through the payload sequence.
    *   `resolve_placeholders(data, context)`: Handles dynamic data injection.
    *   `create_log()` / `update_log()`: Manages the audit trail.

### 3.2 Action Registry
A library of internal functions that the Engine can call:
*   `actions.create_doc(doctype, data)`
*   `actions.submit_doc(doctype, name)`
*   `actions.update_doc(doctype, name, values)`
*   `actions.make_mapped_doc(source_fn, source_name, target_doctype)` (Wraps Frappe's `get_mapped_doc`)

### 3.3 Data Sync Services
*   `@frappe.whitelist() get_console_bootstrap_data()`
    *   Returns: `{ items: [], warehouses: [], workstations: [], open_dns: [] }`.
    *   Optimized for initial load and periodic sync.

## 4. Smart Tracking Logic
The engine will "smartly" link documents. 
1. The payload sends a `reference_name` (e.g., `DN-2024-001`).
2. Every document created (Work Order, Stock Entry) will be automatically tagged with this reference via the `MES Transaction Log`.
3. This allows the ERP to see exactly which Console scan generated which stack of documents.
