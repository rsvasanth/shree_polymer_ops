# -*- coding: utf-8 -*-
"""
Dynamic Process Mixing Payload Handler
Reads action sequence from Console Process Template instead of hardcoding
"""

import frappe
from frappe import _
import json

@frappe.whitelist()
def process_mixing_payload_dynamic(payload):
    """
    Process Mixing Process Entry payload using template-driven actions.
    
    This is the NEW approach where actions are read from Console Process Template
    instead of being hardcoded.
    
    Args:
        payload (dict): Mixing process data from console
        
    Returns:
        dict: Transaction result with created document references
    """
    if isinstance(payload, str):
        payload = json.loads(payload)
    
    # Extract process type from metadata
    process_type = payload.get('metadata', {}).get('process_type')
    process_code = payload.get('metadata', {}).get('process_code', 'MIXING_PROCESS')
    
    # Fetch the Console Process Template to get action sequence
    try:
        template = frappe.get_doc("Console Process Template", process_code)
    except frappe.DoesNotExistError:
        frappe.throw(_(f"Process template not found: {process_code}"))
    
    # Verify template is active
    if not template.is_active:
        frappe.throw(_(f"Process template is inactive: {process_code}"))
    
    # Build config context for placeholder resolution
    config = get_process_config("mixing")  # From site_config.json or DocType
    
    # Build TransactionEngine sequence from template actions
    sequence = []
    for action in template.actions:
        # Parse the payload template JSON
        payload_template = json.loads(action.payload_template) if action.payload_template else {}
        
        # Resolve placeholders in payload_template
        # {{work_order_data.item_to_manufacture}} -> value from payload
        # {{config.fg_warehouse}} -> value from config
        # {{create_work_order.name}} -> will be resolved by TransactionEngine
        
        step_config = {
            "step_id": action.action_id,
            "action": action.action_type,
            "params": {
                "doctype": action.target_doctype,
                **resolve_template_placeholders(payload_template, payload, config)
            }
        }
        
        sequence.append(step_config)
    
    # Create transaction payload for TransactionEngine
    reference_id = payload.get('reference_id')
    transaction_payload = {
        "metadata": {
            "process_name": f"{template.template_name} - {reference_id}",
            "reference_doctype": None,
            "reference_name": reference_id
        },
        "context": {
            **payload,  # Original payload
            "config": config  # Inject config
        },
        "sequence": sequence
    }
    
    # Execute via TransactionEngine
    from shree_polymer_ops.api import TransactionEngine
    engine = TransactionEngine(transaction_payload)
    return engine.execute()


def get_process_config(process_type):
    """
    Get process-specific configuration from site_config.json or DocType.
    
    Args:
        process_type: Process type (e.g., "mixing", "dcr")
        
    Returns:
        dict: Configuration with defaults
    """
    # Try to get from site_config.json first
    mes_config = frappe.get_site_config().get("mes_config", {})
    process_config = mes_config.get(process_type, {})
    
    # Apply defaults
    defaults = {
        "fg_warehouse": "Finished Goods - SPP",
        "wip_warehouse": "Work In Progress - SPP",
        "source_warehouse": "Stores - SPP",
        "operation": "Mixing",
        "workstation": "Mixing Station"
    }
    
    return {**defaults, **process_config}


def resolve_template_placeholders(template_dict, payload, config, current_step_results=None):
    """
    Resolve placeholders in template dictionary.
    
    Handles:
    - {{work_order_data.item_to_manufacture}} -> payload["work_order_data"]["item_to_manufacture"]
    - {{config.fg_warehouse}} -> config["fg_warehouse"]
    - {{create_work_order.name}} -> Keep as-is for TransactionEngine to resolve later
    - {{__build_stock_entry_items}} -> Call special function
    
    Args:
        template_dict: Template with placeholders
        payload: Console payload data
        config: Process configuration
        current_step_results: Results from previous steps (optional)
        
    Returns:
        dict: Resolved template
    """
    import re
    import copy
    
    resolved = copy.deepcopy(template_dict)
    
    def resolve_value(value):
        if not isinstance(value, str):
            return value
        
        # Pattern: {{path.to.field}}
        pattern = r'\{\{([^}]+)\}\}'
        matches = re.findall(pattern, value)
        
        for match in matches:
            parts = match.split('.')
            
            # Special functions
            if match.startswith('__'):
                # Keep as placeholder for TransactionEngine to handle
                continue
            
            # Check if it's referencing another step result
            if current_step_results and parts[0] in current_step_results:
                # Let TransactionEngine handle cross-step references
                continue
            
            # Try to resolve from payload
            if parts[0] in payload:
                try:
                    resolved_value = payload[parts[0]]
                    for part in parts[1:]:
                        resolved_value = resolved_value[part]
                    value = value.replace(f'{{{{{match}}}}}', str(resolved_value))
                except (KeyError, TypeError):
                    pass  # Keep placeholder if can't resolve
            
            # Try to resolve from config
            elif parts[0] == 'config' and len(parts) > 1:
                config_value = config.get(parts[1])
                if config_value is not None:
                    value = value.replace(f'{{{{{match}}}}}', str(config_value))
        
        return value
    
    # Recursively resolve all values
    for key, value in resolved.items():
        if isinstance(value, dict):
            resolved[key] = resolve_template_placeholders(value, payload, config, current_step_results)
        elif isinstance(value, list):
            resolved[key] = [
                resolve_template_placeholders(item, payload, config, current_step_results) if isinstance(item, dict)
                else resolve_value(item)
                for item in value
            ]
        else:
            resolved[key] = resolve_value(value)
    
    return resolved


# Example usage comparison:

"""
OLD APPROACH (Hardcoded in ops/api.py):

@frappe.whitelist()
def process_mixing_payload(payload):
    sequence = [
        {
            "step_id": "create_work_order",
            "action": "create_doc",
            "params": {
                "doctype": "Work Order",
                "production_item": payload.get("work_order_data", {}).get("item_to_manufacture"),
                "fg_warehouse": "Finished Goods - SPP",  # HARDCODED!
                ...
            }
        },
        ...
    ]
    # Execute


NEW APPROACH (Template-Driven):

@frappe.whitelist()
def process_mixing_payload_dynamic(payload):
    template = frappe.get_doc("Console Process Template", "MIXING_PROCESS")
    config = get_process_config("mixing")  # From site_config.json
    
    # Build sequence from template.actions
    for action in template.actions:
        # Read payload_template from database
        # Resolve placeholders
        # Execute
    
    # Same TransactionEngine execution


BENEFITS:
✅ Change workflows without code deployment
✅ Centralized configuration in database
✅ Reusable pattern for all processes
✅ Version control for business logic
✅ A/B testing different sequences
"""
