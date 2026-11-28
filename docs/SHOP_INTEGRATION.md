# Integrating a shop

Use one serial server-owned controller per loaded profile. Do not let a remote request supply the actual transaction map, cost or expected revision.

1. Authenticate the player and validate the product against a server-owned catalog. Validate eligibility and any cooldowns.
2. The server constructs a unique purchase ID and original request, with the current revision. Preserve that exact envelope for retries.
3. Apply the request. Only applied is a new local commit; replayed confirms an earlier retained commit.
4. Expose the resulting balances to the client through your existing replication code.
5. Save the full checkpoint through the one session-locked persistence owner, in revision order.

The inventory and currency should live in the same balance map for atomicity. Do not separately grant a tool or write another datastore and assume the combined result is atomic. Derive display objects from the authoritative balance map where possible.

A successful Apply is not proof that a DataStore save completed. A crash before the save can lose the update. A lost response after a save requires reconciliation, not a new ID/revision. External effects need their own durable coordination. Do not use this alone for ProcessReceipt or player-to-player trades.

## Unloading

First stop accepting requests. Close the controller, take its checkpoint, and hand that record to the authorized persistence owner. Do not open a new controller while another server may still own the session. Never replace an invalid saved record with starting balances automatically.

See [API](API.md) for caps, status precedence, history and migration.
