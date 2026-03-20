import frappe
import json
import time
from shree_polymer_ops.api import process_transaction

def run():
    new_ref_id = str(int(time.time() * 1000))
    
    payload = {
        "metadata": {
            "process_name": f"Mixing Process Test - {new_ref_id}",
            "reference_doctype": None,
            "reference_name": new_ref_id
        },
        "context": {
            "reference_id": new_ref_id,
            "run_as": "Administrator",
            "submitted_by": "Administrator",
            "metadata": {
                "item_group": "Master Batch",
                "process_code": "MIXING_PROCESS",
                "process_type": "Mixing Process",
                "produced_item": "MB_6060"
            },
            "config": {
                "company": "Shree Polymer Products",
                "source_warehouse": "U3-Store - SPP INDIA",
                "target_warehouse": "Compound Inspection - SPP INDIA",
                "wip_warehouse": "U3-WIP - SPP INDIA",
                "workstation": "Two Roll Mixing Mill",
                "operation": "Final Batch Mixing"
            },
            "work_order_data": {
                "bom_no": "BOM-MB_6060-003",
                "item_to_manufacture": "MB_6060",
                "qty_to_manufacture": 21.06,
                "planned_start_date": "2026-02-27 17:57",
                "referenceid": new_ref_id,
                "workstation": "Two Roll Mixing Mill"
            },
            "job_card_data": {
                "employee_code": "HR-EMP-00101",
                "completed_qty": 21.06,
                "start_time": "2026-02-27 17:57",
                "end_time": "2026-02-27 17:57",
                "workstation": "Two Roll Mixing Mill"
            },
            "stock_entry_data": {
                "posting_date": "2026-02-27",
                "posting_time": "17:57",
                "items": [
                    {
                        "item_code": "B_6060",
                        "qty": 21.06,
                        "batch_no": "26A13X397",
                        "spp_batch_number": "26A13X397",
                        "mix_barcode": "26A13X397",
                        "s_warehouse": "U3-Store - SPP INDIA",
                        "is_finished_item": 0
                    },
                    {
                        "item_code": "MB_6060",
                        "qty": 21.06,
                        "t_warehouse": "Compound Inspection - SPP INDIA",
                        "is_finished_item": 1
                    }
                ]
            }
        },
        "sequence": [
            {
                "step_id": "create_work_order",
                "action": "create_doc",
                "params": {
                    "doctype": "Work Order",
                    "company": "SPP",
                    "naming_series": "WO-MIX-.YYYY.-",
                    "production_item": "MB_6060",
                    "qty": 21.06,
                    "bom_no": "BOM-MB_6060-003",
                    "planned_start_date": "2026-02-27 17:57",
                    "referenceid": new_ref_id,
                    "source_warehouse": "U3-Store - SPP INDIA",
                    "wip_warehouse": "U3-WIP - SPP INDIA",
                    "fg_warehouse": "Compound Inspection - SPP INDIA",
                    "use_multi_level_bom": 0,
                    "__run_methods": ["set_work_order_operations"],
                    "__submit": True
                }
            },
            {
                "step_id": "fetch_job_card",
                "action": "get_doc",
                "params": {
                    "doctype": "Job Card",
                    "filters": {"work_order": "{{create_work_order.name}}"}
                }
            },
            {
                "step_id": "update_job_card",
                "action": "update_doc",
                "params": {
                    "doctype": "Job Card",
                    "name": "{{fetch_job_card.name}}",
                    "values": {
                        "time_logs": [
                            {
                                "employee": "HR-EMP-00101",
                                "completed_qty": 21.06,
                                "from_time": "2026-02-27 17:57",
                                "to_time": "2026-02-27 17:57"
                            }
                        ],
                        "employee": [
                            {
                                "employee": "HR-EMP-00101"
                            }
                        ]
                    },
                    "__submit": True
                }
            },
            {
                "step_id": "create_stock_entry",
                "action": "create_doc",
                "params": {
                    "doctype": "Stock Entry",
                    "company": "SPP",
                    "stock_entry_type": "Manufacture",
                    "purpose": "Manufacture",
                    "naming_series": "STE-MIX-.YYYY.-.#####",
                    "work_order": "{{create_work_order.name}}",
                    "fg_completed_qty": 21.06,
                    "posting_date": "2026-02-27",
                    "posting_time": "17:57",
                    "items": [
                        {
                            "item_code": "B_6060",
                            "qty": 21.06,
                            "batch_no": "26A13X397",
                            "spp_batch_number": "26A13X397",
                            "mix_barcode": "26A13X397",
                            "s_warehouse": "U3-Store - SPP INDIA",
                            "is_finished_item": 0
                        },
                        {
                            "item_code": "MB_6060",
                            "qty": 21.06,
                            "t_warehouse": "Compound Inspection - SPP INDIA",
                            "is_finished_item": 1
                        }
                    ],
                    "__set_missing_values": True,
                    "__submit": True
                }
            }
        ]
    }
    
    print(f"Testing with ref_id: {new_ref_id}")
    result = process_transaction(payload=json.dumps(payload))
    print("=== RESULT ===")
    print(json.dumps(result, indent=2, default=str))
