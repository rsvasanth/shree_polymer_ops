# Master Data Sync API - Complete Manufacturing Dependencies

Based on ERPNext manufacturing best practices research, the `sync_api.py` now provides comprehensive offline data for manufacturing operations.

## API Endpoints

### Main Bootstrap Endpoint
```python
@frappe.whitelist()
def get_console_bootstrap_data()
```
Returns all master data in one call for initial console setup.

## Data Categories

### 1. Items & BOMs
- **`get_items()`**: 25+ fields including batch settings, quality templates, BOMs, weights, tolerances
- **`get_item_groups()`**: Hierarchical item classification
- **`get_boms()`**: Active BOMs with warehouses, operations, process loss
- **`get_bom_items()`**: Raw material lists for BOMs
- **`get_item_details(item_code)`**: Complete item data including BOM explosion, operations, quality templates

### 2. Warehouses & Locations
- **`get_warehouses()`**: Hierarchical warehouse structure (Company → Plant → Raw/WIP/FG/Scrap)
- Supports multi-level stock tracking

### 3. Workstations & Operations
- **`get_workstations()`**: Production capacity, hour rates, working hours
- **`get_workstation_working_hours()`**: Shift timings
- **`get_operations()`**: Manufacturing operations master
- **`get_routing()`**: Operation sequences
- **`get_routing_operations()`**: Detailed routing with time/cost

### 4. Quality & Compliance
- **`get_quality_templates()`**: Quality inspection templates
- **`get_batch_settings()`**: Batch-enabled items with expiry/retention rules

### 5. UOMs & Conversions
- **`get_uoms()`**: Units of measure
- **`get_uom_conversions()`**: Conversion factors

### 6. Transactional Data
- **`get_open_work_orders()`**: In-progress/planned work orders
- **`get_open_delivery_notes()`**: Delivery notes ready for DCR

### 7. Stock Synchronization (New)
These endpoints support the **Hybrid Intelligent Sync** for real-time stock validation:
- **`get_full_stock_snapshot(warehouse_filters)`**: Full Item-Warehouse-Batch balances.
- **`get_stock_deltas(since_timestamp)`**: Incremental updates since last sync.
- **`get_batch_stock_details(barcode/batch_no)`**: Instant lookup for scanned barcodes.
- **`get_current_stock(item, warehouse, batch)`**: Real-time on-demand stock balance.

> [!NOTE]
> Stock calculation is performed via **Stock Ledger Entry (SLE) aggregation** to bypass `Bin` table limitations and provide true batch-level accuracy.

## Key Improvements

### Comprehensive Item Data
Now includes:
- Quality inspection requirements
- Alternative item allowances
- Sub-contracting flags
- Batch/serial number settings
- Weight and tolerance data
- Default warehouses and BOMs

### Manufacturing Workflow Support
Complete data for:
1. **Production Planning**: Sales Order → Production Plan → Work Order
2. **Shop Floor Execution**: Work Order → Job Cards → Stock Entries
3. **Quality Gates**: Quality Inspection Templates → Quality Inspections
4. **Material Flow**: BOM Explosion → Material Requests → Stock Transfers

### Hierarchical Data
- Item Groups (multi-level classification)
- Warehouses (Company/Plant/Department structure)
- Routing (operation sequences)

## Usage Example

```python
# Get all master data
data = frappe.call('shree_polymer_ops.sync_api.get_console_bootstrap_data')

# Console can now perform offline:
# - BOM explosions
# - Stock validations
# - Warehouse selections
# - Operation routing
# - Quality checks
# - Batch generation

# Get specific item details
item_data = frappe.call(
    'shree_polymer_ops.sync_api.get_item_details',
    item_code='FG-COMPOUND-A'
)
# Returns: item, bom, bom_items, operations, batch_settings, quality_template
```

## Data Volume Estimates
- Items: ~5,000
- BOMs: ~2,000  
- BOM Items: ~10,000
- Warehouses: ~500
- Workstations: ~200
- Operations: ~500
- Quality Templates: ~200
- UOMs: ~200

Total estimated payload: ~2-5 MB (depends on customizations)

## Offline Capabilities Enabled

With this data, the console can:
1. ✅ Validate scanned items without server lookup
2. ✅ Display BOM requirements instantly
3. ✅ Select warehouses with hierarchy visualization
4. ✅ Calculate material requirements offline
5. ✅ Pre-validate quality inspection requirements
6. ✅ Generate batches according to naming series
7. ✅ Convert UOMs for data entry
8. ✅ Show operation sequences for work orders
9. ✅ Display workstation availability
10. ✅ Queue transactions for background sync
