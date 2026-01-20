# Console Integration Architecture

**Document Version:** 2.0  
**Last Updated:** January 19, 2026  
**Status:** Active Implementation

---

## Overview

The `shree_polymer_console` app has evolved from a dynamic workflow system to a **specialized component-based architecture**. This document describes how the console integrates with the `shree_polymer_ops` app for transaction processing.

## Deployment Topology

The system runs on **two separate Frappe sites** within the same bench:

```mermaid
graph TB
    subgraph "Console Site: smartscreen.local"
        A[React SPA<br/>localhost:8081]
        B[shree_polymer_console<br/>Frappe App]
        C[Console Database<br/>Master Data Cache]
    end
    
    subgraph "Ops Site: spp15.local (ERPNext)"
        D[shree_polymer_ops<br/>Frappe App]
        E[ERPNext Core]
        F[Production DB<br/>Work Orders, Stock, etc.]
    end
    
    A -->|REST API| B
    B -->|Cross-Site API Call| D
    D -->|TransactionEngine| E
    E -->|CRUD| F
    
    style A fill:#3b82f6
    style B fill:#3b82f6  
    style D fill:#10b981
    style E fill:#10b981
```

### Site Responsibilities

**`smartscreen.local`** (Console Site)
- Standalone Frappe installation
- Runs `shree_polymer_console` app
- React frontend served at `http://localhost:8081/`
- Local master data cache (employees, items, BOMs)
- Offline-first capability

**`spp15.local`** (Ops Site) 
- Production ERPNext replica
- Runs `shree_polymer_ops` app
- Handles all ERPNext document creation
- Source of truth for transactional data
- Provides APIs for console integration

---

## Architecture Evolution

### Previous Model: Dynamic Workflow Player ❌
- Generic `WorkflowPlayer` component rendering UI from JSON metadata
- `StepRenderer` dynamically creating form fields
- Tightly coupled to process template structure

### Current Model: Specialized Components ✅
- Dedicated React component per process type (e.g., `MixingProcessEntry`)
- Custom UI/UX tailored to specific business requirements
- JSON payload generation for backend integration

---

## Component-Based Flow

```mermaid
sequenceDiagram
    autonumber
    participant Operator as Shop Floor Operator
    participant UI as Specialized Component<br/>(MixingProcessEntry)
    participant Registry as ProcessRegistry
    participant ConsoleAPI as console/api.py
    participant OpsAPI as ops/api.py
    participant Engine as TransactionEngine
    participant ERP as ERPNext

    Operator->>UI: Navigate to Process
    UI->>Registry: Load Component
    Registry-->>UI: Return MixingProcessEntry
    
    Operator->>UI: Fill Form (time, operator, items)
    UI->>ConsoleAPI: validate_operator_role()
    ConsoleAPI-->>UI: ✅ Valid
    
    UI->>ConsoleAPI: get_bom_for_produced_item()
    ConsoleAPI-->>UI: BOM + Items
    
    Operator->>UI: Scan Barcodes
    UI->>ConsoleAPI: validate_rm_barcode()
    ConsoleAPI-->>UI: ✅ Stock Details
    
    Operator->>UI: Submit Process
    UI->>ConsoleAPI: submit_mixing_process(payload)
    
    activate ConsoleAPI
    ConsoleAPI->>OpsAPI: process_mixing_payload(payload)
    activate OpsAPI
    
    OpsAPI->>Engine: Execute Transaction Sequence
    activate Engine
    Engine->>ERP: Create Work Order
    Engine->>ERP: Create Job Card
    Engine->>ERP: Create Stock Entry (Manufacture)
    Engine-->>OpsAPI: ✅ Documents Created
    deactivate Engine
    
    OpsAPI-->>ConsoleAPI: Success + Doc IDs
    deactivate OpsAPI
    ConsoleAPI-->>UI: Success
    deactivate ConsoleAPI
    
    UI-->>Operator: ✅ Process Complete
```

---

## Integration Contract: JSON Payload

### Payload Structure

Each specialized component generates a structured JSON payload containing all data required for document creation:

