# API reference — v1.0.0 (compatible with v0.3)

## Create a profile

`TM.new(balances, revision?, caps?)` creates a controller. Defaults: revision 0, no custom caps. Values are copied. All names must be 1–64 ASCII characters from A–Z, a–z, 0–9, underscore, colon, period or hyphen.

`TM.restore(checkpoint, expectedCaps?)` validates the complete record; raises on invalid input. Optional expectedCaps is a trusted external cap policy. A missing asset means zero.

| Method | Purpose |
|---|---|
| Apply(request) | Attempt one transaction |
| Get(asset) | Read quantity |
| GetRevision() | Read current revision |
| Snapshot() | Independent copy of balances and revision |
| GetReceipt(id) | Independent original request and commit revision, or nil |
| Checkpoint() | Complete versioned record for persistence |
| Close() | Permanently stop writes; reads and final checkpoint still work |

## Request

| Field | Meaning |
|---|---|
| Id | Unique server-issued request ID |
| ExpectedRevision | Original expected profile revision |
| Changes | Nonzero signed integer deltas |
| Require | Optional minimum balances before the update |
| Expect | Optional exact balances before the update |
| Limit | Optional maximum balances after the update, including untouched assets |

Zero deltas and zero minimums are normalized away; exact zero and maximum zero remain meaningful. At least one nonzero delta is required. Permanent caps are independent of Limit.

`Apply` returns `ok, status, currentRevision, committedRevision?`. A fresh commit is applied; an identical retained request is replayed. Only applied is a new commit. Replayed returns the original commit revision as the fourth result; every rejection returns nil as its fourth result.

## Statuses (in precedence order)

| Status | Meaning |
|---|---|
| closed | Controller closed |
| invalid_request | Malformed request |
| replayed | Same canonical retained request; no new commit |
| id_conflict | Same retained ID with a different request |
| revision_conflict | Expected revision is not current |
| revision_exhausted | Maximum revision reached |
| requirement_failed | Minimum before update not met |
| expectation_failed | Exact before update not met |
| insufficient_balance | Would create a negative balance |
| balance_overflow | Would exceed maximum exact integer |
| asset_capacity | Would exceed nonzero asset count |
| profile_cap_exceeded | Permanent cap exceeded |
| limit_exceeded | Request-specific maximum exceeded |
| applied | Committed successfully |

Normal rejections preserve state. Never rebase a retry or generate a new ID for an uncertain operation. A receipt missing from the 32-entry window does not prove the operation failed. An evicted ID is not globally reserved. An old original revision is rejected, not re-executed.

## Bounds

1,024 nonzero assets, 1,024 optional permanent caps, 64 entries per request map, 32 retained successful requests. Balances/revisions are exact integers from 0 to 2^53−1; deltas are signed within ±(2^53−1). Apply scales with request size plus a bounded receipt shift; checkpoint copies the profile and receipt history.

## Restore and migration

Schema 2: Schema, Balances, Revision, Caps, HistoryBaseRevision, Receipts. The expected suffix is min(32, Revision − HistoryBaseRevision). Restore checks chronological revisions, unique IDs, history length, historical balances and pre/postconditions. It cannot detect a fabricated but coherent record or guarantee freshness.

Schema 1 (v0.2) migrates to schema 2 with empty permanent caps and an inferred history base. A nonempty expectedCaps will not match a legacy record. For deliberate migration to new caps, review balances first, then use TM.new with unchanged or higher revision; this discards receipt evidence. Keep backups; do not automatically reset corrupt records or rebase old requests.

## Not provided

No durable save, cross-server coordination, Parallel Actor sharing, multi-profile trades, exactly-once external effects, real-money receipt handling or record authentication. Memory exhaustion/VM termination is outside local atomicity. Test serialized sizes and save limits in your own game.
