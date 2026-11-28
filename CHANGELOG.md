# Changelog

## 1.0.0

- Stable packaging of the unchanged v0.3 runtime and importable Studio test; no schema or API changes.
- Added focused exact-integer, replay-window, restore and closed-profile regressions on Lua and Luau.
- GitHub release publication gated on passing CI and exact source/model hashes.

## 0.3

- Permanent profile caps and optional trusted cap policy on restore.
- Schema 2 history base detects missing receipts with unchanged base/revision; legacy schema 1 migration.
- Exact-integer arithmetic helper, faster detached checkpoint copies, shared private empty maps.
- Independent differential and restore campaigns; native Luau and 22-check Studio smoke.
- Initial public source publication.

## 0.2

- Last 32 receipts, GetReceipt, Checkpoint and restore, per-request post-state limits.

## 0.1

- Local atomic integer balance transactions, revision checks and preconditions.
