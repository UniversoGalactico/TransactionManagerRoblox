-- TransactionManagerRoblox: atomic, non-yielding updates to one server-owned balance map.
-- No DataStore calls, external callbacks, locks, or RemoteEvents.
local TransactionManager = {}
local MAX_INTEGER = 9007199254740991 -- 2^53 - 1, exact in Luau
local MAX_ASSETS = 1024
local MAX_CHANGES = 64
local MAX_REQUIREMENTS = 64
local RECEIPT_LIMIT = 32
local SCHEMA = 2
local EMPTY = {} -- private read-only empty requirement map

local function integer(value, minimum, maximum)
    return type(value) == "number" and value >= minimum and value <= maximum and value % 1 == 0
end

local function key(value)
    return type(value) == "string" and #value >= 1 and #value <= 64
        and value:match("^[A-Za-z0-9_:%.%-]+$") ~= nil
end

local function plain(value)
    return type(value) == "table" and getmetatable(value) == nil
end

-- All caller-owned tables are copied; no metamethods are invoked.
local function copyMap(input, limit, minimum, maximum, keepZeros)
    if not plain(input) then return nil end
    local copy, count = {}, 0
    for name, amount in pairs(input) do
        count = count + 1
        if count > limit or not key(name) or not integer(amount, minimum, maximum) then
            return nil
        end
        if keepZeros or amount ~= 0 then copy[name] = amount end
    end
    return copy
end

local function equalMaps(left, right)
    for name, value in pairs(left) do
        if right[name] ~= value then return false end
    end
    for name, value in pairs(right) do
        if left[name] ~= value then return false end
    end
    return true
end

local function parse(request)
    if not plain(request) then return nil end
    for field in pairs(request) do
        if field ~= "Id" and field ~= "ExpectedRevision" and field ~= "Changes" and field ~= "Require" and field ~= "Expect" and field ~= "Limit" then
            return nil
        end
    end
    if not key(request.Id) or not integer(request.ExpectedRevision, 0, MAX_INTEGER) then return nil end
    local changes = copyMap(request.Changes, MAX_CHANGES, -MAX_INTEGER, MAX_INTEGER, false)
    if not changes or next(changes) == nil then return nil end
    local requirements = EMPTY
    if request.Require ~= nil then
        requirements = copyMap(request.Require, MAX_REQUIREMENTS, 0, MAX_INTEGER, false)
        if not requirements then return nil end
        if next(requirements) == nil then requirements = EMPTY end
    end
    local expected = EMPTY
    if request.Expect ~= nil then
        expected = copyMap(request.Expect, MAX_REQUIREMENTS, 0, MAX_INTEGER, true)
        if not expected then return nil end
        if next(expected) == nil then expected = EMPTY end
    end
    local limits = EMPTY
    if request.Limit ~= nil then
        limits = copyMap(request.Limit, MAX_REQUIREMENTS, 0, MAX_INTEGER, true)
        if not limits then return nil end
        if next(limits) == nil then limits = EMPTY end
    end
    return {Id=request.Id, ExpectedRevision=request.ExpectedRevision, Changes=changes, Require=requirements, Expect=expected, Limit=limits}
end

-- A separate exact-integer kernel: negative sentinels cannot be valid balances.
local function checkedBalance(before, delta, maximum)
    if delta < -before then return -1 end
    if delta > maximum - before then return -2 end
    return before + delta
end

-- Pure preparation: no changes to the balance map on any rejected request.
local function prepare(balances, count, tx, caps)
    -- Requirements are evaluated against the pre-transaction state.
    for name, minimum in pairs(tx.Require) do
        if (balances[name] or 0) < minimum then return nil, "requirement_failed" end
    end

    for name, expected in pairs(tx.Expect) do
        if (balances[name] or 0) ~= expected then return nil, "expectation_failed" end
    end

    -- Stage every changed value before touching the live profile.
    -- Check underflow/overflow before addition, keeping all arithmetic exact.
    local staged, newCount = {}, count
    local insufficient, overflow, aboveCap = false, false, false
    for name, delta in pairs(tx.Changes) do
        local before = balances[name] or 0
        local after = checkedBalance(before, delta, MAX_INTEGER)
        if after == -1 then
            insufficient = true
        elseif after == -2 then
            overflow = true
        else
            local maximum = caps[name]
            if maximum ~= nil and after > maximum then aboveCap = true end
            staged[name] = after
            if before == 0 and after > 0 then newCount = newCount + 1 end
            if before > 0 and after == 0 then newCount = newCount - 1 end
        end
    end
    -- Fixed failure precedence, independent of table iteration order.
    if insufficient then return nil, "insufficient_balance" end
    if overflow then return nil, "balance_overflow" end
    if newCount > MAX_ASSETS then return nil, "asset_capacity" end
    if aboveCap then return nil, "profile_cap_exceeded" end

    for name, maximum in pairs(tx.Limit) do
        local after = staged[name]
        if after == nil then after = balances[name] or 0 end
        if after > maximum then return nil, "limit_exceeded" end
    end
    return staged, newCount
