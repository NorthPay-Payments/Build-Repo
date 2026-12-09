# NorthPay Component Diagram

## Selected Architecture: Modular Monolith

**Status:** Approved

**Decision Owner:** Tech Lead

## Architecture Overview

NorthPay utilizes a Modular Monolithic Architecture
that separates payment functionality into independent
functional modules within a single deployable application.

## Component Diagram

![NorthPay Modular Monolith](./images/modular-monolith.png)

## Component Responsibilities

| Component | Responsibility |
|---|---|
| API Client | Sends HTTP requests |
| REST API | Handles requests and validation |
| Payment Module | Creates and manages payments |
| Capture Module | Processes payment captures |
| Refund Module | Processes full and partial refunds |
| Audit Module | Records transaction activities |
| Data Access Layer | Manages database operations |
| Database | Stores persistent records |

## Design Rationale

- Reduced architectural complexity.
- Clear separation of responsibilities.
- Simplified testing and deployment.
- Improved maintainability.
- Consistent transaction management.

## Architecture Decision Record

[ADR-001: Modular Monolith](../adr/ADR-001.md)