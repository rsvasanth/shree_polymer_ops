# Cross-Site Stock Sync Configuration Guide

This guide explains how to configure cross-site stock synchronization between the console site and ops site.

## Setup Overview

- **Console Site**: `smartscreen.local` (front-end, stock cache)
- **Ops Site**: `spp15.local` (ERPNext, stock source of truth)

## Step 1: Generate API Credentials on Ops Site

On `spp15.local`, create an API user:

```bash
# Login to spp15.local desk
# Go to: User > New User
# Username: stock_sync_user
# Role: System Manager (or custom role with stock read permissions)

# Generate API Key:
# User form > API Access > Generate Keys
# This creates api_key and api_secret
```

Alternatively, via console:

```python
# On spp15.local console
user = frappe.get_doc("User", "stock_sync_user@example.com")
api_key = frappe.generate_hash(length=15)
api_secret = frappe.generate_hash(length=15)

user.api_key = api_key
user.api_secret = api_secret
user.save()

print(f"API Key: {api_key}")
print(f"API Secret: {api_secret}")
```

## Step 2: Configure Console Site

The preferred way to configure the sync is via the Desk UI.

### Method A: UI Configuration (Recommended)

1.  Log in to the **Console Site** Desk (`smartscreen.local`).
2.  Search for **Console Stock Settings**.
3.  Fill in the following details:
    - **Enable Stock Sync**: Check this box.
    - **Ops Site URL**: The base URL of your ERPNext site (e.g., `http://spp15.local`).
    - **Ops API Key**: The API Key generated in Step 1.
    - **Ops API Secret**: The API Secret generated in Step 1.
4.  Set the **Sync Intervals** (defaults are 30 mins for full sync, 30 secs for delta).
5.  Save the record.

### Method B: site_config.json (Alternative)

If you need to configure via CLI (e.g., for automated deployments), you can add these keys to `site_config.json` on `smartscreen.local`:

```json
{
  "ops_site_url": "http://spp15.local:8000",
  "ops_api_key": "<api_key>",
  "ops_api_secret": "<api_secret>"
}
```

> [!NOTE]
> The `Console Stock Settings` DocType takes precedence over `site_config.json`.

**Important**: 
- Use `http://spp15.local:8000` for local bench setup
- Use `https://your-production-domain.com` for production
- Ensure the ops site is accessible from console site network

## Step 3: Test Connection

From `smartscreen.local` console:

```python
import frappe
from shree_polymer_console.shree_polymer_console.stock_sync import call_ops_api

# Test API call
try:
    result = call_ops_api("shree_polymer_ops.sync_api.get_full_stock_snapshot")
    print(f"✅ Success! Received {result['record_count']} stock records")
except Exception as e:
    print(f"❌ Error: {str(e)}")
```

## Step 4: Verify Sync

Trigger a full sync:

```python
from shree_polymer_console.shree_polymer_console.stock_sync import trigger_full_sync

result = trigger_full_sync()
print(result)

# Check synced data
cache_count = frappe.db.count("Console Stock Cache")
print(f"Cached stock records: {cache_count}")

# View sync logs
logs = frappe.get_all(
    "Stock Sync Log",
    fields=["sync_type", "status", "record_count", "sync_timestamp"],
    limit=5,
    order_by="creation desc"
)
for log in logs:
    print(f"{log.sync_type}: {log.status} - {log.record_count} records at {log.sync_timestamp}")
```

## Automatic Sync Behavior

Once configured, the system automatically:

1. **Delta Sync**: Every 30 seconds
   - Checks Stock Ledger Entry for changes
   - Updates only changed records
   - Low bandwidth (~50-500KB)

2. **Full Snapshot**: Every 30 minutes
   - Complete refresh as safety net
   - Prevents data drift
   - Higher bandwidth (~2-5MB)

## Fallback: Same-Site Mode

If ops app is installed on same site (development/testing):

- System automatically detects `shree_polymer_ops` in installed apps
- Uses `frappe.call()` instead of HTTP
- No configuration needed
- Faster (no HTTP overhead)

## Troubleshooting

### Error: "Ops site not configured"
- Check `site_config.json` has all three keys
- Restart bench: `bench restart`

### Error: "Connection error to ops site"
- Verify ops site URL is correct and accessible
- Check if ops site is running: `curl http://spp15.local:8000`
- Check firewall/network settings

### Error: "HTTP 401 Unauthorized"
- API credentials are invalid
- Regenerate API key/secret on ops site
- Update `site_config.json`

### Error: "HTTP 404 Not Found"
- Ops app not installed on ops site
- Install: `bench --site spp15.local install-app shree_polymer_ops`
- Migrate: `bench --site spp15.local migrate`

### Sync showing 0 records
- Ops site has no stock data
- Run a stock transaction on `spp15.local` to create data
- Verify: `SELECT COUNT(*) FROM \`tabBin\` WHERE actual_qty > 0;`

## Security Considerations

1. **API Credentials**: Store securely in `site_config.json` (not in code)
2. **HTTPS**: Use HTTPS in production for encrypted communication
3. **IP Whitelisting**: Restrict API access to console site IP
4. **Role Permissions**: Create dedicated role with minimal stock read permissions

## Performance Tuning

### Reduce Sync Frequency (Lower Server Load)

Edit `hooks.py`:

```python
scheduler_events = {
    "cron": {
        # Delta sync every 60 seconds instead of 30
        "*/60 * * * * *": [
            "shree_polymer_console.shree_polymer_console.stock_sync.sync_stock_deltas"
        ],
        # Full snapshot every hour instead of 30 minutes
        "0 * * * *": [
            "shree_polymer_console.shree_polymer_console.stock_sync.sync_stock_snapshot"
        ]
    }
}
```

### Warehouse Filtering (Reduce Payload Size)

Pass warehouse filters to reduce data:

```python
# In stock_sync.py, modify call_ops_api call:
snapshot = call_ops_api(
    "shree_polymer_ops.sync_api.get_full_stock_snapshot",
    warehouse_filters=["U3-Store - SPP INDIA", "U3-WIP - SPP INDIA"]
)
```

## Monitoring

### Check Sync Health

```python
from shree_polymer_console.shree_polymer_console.stock_sync import get_sync_status

status = get_sync_status()
print(status)
# {
#   "latest_sync": {...},
#   "cached_records": 1234,
#   "cache_status": "healthy"
# }
```

### View Recent Errors

```python
failed_logs = frappe.get_all(
    "Stock Sync Log",
    filters={"status": "Failed"},
    fields=["*"],
    limit=10,
    order_by="creation desc"
)
for log in failed_logs:
    print(f"{log.sync_type} failed at {log.sync_timestamp}")
    print(f"Error: {log.error_message}\n")
```