```json
{
  "reference_id": "1737284520123",
  "metadata": {
    "process_type": "Mixing",
    "entry_role": "Mixing Operator",
    "produced_item": "COMPOUND-001"
  },
  "work_order_data": {
    "item_to_manufacture": "COMPOUND-001",
    "qty_to_manufacture": 100.5,
    "bom_no": "BOM-COMPOUND-001",
    "planned_start_date": "2026-01-19 10:30:00",
    "reference_id": "1737284520123",
    "duration": 45
  },
  "job_card_data": {
    "employee_code": "EMP-001",
    "completed_qty": 100.5,
    "start_time": "2026-01-19 10:30:00",
    "end_time": "2026-01-19 11:15:00"
  },
  "stock_entry_data": {
    "posting_date": "2026-01-19",
    "posting_time": "11:15:00",
    "fg_item": "COMPOUND-001",
    "fg_qty": 100.5,
    "consumption_items": [
      {
        "item_code": "RM-RESIN-001",
        "qty": 80.0,
        "batch_no": "BATCH-2026-001",
        "spp_batch_no": "SPP-BATCH-2026-001",
        "barcode": "BC-2026-001"
      },
      {
        "item_code": "RM-ADDITIVE-002",
        "qty": 20.5,
        "batch_no": "BATCH-2026-002",
        "spp_batch_no": "SPP-BATCH-2026-002",
        "barcode": "BC-2026-002"
      }
    ]
  }
}
```

### Payload Principles

1. **Complete Data**: Include all fields needed for document creation
2. **Idempotent Reference**: `reference_id` ensures duplicate detection
3. **Typed Sections**: Separate data blocks for each ERPNext DocType
4. **Metadata Context**: Process type and role for logging/auditing

---

## Console App Responsibilities

### 1. Data Collection
- User input validation (dates, quantities, operator IDs)
- Barcode scanning and stock verification
- BOM lookups and availability checks

### 2. Business Logic
- Role-based access control
- Item group filtering
- Consumed vs. produced quantity calculations
- Duration tracking

### 3. Payload Generation
- Structured JSON assembly
- Reference ID generation (timestamp-based)
- Field mapping to ERPNext DocType structure

### 4. API Communication
- RESTful calls to `console/api.py`
- Error handling and user feedback
- Retry logic for network issues

---

## Ops App Responsibilities

### 1. Payload Reception (`console/api.py`)

#### Current Implementation (Same-Site)
```python
@frappe.whitelist()
def submit_mixing_process(payload):
    """
    Console app endpoint to forward mixing payload to ops app.
    Works when both apps are on the same site (development).
    """
    try:
        ops_module = frappe.get_attr("shree_polymer_ops.api.process_mixing_payload")
        result = ops_module(payload)
        return result
    except ImportError:
        # Ops app not installed, graceful degradation
        frappe.log_error("Ops app not found")
        return {"status": "Error", "message": "Backend processing unavailable"}
```

#### Production Implementation (Cross-Site)
```python
import requests
import frappe
from frappe import _

@frappe.whitelist()
def submit_mixing_process(payload):
    """
    Console app endpoint to forward mixing payload to ops site.
    Makes cross-site HTTP call to spp15.local.
    """
    # Get ops site configuration
    ops_site_url = frappe.get_site_config().get("ops_site_url", "http://spp15.local")
    ops_api_key = frappe.get_site_config().get("ops_api_key")
    ops_api_secret = frappe.get_site_config().get("ops_api_secret")
    
    if not ops_api_key or not ops_api_secret:
        frappe.log_error("Ops site credentials not configured")
        return {"status": "Error", "message": "Integration not configured"}
    
    try:
        # Make authenticated request to ops site
        response = requests.post(
            f"{ops_site_url}/api/method/shree_polymer_ops.api.process_mixing_payload",
            headers={
                "Authorization": f"token {ops_api_key}:{ops_api_secret}"
            },
            json={"payload": payload},
            timeout=30
        )
        
        response.raise_for_status()
        result = response.json()
        
        # Log transaction for audit
        frappe.get_doc({
            "doctype": "Console Transaction Log",
            "reference_id": payload.get("reference_id"),
            "process_type": payload.get("metadata", {}).get("process_type"),
            "status": result.get("status"),
            "ops_response": frappe.as_json(result)
        }).insert(ignore_permissions=True)
        
        return result
        
    except requests.exceptions.RequestException as e:
        frappe.log_error(f"Cross-site API call failed: {str(e)}")
        return {"status": "Error", "message": "Unable to reach ops site"}
```

#### Configuration (`site_config.json` on smartscreen.local)
```json
{
  "ops_site_url": "http://spp15.local",
  "ops_api_key": "<generated_api_key>",
  "ops_api_secret": "<generated_api_secret>"
}
```

### 2. Payload Processing (`ops/api.py`)

```python
@frappe.whitelist()
def process_mixing_payload(payload):
    """
    Converts console JSON payload into TransactionEngine sequence.
    Creates Work Order → Job Card → Stock Entry atomically.
    """
    sequence = [
        {
            "step_id": "create_work_order",
            "action": "create_doc",
            "doctype": "Work Order",
            "params": {
                "item": payload["work_order_data"]["item_to_manufacture"],
                "qty": payload["work_order_data"]["qty_to_manufacture"],
                # ... mappings from payload to ERPNext fields
            }
        },
        # ... job card and stock entry steps
    ]
    
    engine = TransactionEngine(sequence)
    result = engine.execute()
    return result
```

