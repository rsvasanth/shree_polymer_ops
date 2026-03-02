# Stock Synchronization Architecture

## Overview

The stock synchronization architecture between the **Shree Polymer Ops** Server and the **Shree Polymer Console** (Smart Client) has been completely redesigned. The previous architecture relied on periodically querying massive `Stock Ledger Entry` tables, which frequently caused `504 Gateway Time-out` errors on the Ops server due to the high volume of calculations required per request.

To resolve this, we implemented a robust, offline-capable **Cursor-Based Event Sourcing** architecture. This document outlines the technical details of the new implementation for developers.

---

## 🏗️ Three-Layered Synchronization Strategy

The system now operates on a three-tiered approach to ensure absolute data consistency across unreliable network boundaries:

### Layer 1: Real-Time Transaction Response (Cache Hot-Swapping)
When the Console submits a successful transaction (like a Stock Entry) to the Ops server, the Ops server immediately processes the ledger entries and returns the strictly updated stock balances. The Console parses this response and directly updates its local `Console Stock Cache`. 
* **Benefit:** Immediate feedback; offline caching remains instantly synced without waiting for background jobs.

### Layer 2: Cursor-Based Event Sourcing Sync (Delta Pulls)
This is the primary background mechanism. The Ops server maintains a fast, append-only log of stock changes (`Stock Sync Event`). The Console tracks the last event it successfully processed (`last_synced_event_id`). Every 30 seconds, the Console asks the Ops server for any events that occurred *after* its cursor.
* **Benefit:** Extremely fast; eliminates timeouts; gracefully handles offline periods by simply picking up where it left off.

### Layer 3: Full Stock Snapshot (Source of Truth)
A scheduled daily recovery mechanism. The Console completely flushes its local stock cache and requests a massive, chunked snapshot of all absolute stock balances from the Ops server.
* **Benefit:** Cures any drift or discrepancy that might accumulate over time.

---

## 🛠️ Implementation Details (Ops Server)

### 1. `Stock Sync Event` (New Doctype)
A lightweight, heavily indexed internal Doctype designed strictly as an append-only event log.
* **Key Fields:** `Event ID` (Name), `Item Code`, `Warehouse`, `Batch No`, `Barcode`, `SPP Batch No`, `Available Qty`.
* **Behavior:** Once generated, these records are never edited.

### 2. Event Emitters (Hooks)
* **File:** `shree_polymer_ops/sync_hooks.py` & `shree_polymer_ops/sync_api.py`
* **Trigger:** An `after_insert` hook is attached to `Stock Ledger Entry`.
* **Logic:** When a stock ledger entry is inserted, a short-lived asynchronous background job (`process_stock_sync_event`) calculates the absolute physical balance for that specific Item/Warehouse/Batch combination and appends a corresponding `Stock Sync Event` record.

### 3. API Enhancements (`get_stock_deltas`)
* **File:** `shree_polymer_ops/sync_api.py`
* **Logic:** Accepts `last_event_id` and heavily filtered `warehouse` arrays. Instead of scanning `Stock Ledger Entry`, it performs a wildly fast indexed query: `SELECT * FROM tabStock Sync Event WHERE name > {last_event_id}`.

---

## 🛠️ Implementation Details (Console Client)

### 1. Cursor Tracking
* **Location:** `Console Sync Configuration` (Single Doctype)
* **Field:** `last_synced_event_id` (Integer). This is the "bookmark" indicating the last event the console successfully ingested.

### 2. Delta Processing (`sync_stock_deltas`)
* **File:** `shree_polymer_console/stock_sync.py`
* **Logic:**
  1. Reads `last_synced_event_id` (e.g., `150`).
  2. Calls `get_stock_deltas(150)` on the Ops server.
  3. Iterates over the returned array of events.
  4. Manually constructs a deterministic Primary Key (`{item_code}-{warehouse}-{batch_no}`) to safely `insert` or `update` records in the `Console Stock Cache`.
  5. If successful, updates `last_synced_event_id` using `frappe.db.set_single_value()` to persist the new cursor state.

### 3. Snapshot Alignment (`sync_stock_snapshot`)
* **File:** `shree_polymer_console/stock_sync.py`
* **Logic:** The `get_smart_stock_snapshot` API on the Ops server was modified to return the system's overall `latest_event_id` alongside the massive data dump. When the Console finishes assembling the snapshot chunks, it forcibly resets its local `last_synced_event_id` cursor to that exact metric, ensuring perfect alignment when the Delta sync resumes.

---

## 📝 Developer Notes & Best Practices

1. **Never directly edit `Console Stock Cache`:** It is a reactive mirror. If counts are wrong, they must be fixed on the Ops server via standard ERPNext stock entries.
2. **Deterministic Primary Keys:** The Console cache strictly uses `{item_code}-{warehouse}-{batch_no}` for `name`. If modifying cache logic, rely on `frappe.db.exists()` checking instead of generic property lookups to avoid `IntegrityError` duplicate inserts.
3. **Single Value Updates:** When updating `Console Sync Configuration` programmatically, always use `frappe.db.set_single_value()`. Using `set_value()` with `None` as the docname fails silently.
4. **Resyncing a Device:** If a tablet is severely corrupted or stuck, you can force a hard reset by manually clearing the `Console Stock Cache` and resetting `last_synced_event_id` to `0` inside the `Console Sync Configuration` interface, then triggering the "Smart Stock Snapshot" job.
