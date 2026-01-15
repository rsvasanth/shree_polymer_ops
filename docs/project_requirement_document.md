# Project Requirement Document (PRD): Shree Polymer MES Refactoring

## 1. Executive Summary
The goal is to refactor the monolithic `shree_polymer_custom_app` into two specialized applications—`shree_polymer_console` and `shree_polymer_ops`—to address critical performance bottlenecks, network instability on the shop floor, and technical debt.

## 2. Business Drivers
*   **Network Instability**: The current system requires a constant connection to the ERP. Any network glitch halts production scanning.
*   **Performance Latency**: High-volume scanning operations (DCR, Moulding) suffer from slow ERP lookup times, reducing throughput.
*   **Maintenance Overhead**: The monolithic structure makes updates risky and deployment complex.

## 3. User Personas
### 3.1 The Shop Floor Operator (Ravi)
*   **Goals**: Scan barcodes quickly, see immediate feedback, and complete production entries with zero lag.
*   **Pain Points**: Waiting for "spinning loaders" during busy shifts; losing data when Wi-Fi drops.
*   **Needs**: Offline support, large touch-friendly UI, and instant local validation.

### 3.2 The Plant Supervisor (Anjali)
*   **Goals**: Ensure data integrity, track production delays, and audit transactions.
*   **Pain Points**: Ghost entries in ERP; difficulty tracing errors to specific scans.
*   **Needs**: Comprehensive transaction logs, atomic operations, and real-time dashboard visibility.

## 4. Success Metrics
*   **Scan-to-Feedback Latency**: < 100ms for local lookups.
*   **Transaction Reliability**: 100% atomicity (zero partial ERP documents).
*   **Downtime Resistance**: Zero production halts during Wi-Fi outages (multi-hour offline buffering).

## 5. Functional Requirements

### 5.1 shree_polymer_console (The "Edge" App)
*   **Framework**: Built using **Doppio** (React + Vite + TailwindCSS).
*   **Offline Mode**: Operators must be able to scan and stage data even when the ERP connection is intermittent.
*   **Local Master Data**: The app must maintain a local cache of `Items`, `Warehouses`, and `BOMs` for instant validation.
*   **Scanning Workflows**:
    *   **DCR**: Scan inbound barcodes, validate against local cache, and stage for submission.
    *   **Moulding**: Capture production entries, lifts, and weights.
*   **Barcode Printing**: Support client-side barcode generation and printing to industrial label printers.

### 5.2 shree_polymer_ops (The "Core" App)
*   **Transaction Gateway**: Provide a secure API to receive staged transaction payloads from the Console App.
*   **ERP Orchestration**: Automatically handle the creation and submission of:
    *   `Work Orders`, `Job Cards`, and `Stock Entries`.
*   **Generic Engine**: A metadata-driven engine to execute multistep sequences atomically.
*   **Data Integrity**: Ensure all ERP operations are atomic (all-or-nothing).

## 6. Technical Requirements
### 6.1 Integration Layer
*   **API Protocol**: REST/JSON.
*   **Authentication**: Secure token-based access from Console to Ops site.
*   **Payload Structure**: Standardized format for all MES transactions.

### 6.2 Performance
*   **Local Query**: Console UI lookups must happen in < 100ms using local DB.
*   **Sync Frequency**: Master data should sync every 60 minutes or on-demand.
