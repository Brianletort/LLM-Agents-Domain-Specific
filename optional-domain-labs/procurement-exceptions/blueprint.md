# Blueprint

Users: Priya Shah prepares the case. Elena Vasquez is the escalation contact.

Task: explain the quantity gap on PO-1042 and open an exception case.

Success: one case receipt after receiving evidence arrives and a person confirms the payload.

Sources: the purchase order, the invoice, and the receiving row in the local service.

Actions: `lookup_invoice_case`, `save_case_draft`, `preview_case`, `submit_case`.

Not available: payment, vendor email, bank-account changes.

Stop: conflicting quantities escalate. Missing receiving evidence waits for an event.
