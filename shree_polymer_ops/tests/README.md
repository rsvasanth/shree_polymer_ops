# Running Tests for shree_polymer_ops

This guide explains how to run the unit tests for the Generic Transaction Engine and Master Data Sync APIs.

## Test Files

- **`tests/test_transaction_engine.py`**: Tests for the Generic Transaction Engine
- **`tests/test_sync_api.py`**: Tests for Master Data Sync APIs

## Running Tests

### Run All Tests
```bash
bench --site spp15.local run-tests shree_polymer_ops
```

### Run Specific Test Module
```bash
# Test Transaction Engine only
bench --site spp15.local run-tests shree_polymer_ops.tests.test_transaction_engine

# Test Sync API only
bench --site spp15.local run-tests shree_polymer_ops.tests.test_sync_api
```

### Run Specific Test Class
```bash
bench --site spp15.local run-tests shree_polymer_ops.tests.test_transaction_engine.TestTransactionEngine
```

### Run Specific Test Method
```bash
bench --site spp15.local run-tests shree_polymer_ops.tests.test_transaction_engine.TestTransactionEngine.test_placeholder_resolution
```

### Run in Verbose Mode
```bash
bench --site spp15.local run-tests shree_polymer_ops --verbose
```

## Test Coverage

### Transaction Engine Tests (`test_transaction_engine.py`)

1. **test_simple_create_action**: Tests basic document creation
2. **test_placeholder_resolution**: Tests `{{step_id.field}}` syntax
3. **test_submit_action**: Tests document submission
4. **test_update_action**: Tests field updates
5. **test_atomic_rollback_on_error**: Tests full transaction rollback on failure
6. **test_idempotency_check**: Tests duplicate transaction prevention
7. **test_retry_failed_transaction**: Tests retry mechanism

### Sync API Tests (`test_sync_api.py`)

1. **test_get_items**: Tests item fetching with manufacturing fields
2. **test_get_boms**: Tests BOM retrieval
3. **test_get_warehouses**: Tests warehouse hierarchy
4. **test_get_workstations**: Tests workstation data
5. **test_get_console_bootstrap_data**: Tests main bootstrap endpoint
6. **test_get_item_details**: Tests detailed item data API
7. **test_item_fields_completeness**: Tests critical field presence
8. **test_api_rate_limits**: Tests record limits

## Test Fixtures

Tests automatically create required fixtures:
- Test company: "Shree Polymer Products"
- Test item group: "Products"  
- Test warehouse: "Stores - SPP"
- Test items as needed

All fixtures are cleaned up via `frappe.db.rollback()` after each test.

## Continuous Integration

For CI/CD pipelines:
```bash
# Run in parallel (useful for large test suites)
bench --site spp15.local run-parallel-tests --build-id 1 --total-builds 2
```

## Troubleshooting

### Test Failures
If tests fail, check:
1. Site services are running (`bench start`)
2. Migrations are up to date (`bench --site spp15.local migrate`)
3. Required DocTypes exist (MES Transaction Log, etc.)

### Database State
Tests use transactions and rollback automatically. If you encounter state issues:
```bash
bench --site spp15.local mariadb
# Manually inspect/clean test data
```

## Writing New Tests

Follow Frappe's unittest conventions:
1. Inherit from `unittest.TestCase`
2. Use `setUpClass` for fixtures, `setUp`/`tearDown` for per-test setup
3. Use `frappe.db.rollback()` in `tearDown` for isolation
4. Name test files with `test_` prefix
5. Place in `shree_polymer_ops/tests/` directory
