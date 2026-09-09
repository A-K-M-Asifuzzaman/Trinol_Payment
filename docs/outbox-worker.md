# Transactional outbox and worker

Domain transactions insert normalized outbox rows before commit. Workers claim one
due row with `FOR UPDATE SKIP LOCKED`, record a lease token and increment the attempt
count before external work begins. A crashed worker's expired lease is reclaimable,
and stale workers cannot finish a newer claim. Failed
work returns to `PENDING` with bounded exponential backoff; twelve failed attempts
move an event to `DEAD`. Successful work records `PROCESSED` and `finished_at`.

The Phase 11 worker also expires orders and detects offline devices in bounded,
lock-skipping batches. Each state change and its ledger, audit or outbox records
commit together. A ready heartbeat after an offline notification creates a
`device.recovered` event. Phase 12 supplies the signed webhook handler to the outbox
processing primitive; notification events remain pending until that handler exists.
