# Architecture Design: Shree Polymer MES Refactoring

This document outlines the architectural split of the legacy `shree_polymer_custom_app` into two focused applications: `shree_polymer_console` and `shree_polymer_ops`.

## High-Level System Architecture

The system is divided into two distinct Frappe sites to isolate operator-facing tasks from core ERP operations.

```mermaid
graph TD
    subgraph "Console Site (Operator UI)"
        A["React SPA (shree_polymer_console)"]
        B["Local Frappe DB (Metadata/Cache)"]
    end

    subgraph "Ops Site (ERP Backend)"
        C["ERPNext"]
        D["shree_polymer_ops (Gateway)"]
        E["Main ERP DB"]
    end

    A <-->|REST API / Socket.io| D
    D <--> C
    B --- B1["Offline Sync Storage"]
```

## Data Synchronization Strategy

### 1. Master Data (Pull Strategy)
Master data resides in the **Ops Site**. The **Console Site** syncs this data locally using a low-latency "Pull" mechanism.
*   **Local Caching**: Data is stored in a local indexed storage (e.g., PouchDB / SQLite) within the Console environment.
*   **Delta Updates**: Only changed records are synced to minimize bandwidth.

### 2. Transactional Data (Buffered Push)
Transactional entries are captured in the **Console App**. 
*   **Offline First**: Transactions are written to a local "Scan Queue" immediately.
*   **Background Sync**: A background worker attempts to push queued payloads to the Ops Gateway.
*   **Retry Logic**: Exponential backoff for network-related failures.

### 3. Stock Synchronization (Hybrid Intelligent Sync)
For real-time stock availability during manufacturing scans, the system uses a hybrid approach:
*   **Full Snapshot**: Periodic refresh of all stock balances (30 mins).
*   **Delta Sync**: Real-time push/pull of stock changes (30 seconds).
*   **On-Demand Lookup**: Direct API call for critical validations during scanning.
*   **SLE Aggregation**: Calculation logic uses `tabStock Ledger Entry` for absolute accuracy.

## Security Model

> [!IMPORTANT]
> **Mutual Authentication**: The Console App must present a valid API Key/Token to the Ops Site. 
> **Role-Based Access**: The Ops Gateway enforces that the authenticated "Console User" has the appropriate permissions for the requested process (e.g., DCR).

## Delivery Challan Receipt (DCR) Flowchart
... [Sequence diagram remains mostly the same, but with added sync steps] ...

The DCR process involves receiving master batches or compounds from an external/internal mixing center.

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator (Console App)
    participant CA as Console backend (Local Site)
    participant OA as Ops App (ERP Site)
    participant ERP as ERPNext (Core)

    Op->>CA: Get Open Delivery Notes
    CA->>OA: fetch_open_dns()
    OA->>ERP: Query Delivery Notes
    ERP-->>OA: List of DNs
    OA-->>CA: List of DNs
    CA-->>Op: Display DN List

    Op->>Op: Scan Barcodes
    Op->>CA: Validate Scan
    Note right of CA: Checks local cache for item/qty

    Op->>Op: Click Submit
    Op->>OA: POST /api/process_transaction (DCR Payload)
    
    activate OA
    OA->>ERP: Atomic Transaction Start
    OA->>ERP: Validate Stock/Status
    OA->>ERP: Create Work Order (MFG-WO)
    OA->>ERP: Create & Submit Job Card
    OA->>ERP: Create & Submit Stock Entry (Manufacture)
    OA->>ERP: Create SPP Batch Serial & Barcode
    OA->>ERP: Update Delivery Note Status
    OA->>ERP: Atomic Transaction Commit
    deactivate OA

    OA-->>Op: Success Notification & Batch IDs
    Op->>Op: Print New Barcode (Client Side)
```

## Technical Components

### Console App (shree_polymer_console)
*   **Frontend**: React (Vite) + Shadcn UI + Tailwind.
*   **State Management**: React Query (for API caching and sync).
*   **Barcode**: Client-side generation (JS) for immediate printing.

### Ops App (shree_polymer_ops)
*   **API Gateway**: Whitelisted Python functions to receive payloads.
*   **Orchestrator**: Logic to sequentially create ERPNext documents.
*   **Validation Engine**: Secondary server-side checks before ERP commit.

## Critical Considerations

> [!IMPORTANT]
> **Data Atomicity**: All ERP documents (WO, JC, SE) must be created within a single database transaction. If any step fails, the entire sequence must rollback to prevent partial entries in ERPNext.

> [!WARNING]
> **Offline Sync**: If an operator submits while offline, the payload must be queued locally. The Ops App must handle potential "Conflict Detection" if the same batch is processed twice.
