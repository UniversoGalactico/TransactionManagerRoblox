-- Focused portable regression for numeric boundaries, receipt eviction and restore.
local TM = require(_VERSION == "Luau" and "../TransactionManager" or "TransactionManager")
local MAX = 9007199254740991
local function expect(w, request, success, status, revision, commit)
    local ok, why, rev, committed = w:Apply(request)
    assert(ok == success and why == status and rev == revision and committed == commit, tostring(why))
end
local w = TM.new({Coin=MAX-1, Token=1}, MAX-2, {Coin=MAX})
local buy = {Id="edge",ExpectedRevision=MAX-2,Changes={Coin=1,Token=-1}}
expect(w,buy,true,"applied",MAX-1,MAX-1)
expect(w,{Id="overflow",ExpectedRevision=MAX-1,Changes={Coin=1,Token=1}},false,"balance_overflow",MAX-1)
assert(w:Get("Coin")==MAX and w:Get("Token")==0)
w=TM.restore(w:Checkpoint(),{Coin=MAX})
expect(w,buy,true,"replayed",MAX-1,MAX-1)
expect(w,{Id="last",ExpectedRevision=MAX-1,Changes={Coin=-MAX}},true,"applied",MAX,MAX)
w=TM.restore(w:Checkpoint(),{Coin=MAX})
expect(w,{Id="exhausted",ExpectedRevision=MAX,Changes={Coin=1}},false,"revision_exhausted",MAX)
expect(w,buy,true,"replayed",MAX,MAX-1)
assert(w:Get("Coin")==0 and w:Get("Token")==0)

local p=TM.new({Coin=1})
local first={Id="old",ExpectedRevision=0,Changes={Coin=1}}
expect(p,first,true,"applied",1,1)
for i=1,32 do
    expect(p,{Id="next-"..i,ExpectedRevision=i,Changes={Coin=1}},true,"applied",i+1,i+1)
end
assert(p:GetReceipt("old")==nil)
p=TM.restore(p:Checkpoint())
expect(p,first,false,"revision_conflict",33)
-- IDs are bounded to the retained window, not globally reserved.
expect(p,{Id="old",ExpectedRevision=33,Changes={Coin=-1}},true,"applied",34,34)
local cp=p:Checkpoint()
cp.Receipts[32].Changes.Coin=999
assert(p:GetReceipt("old").Changes.Coin==-1 and p:Get("Coin")==33)
p:Close()
expect(p,{Id="closed",ExpectedRevision=34,Changes={Coin=1}},false,"closed",34)
assert(p:Get("Coin")==33)
print("PASS: exact integer boundaries, restoration, receipt eviction and close")
