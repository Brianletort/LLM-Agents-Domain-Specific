# Knowledge manifest

The case worker reads the service tables, not a vector store, for quantities.

- Purchase order PO-1042, vendor Northwind Sensors, quantity 10
- Invoice INV-1042, quantity 12
- Receiving row starts pending, then a lab event sets quantity 12
- PO-1048 is the conflict case: invoice 12, receiving 9, packing slip 14

Policy version recorded on the case confirmation: `proc-1.0`.
