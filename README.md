# TransactionManagerRoblox

[![Tests](https://github.com/UniversoGalactico/TransactionManagerRoblox/actions/workflows/regression.yml/badge.svg)](https://github.com/UniversoGalactico/TransactionManagerRoblox/actions/workflows/regression.yml)
![License: MIT](https://img.shields.io/badge/license-MIT-blue)
![Version: 1.0.0](https://img.shields.io/badge/version-1.0.0-blue) · [Releases](https://github.com/UniversoGalactico/TransactionManagerRoblox/releases)

Atomic transactions for Roblox currencies, inventories and rewards. **One ModuleScript. No dependencies.**

**1.0.0:** same runtime implementation and Studio test as v0.3; no API or checkpoint schema changes. The official release is published automatically only after the exact source and model pass the expanded regression workflow. [Previous successful CI](https://github.com/UniversoGalactico/TransactionManagerRoblox/actions/runs/46090455154).

[Español](docs/GUIA.es.md) · [Full API](docs/API.md) · [Testing](tests/README.md)

## Why use it?

A sword costs 500 coins. Deducting the coins and then granting the sword separately can leave an inconsistent inventory if the second operation fails. TransactionManager checks both changes first, and commits them together in memory.

## Installation

1. Open [TransactionManager.lua](TransactionManager.lua) and copy its code.
2. Create a ModuleScript named `TransactionManager` in ServerScriptService and paste the code.
3. Require it from your server Script. No RemoteEvents or setup required.

## Example: buy a sword

```lua
local TM = require(script.Parent.TransactionManager)

-- Starting balance, initial revision, permanent maximum quantities.
local wallet = TM.new({Coins = 1000}, 0, {Sword = 1})

local purchase = {
    Id = "purchase-001",
    ExpectedRevision = wallet:GetRevision(),
    Changes = {
        Coins = -500,
        Sword = 1,
    },
    Expect = {Sword = 0},
}

local ok, status = wallet:Apply(purchase)

if ok and status == "applied" then
    print(wallet:Get("Coins")) -- 500
    print(wallet:Get("Sword")) -- 1
end
```

If the player cannot afford the sword, neither change happens. Retrying the same request returns `replayed` while its receipt is retained, without charging again. The permanent Sword cap also prevents a second sword.

Always construct transactions on the **server**, after checking the player's authorization, price and eligibility. Never pass a client-provided request directly to Apply.

## What it does

- Atomic, non-yielding updates to one profile's integer balance map.
- Revision checks, bounded replay protection (last 32 successful transactions).
- Minimum, exact and maximum balance conditions; permanent per-asset caps.
- Independent snapshots and receipts; validated checkpoints and restoration.

## Save and load

Use your existing persistence manager with a single session owner:

```lua
-- Load an existing profile:
local wallet = TM.restore(savedRecord, serverCaps)

-- Before unloading, stop new requests:
wallet:Close()
local record = wallet:Checkpoint()
-- Save the ENTIRE record using your persistence manager.
```

Checkpoint does not perform a save. Snapshot is for reads, not a complete persistence record.

## Try it in Studio

Download [TransactionManagerTest.rbxmx](TransactionManagerTest.rbxmx) (open the file and select Download raw file). In a private blank place, right-click ServerScriptService → Insert from File → select the model. Press F5.

Expected server output:

```text
[TransactionManager TEST] PASS: 22 checks
```

The maintainer reported that the 0.3 Studio test passed. Automated CLI tests are also provided. Remove the test model before publishing a game.

## Scope

This library does **not** implement DataStore, distributed locking, atomic trading between profiles, Robux purchase receipts or crash-proof exactly-once delivery. A checkpoint is validated for mathematical consistency, not authenticity. Use one serial owner per profile and save its complete checkpoint in order.

[Full API and limits](docs/API.md) · [Integration guide](docs/SHOP_INTEGRATION.md) · [Verification](tests/README.md) · [Changes](CHANGELOG.md)

MIT license. Free to use and modify, including commercial games.
