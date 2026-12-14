# Facts — HomeCare Booking

### Facts

- All data is synthetic for offline testing; the reporting cutoff is 2026-12-14.
- Customers book fridge, washer or air-conditioner maintenance using available slots (ADR-001).
- schema.sql defines customers, technicians and service_orders; every order references a customer and technician.

### Assumptions

Confirmation SLA, late-cancellation fees and technician status-update permissions remain undecided.

### Recommendations

Read ADR-001 before proposing a different slot-selection mechanism.
