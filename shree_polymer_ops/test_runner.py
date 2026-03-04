import frappe, json

def run_test():
    payload = json.dumps({
        "metadata": {"process_name": "Compound Inspection - TEST", "reference_doctype": None, "reference_name": "TEST_DIRECT"},
        "context": {
            "batch_no": "C_60103/26/03/03/001",
            "compound_ref": "C_60103",
            "from_warehouse": "Compound Inspection - SPP INDIA",
            "to_warehouse": "U3-Store - SPP INDIA",
            "inspected_by": "iyyanarr@alphaworkz.com",
            "run_as": "iyyanarr@alphaworkz.com",
            "status": "Accepted",
            "transfer_qty": 17.72,
            "sample_weight": 0.123,
            "quality_inspection_data": {
                "batch_no": "C_60103/26/03/03/001",
                "status": "Accepted",
                "readings": [
                    {"specification": "HARDNESS", "reading_1": "60", "min_value": 60, "max_value": 63, "numeric": 1, "status": "Accepted"},
                    {"specification": "Ts2", "reading_1": "0.6", "min_value": 0.6, "max_value": 100, "numeric": 1, "status": "Accepted"},
                    {"specification": "TC 90", "reading_1": "4.5", "min_value": 4.5, "max_value": 7.75, "numeric": 1, "status": "Accepted"},
                    {"specification": "specific gravity", "reading_1": "1.13", "min_value": 1.13, "max_value": 1.17, "numeric": 1, "status": "Accepted"},
                ]
            }
        },
        "sequence": [
            {
                "step_id": "create_quality_inspection",
                "action": "create_doc",
                "params": {
                    "doctype": "Quality Inspection",
                    "inspection_type": "In Process",
                    "item_code": "C_60103",
                    "batch_no": "C_60103/26/03/03/001",
                    "sample_size": 0.123,
                    "inspected_by": "iyyanarr@alphaworkz.com",
                    "status": "Accepted",
                    "readings": [
                        {"specification": "HARDNESS", "reading_1": "60", "min_value": 60, "max_value": 63, "numeric": 1, "status": "Accepted"},
                        {"specification": "Ts2", "reading_1": "0.6", "min_value": 0.6, "max_value": 100, "numeric": 1, "status": "Accepted"},
                        {"specification": "TC 90", "reading_1": "4.5", "min_value": 4.5, "max_value": 7.75, "numeric": 1, "status": "Accepted"},
                        {"specification": "specific gravity", "reading_1": "1.13", "min_value": 1.13, "max_value": 1.17, "numeric": 1, "status": "Accepted"},
                    ]
                }
            }
        ]
    })
    from shree_polymer_ops.shree_polymer_ops.api import process_transaction
    result = process_transaction(payload)
    print(json.dumps(result, default=str, indent=2))