### 3. Transaction Safety

- **Atomicity**: All documents created in single DB transaction
- **Rollback**: Any failure rolls back entire sequence
- **Idempotency**: Duplicate `reference_id` detection
- **Logging**: Full audit trail via `MES Transaction Log`

---

## Process Registry Pattern

### Registration

Each specialized component is registered in `processRegistry.tsx`:

```typescript
const PROCESS_COMPONENTS: Record<string, ComponentType<ProcessComponentProps>> = {
  'MixingProcessEntry': MixingProcessEntry,
  'DCREntry': DCREntry,  // Future
  'QualityCheckEntry': QualityCheckEntry,  // Future
};
```

### Dynamic Loading

The `ProcessComponentLoader` maps process codes to components:

```typescript
const processToComponentMap = {
  'MIXING_PROCESS': 'MixingProcessEntry',
  'DCR_PROCESS': 'DCREntry',
};

const componentName = processToComponentMap[processCode];
const ProcessComponent = getProcessComponent(componentName);
```

### Fallback Handling

If no component exists for a process code, a fallback error component is shown guiding developers to create a specialized component.

---

## Adding a New Process

### Step 1: Create Specialized Component

```tsx
// src/components/processes/DCREntry.tsx
export function DCREntry({ processCode, onComplete, onCancel }: ProcessComponentProps) {
  // Build DCR-specific UI
  // Generate DCR payload
  // Call submit_dcr_process() API
}
```

### Step 2: Register in ProcessRegistry

```typescript
const PROCESS_COMPONENTS = {
  'MixingProcessEntry': MixingProcessEntry,
  'DCREntry': DCREntry,  // Add new component
};
```

### Step 3: Update App.tsx Mapping

```typescript
const processToComponentMap = {
  'MIXING_PROCESS': 'MixingProcessEntry',
  'DCR_PROCESS': 'DCREntry',  // Add mapping
};
```

### Step 4: Add Sidebar Menu

```typescript
{
  title: "DCR Receipt",
  url: "/dcr",
}

// Handle navigation
if (url === '/dcr') {
  onNavigate?.('process', 'DCR_PROCESS')
}
```

### Step 5: Create Ops Processor

```python
# ops/api.py
@frappe.whitelist()
def process_dcr_payload(payload):
    # Convert payload to TransactionEngine sequence
    # Map to Delivery Note, Stock Entry, SPP Batch
    pass
```

### Step 6: Create Console Bridge

```python
# console/api.py
@frappe.whitelist()
def submit_dcr_process(payload):
    return frappe.get_attr("shree_polymer_ops.api.process_dcr_payload")(payload)
```

---

## Key Design Principles

### 1. Separation of Concerns
- **Console**: UI/UX and data collection
- **Ops**: Business logic and ERP orchestration

### 2. Contract-Based Integration
- Well-defined JSON payload structure
- Versioned API endpoints
- Backward compatibility considerations

### 3. Fail-Safe Operation
- Graceful degradation if ops app unavailable
- Client-side validation before submission
- Server-side validation before commit

### 4. Extensibility
- Easy to add new process types
- Minimal code changes for new components
- Registry pattern for dynamic loading

---

## Migration from Old System

### Removed Components
- ❌ `WorkflowPlayer.tsx` - Generic dynamic renderer
- ❌ `StepRenderer.tsx` - Field-level dynamic renderer
- ❌ `useProcessTemplate` - Metadata-driven hook
- ❌ `types/workflow.ts` - Legacy type definitions

### Current Architecture
- ✅ Specialized components per process
- ✅ ProcessRegistry for component routing
- ✅ JSON payload integration pattern
- ✅ Simplified database-to-UI mapping

---

## Future Enhancements

1. **Process Template Integration**: Re-introduce database-driven component lookup once migrations are applied
2. **Offline Queue**: Buffer payloads when ops app is unreachable
3. **Real-time Validation**: WebSocket-based stock availability checks
4. **Batch Operations**: Support for multi-item submissions
5. **Advanced Error Recovery**: Partial rollback and retry mechanisms

---

## Related Documentation

- [System Audit](file:///../brain/3a526a12-59e7-4fd9-a0ca-fa1826b54f2d/system_audit.md) - Current state analysis
- [Walkthrough](file:///../brain/3a526a12-59e7-4fd9-a0ca-fa1826b54f2d/walkthrough.md) - Implementation details
- [Ops Engine Spec](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/ops_engine_spec.md) - TransactionEngine details
- [Architecture Design](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/architecture_design.md) - High-level system design
