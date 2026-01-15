# Process Specification: Delivery Challan Receipt (DCR)

The Delivery Challan Receipt (DCR) process is the primary gatekeeping step for material entering the factory floor.

## 1. User Workflow
1.  **Selection**: Operator selects an "Open Delivery Note" from the Console dashboard.
2.  **Scanning**: Operator scans individual barcodes (Batch Serials) from the physical material labels.
3.  **Validation**:
    *   System checks if the barcode exists in the local `Item` cache.
    *   System validates that the item belongs to the selected Delivery Note.
4.  **Submission**: Once all items are scanned, the operator clicks "Complete Receipt".
5.  **Finalization**: The system prints a new "Internal SPP Label" with a unique internal tracking ID.

## 2. Technical Sequence (GTE Payload)
The Console App sends a structured sequence to the `shree_polymer_ops` gateway:

1.  **`create_doc` (Work Order)**: Initializes a Work Order based on the DN item.
2.  **`submit_doc` (Work Order)**: Commits the WO.
3.  **`make_mapped_doc` (Job Card)**: Generates a Job Card from the WO.
4.  **`submit_doc` (Job Card)**: Completes the operation step.
5.  **`make_mapped_doc` (Stock Entry)**: Moves material from "In-Transit" to "Shop Floor".
6.  **`submit_doc` (Stock Entry)**: Finalizes the inventory move.

## 3. Edge Cases & Error Handling
*   **Duplicate Scan**: The Console App must block scanning the same barcode twice in a single session.
*   **Quantity Over-Receipt**: If the scanned quantity exceed the DN quantity, a "Supervisor Override" is required.
*   **Mismatched Item**: If the scanned item does not match the DN, the Console App throws a "Visual Warning" (Red Border).

## 4. Success Criteria
*   Source Delivery Note status is updated.
*   New Internal Barcode is printed immediately via the client-side printing service.