end

local function write(balances, staged)
    for name, amount in pairs(staged) do
        if amount == 0 then balances[name] = nil else balances[name] = amount end
    end
end

-- Private maps have already passed validation and cannot be mutated by callers.
local function cloneMap(map)
    local copy = {}
    for name, amount in pairs(map) do copy[name] = amount end
    return copy
end

local function copyReceipt(tx)
    return {
        Id=tx.Id, ExpectedRevision=tx.ExpectedRevision,
        Changes=cloneMap(tx.Changes), Require=cloneMap(tx.Require),
        Expect=cloneMap(tx.Expect), Limit=cloneMap(tx.Limit),
    }
end

local function readCaps(input, balances)
    if input == nil then input = {} end
    local caps = copyMap(input, MAX_ASSETS, 0, MAX_INTEGER, true)
    assert(caps, "invalid profile caps")
    for name, maximum in pairs(caps) do
        assert((balances[name] or 0) <= maximum, "balance exceeds profile cap")
    end
    return caps
end

local function create(initialBalances, initialRevision, receipts, rawCaps, historyBase)
    if initialRevision == nil then initialRevision = 0 end
    assert(integer(initialRevision, 0, MAX_INTEGER), "invalid initial revision")
    local balances = copyMap(initialBalances, MAX_ASSETS, 0, MAX_INTEGER, false)
    assert(balances, "invalid initial balances")
    local caps = readCaps(rawCaps, balances)
    if historyBase == nil then historyBase = initialRevision end
    local count = 0
    for _ in pairs(balances) do count = count + 1 end
    local revision, closed = initialRevision, false
    local history, byId = receipts or {}, {}
    for _, tx in ipairs(history) do byId[tx.Id] = tx end
    local controller = {}

    function controller:Apply(request)
        if closed then return false, "closed", revision end
        local tx = parse(request)
        if not tx then return false, "invalid_request", revision end

        local prior = byId[tx.Id]
        if prior then
            if tx.ExpectedRevision == prior.ExpectedRevision
                and equalMaps(tx.Changes, prior.Changes) and equalMaps(tx.Require, prior.Require) and equalMaps(tx.Expect, prior.Expect) and equalMaps(tx.Limit, prior.Limit) then
                return true, "replayed", revision, prior.ExpectedRevision + 1
            end
            return false, "id_conflict", revision
        end
        if tx.ExpectedRevision ~= revision then return false, "revision_conflict", revision end
        if revision == MAX_INTEGER then return false, "revision_exhausted", revision end
        local staged, newCount = prepare(balances, count, tx, caps)
        if not staged then return false, newCount, revision end

        -- No yield, callbacks or externally accessible mutable state.
        write(balances, staged)
        count = newCount
        revision = revision + 1
        if #history == RECEIPT_LIMIT then
            local oldest = table.remove(history, 1)
            byId[oldest.Id] = nil
        end
        history[#history + 1] = tx
        byId[tx.Id] = tx
        return true, "applied", revision, revision
    end

    function controller:Get(name)
        assert(key(name), "invalid asset name")
        return balances[name] or 0
    end

    function controller:GetRevision()
        return revision
    end

    local function snapshotState()
        return {Balances=cloneMap(balances), Revision=revision}
    end

    function controller:Snapshot()
        return snapshotState()
    end

    -- A receipt confirms a local commit, not that a save completed.
    function controller:GetReceipt(id)
        assert(key(id), "invalid transaction id")
        local receipt = byId[id]
        if not receipt then return nil end
        return copyReceipt(receipt), receipt.ExpectedRevision + 1
    end

    function controller:Checkpoint()
        local snapshot = snapshotState()
        snapshot.Schema = SCHEMA
        snapshot.HistoryBaseRevision = historyBase
        snapshot.Caps = cloneMap(caps)
        snapshot.Receipts = {}
        for i, tx in ipairs(history) do snapshot.Receipts[i] = copyReceipt(tx) end
        return snapshot
    end

    function controller:Close()
        closed = true
        -- Retain receipts for the final save. No writes can occur after Close.
    end

    return controller
end

function TransactionManager.new(initialBalances, initialRevision, caps)
    return create(initialBalances, initialRevision, nil, caps)
end

-- Restore a trusted, session-locked checkpoint. Validate schema, chronological
-- suffix, uniqueness and mathematical consistency before opening the controller.
function TransactionManager.restore(checkpoint, expectedCaps)
    assert(plain(checkpoint), "invalid checkpoint")
    assert(checkpoint.Schema == SCHEMA or checkpoint.Schema == 1, "unsupported checkpoint schema")
    local legacy = checkpoint.Schema == 1
    for field in pairs(checkpoint) do
        assert(field == "Schema" or field == "Balances" or field == "Revision" or field == "Receipts"
            or (not legacy and (field == "Caps" or field == "HistoryBaseRevision")), "unknown checkpoint field")
    end
    local revision = checkpoint.Revision
    assert(integer(revision, 0, MAX_INTEGER), "invalid checkpoint revision")
    local balances = copyMap(checkpoint.Balances, MAX_ASSETS, 0, MAX_INTEGER, false)
    assert(balances, "invalid checkpoint balances")
    assert(legacy or checkpoint.Caps ~= nil, "missing profile caps")
    local caps = readCaps(checkpoint.Caps, balances)
    -- Optional policy pin from trusted server code, independent of the record.
    -- Missing/changed caps must not silently weaken a game's current policy.
    if expectedCaps ~= nil then
        local pinned = readCaps(expectedCaps, balances)
        assert(equalMaps(caps, pinned), "checkpoint caps do not match expected policy")
    end
    local raw = checkpoint.Receipts
    assert(plain(raw), "invalid receipts")
    local length, entries = #raw, 0
    assert(length <= RECEIPT_LIMIT and length <= revision, "invalid receipt count")
    -- Legacy checkpoints cannot establish when their history began; migrate only
    -- the suffix actually present. Schema 2 records the original history base.
    local historyBase = legacy and (revision - length) or checkpoint.HistoryBaseRevision
    assert(integer(historyBase, 0, revision), "invalid history base")
    assert(length == math.min(RECEIPT_LIMIT, revision - historyBase), "incomplete receipt history")
    for index in pairs(raw) do
        entries = entries + 1
        assert(integer(index, 1, length), "invalid receipt index")
    end
    assert(entries == length, "sparse receipts")
    local history, ids = {}, {}
    for i = 1, length do
        local tx = parse(raw[i])
        assert(tx and tx.ExpectedRevision == revision - length + i - 1, "invalid receipt revision")
        assert(not ids[tx.Id], "duplicate receipt id")
        ids[tx.Id] = true
        history[i] = tx
    end

    -- Walk backward from the saved balances. For every receipt reconstruct the
    -- previous state and recheck its preconditions and both states' capacity.
    -- This detects inconsistent data, not fabricated but internally valid data.
    local count = 0
    for _ in pairs(balances) do count = count + 1 end
    for i = length, 1, -1 do
        local tx, reverse = history[i], {}
        for name, delta in pairs(tx.Changes) do reverse[name] = -delta end
        local staged, previousCount = prepare(balances, count, {Changes=reverse, Require=EMPTY, Expect=EMPTY, Limit=EMPTY}, caps)
        assert(staged, "inconsistent receipt balances")
        write(balances, staged)
        count = previousCount
        local forward, finalCount = prepare(balances, count, tx, caps)
        assert(forward and finalCount <= MAX_ASSETS, "inconsistent receipt preconditions")
    end
    return create(checkpoint.Balances, revision, history, caps, historyBase)
end

return TransactionManager
