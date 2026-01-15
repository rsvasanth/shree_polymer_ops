## 1. Setup & Interaction Model

### 1.1 Initializing the React SPA
The Console App is a React Single Page Application (SPA) powered by **Doppio**. To initialize or reset the structure:

```bash
bench add-spa --app shree_polymer_console --name dashboard --framework react --typescript --tailwindcss
```

This will create a `dashboard/` directory within `shree_polymer_console`.

### 1.2 Remote API Communication
The Console App communicates with the Ops App via the `process_transaction` endpoint.

**Base URL**: `https://<ops-site-url>/api/method/shree_polymer_ops.shree_polymer_ops.api.process_transaction`

### 1.2 The Standard Payload
Every transaction from the Console must follow this JSON structure:

```json
{
  "process": "dcr_receipt",
  "data": {
    "doc_id": "CONSOLE-DCR-001",
    "warehouse": "U3-Store",
    "items": [...]
  },
  "sequence": [
    { "action": "create_work_order", "params": { "bom": "BOM-001" } },
    { "action": "submit_job_card", "params": { "employee": "EMP-01" } }
  ]
}
```

## 2. Implementation Rules

### 2.1 No Direct Stock Updates in UI
The Console App **must never** attempt to directly modify stock via API. It only "stages" the intention. The Ops App is the sole authority for stock ledger entries.

### 2.2 Error Recovery
*   **Console Backend**: If the Ops API returns an error, the Console must retain the document in a "Failed" or "Pending" state.
*   **Ops Backend**: Always use `frappe.db.rollback()` in the `except` block to ensure no partial "Zombie" documents are left in ERPNext.

### 2.3 Barcode Logic
*   **Input**: Use standard HID keyboard scanning in the React UI.
*   **Output**: Use a library like `react-barcode` or `bwip-js` for on-device label printing. Avoid fetching barcode images from the server.

## 3. Data Sync Guidelines (Master Data)
Use a background worker or a dedicated "Sync Service" in the Console Site to populate local mirror tables:
*   `Item` -> `Console Item`
*   `Warehouse` -> `Console Warehouse`

This ensures that even if the Ops Site is down, the operator can still "Prepare" a DCR receipt.
