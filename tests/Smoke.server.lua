-- Studio only: one Script and its sibling TransactionManager ModuleScript.
if not game:GetService("RunService"):IsStudio() then return end
local TransactionManager = require(script.Parent.TransactionManager)
local wallet = TransactionManager.new({Coins=1000})
local n = 0
local function check(condition, label)
    assert(condition, label)
    n = n + 1
end
local purchase = {Id="buy-sword-1", ExpectedRevision=0, Changes={Coins=-500, Sword=1}}
local ok, reason, revision = wallet:Apply(purchase)
check(ok and reason=="applied" and revision==1, "purchase")
check(wallet:Get("Coins")==500 and wallet:Get("Sword")==1, "both changes")
ok, reason = wallet:Apply(purchase)
check(ok and reason=="replayed", "safe retry")
check(wallet:Get("Sword")==1 and wallet:Get("Coins")==500, "no duplicate")
ok, reason = wallet:Apply({Id="too-expensive",ExpectedRevision=1,Changes={Coins=-600,Shield=1}})
check(not ok and reason=="insufficient_balance", "reject")
check(wallet:Get("Shield")==0 and wallet:Get("Coins")==500 and wallet:GetRevision()==1, "no partial update")
ok, reason = wallet:Apply({Id="stale",ExpectedRevision=0,Changes={Coins=100}})
check(not ok and reason=="revision_conflict", "stale write")
local snapshot = wallet:Snapshot()
snapshot.Balances.Coins=999999
check(wallet:Get("Coins")==500, "snapshot isolation")
local won, lost = 0, 0
local finished = 0
for i=1,20 do
    task.spawn(function()
        local applied = wallet:Apply({Id="race-"..i,ExpectedRevision=1,Changes={Coins=-500,Gem=1}})
        if applied then won=won+1 else lost=lost+1 end
        finished=finished+1
    end)
end
local deadline=os.clock()+5
while finished<20 and os.clock()<deadline do task.wait() end
check(finished==20 and won==1 and lost==19, "single revision winner")
check(wallet:Get("Coins")==0 and wallet:Get("Gem")==1 and wallet:GetRevision()==2, "race result")
-- Test real Luau restoration and replays after a later commit.
local loaded=TransactionManager.restore(wallet:Checkpoint())
local replayed, replayStatus, current, original=loaded:Apply(purchase)
check(replayed and replayStatus=="replayed" and current==2 and original==1, "historical replay after restore")
check(loaded:Get("Coins")==0 and loaded:Get("Sword")==1, "restore balances")
local receipt=loaded:GetReceipt("buy-sword-1")
receipt.Changes.Sword=999
check(loaded:GetReceipt("buy-sword-1").Changes.Sword==1, "receipt isolation")
local allowed, limitReason=loaded:Apply({Id="cap",ExpectedRevision=2,Changes={Sword=1,Coins=100},Limit={Sword=1}})
check(not allowed and limitReason=="limit_exceeded" and loaded:Get("Coins")==0, "post-state limit atomicity")
local invalid=loaded:Checkpoint()
invalid.Receipts[1].ExpectedRevision=100
check(not pcall(TransactionManager.restore,invalid), "corrupt checkpoint rejected")
loaded:Close()
check(#loaded:Checkpoint().Receipts==2, "close preserves final receipts")
wallet:Close()
check(not wallet:Apply({Id="after-close",ExpectedRevision=2,Changes={Coins=1}}), "closed session")
local permanent=TransactionManager.new({Coins=100},0,{Sword=1})
local granted=permanent:Apply({Id="grant",ExpectedRevision=0,Changes={Sword=1}})
check(granted and permanent:Get("Sword")==1,"permanent cap valid purchase")
local denied,capReason=permanent:Apply({Id="again",ExpectedRevision=1,Changes={Sword=1,Coins=-10}})
check(not denied and capReason=="profile_cap_exceeded" and permanent:Get("Coins")==100,"permanent cap atomicity")
local saved=permanent:Checkpoint()
local reopened=TransactionManager.restore(saved,{Sword=1})
check(reopened:Get("Sword")==1 and reopened:GetRevision()==1,"cap policy restore")
saved.Caps.Sword=99
check(not pcall(TransactionManager.restore,saved,{Sword=1}),"trusted policy pin")
local truncated=permanent:Checkpoint()
truncated.Receipts={}
check(not pcall(TransactionManager.restore,truncated),"missing receipt rejected")
print("[TransactionManager TEST] PASS: "..n.." checks")
