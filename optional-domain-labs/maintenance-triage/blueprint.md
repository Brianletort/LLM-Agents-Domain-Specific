# Blueprint

Users: Leo Martinez prepares the order.

Task: turn the synthetic CU-17 event into an inspection work order.

Success: one receipt after a person confirms the order fields.

Sources: the asset row, the stored event, and runbook `rb-cooling-1`.

Actions: lookup asset, lookup events, retrieve runbook, save, preview, submit.

Not available: power cycle, shutdown, or a claim that the unit was restored.

Stop: an unknown asset fails the lookup. A repeated event id does not create another task.
