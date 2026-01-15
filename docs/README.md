# Shree Polymer MES Documentation Index

This repository contains the blueprints, technical specifications, and process designs for the refactored Shree Polymer Manufacturing Execution System (MES).

## 1. Architecture Overview
The system follows a **"Distributed Edge"** architecture, splitting the legacy monolith into two specialized applications:

*   **`shree_polymer_console` (The Edge)**: A React-based SPA created with Doppio. It is optimized for shop-floor performance, supporting offline scanning, local master data lookups, and real-time operator feedback.
*   **`shree_polymer_ops` (The Core)**: The ERP orchestrator. It features a **Generic Transaction Engine (GTE)** that executes complex ERPNext workflows atomically based on JSON payloads from the Console.

## 2. Core Documentation

| Document | Purpose | Audience |
| :--- | :--- | :--- |
| [PRD](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/project_requirement_document.md) | Business drivers, user personas, and success metrics. | Stakeholders |
| [Architecture Design](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/architecture_design.md) | System split, sync strategy, and sync flow. | Engineers |
| [Generic Engine Specification](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/ops_engine_spec.md) | Technical spec for the GTE and confirmation mechanism. | Backend Devs |
| [Ops App Blueprint](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/ops_app_blueprint.md) | Lists core DocTypes, features, and API signatures. | Backend Devs |
| [Process: DCR](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/process_dcr.md) | End-to-end logic for Delivery Challan Receipt. | Support/QA |
| [UX Design Guidelines](file:///Users/alphaworkz/frappe-bench/apps/shree_polymer_ops/docs/ux_design_guidelines.md) | Visual tokens and operator-focused design principles. | Frontend Devs |

## 3. Technology Stack & Key Patterns
- **Frontend**: React, Vite, Tailwind CSS v4, Shadcn UI, `frappe-react-sdk`.
- **Backend**: Frappe Framework, Python 3.
- **Key Pattern**: **Metadata-Driven Orchestration**. The frontend provides the sequence of actions; the backend provides the execution safety (atomicity, logging, retry).
