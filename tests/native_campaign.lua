local TM=require("../TransactionManager")
local rng=41813
local function draw(k) rng=(rng*48271)%2147483647 return rng%k end
local total=0
for scenario=1,64 do
    local caps={Coin=80,Gem=20,Sword=1}
    local w=TM.new({Coin=40,Gem=4},17,caps)
    local model={Coin=40,Gem=4,Sword=0}
    local rev=17
    local journal={}
    for step=1,3000 do
        local t
        if #journal>0 and draw(5)==0 then
            local old=journal[1+draw(#journal)]
            t={Id=old.Id,ExpectedRevision=old.ExpectedRevision,Changes={Coin=old.Changes.Coin,Gem=old.Changes.Gem,Sword=old.Changes.Sword}}
            if draw(4)==0 then t.ExpectedRevision=rev end
            if draw(4)==0 then t.Changes.Coin=t.Changes.Coin+1 end
        else
            t={Id="T"..step,ExpectedRevision=rev,Changes={Coin=draw(11)-5,Gem=draw(7)-3,Sword=draw(3)-1}}
            if draw(7)==0 then t.ExpectedRevision=rev-1 end
        end
        local prior
        for _,r in ipairs(journal) do if r.Id==t.Id then prior=r end end
        local expected=false
        local why,commit="revision_conflict",nil
        if t.Changes.Coin==0 and t.Changes.Gem==0 and t.Changes.Sword==0 then
            why="invalid_request"
        elseif prior then
            expected=t.ExpectedRevision==prior.ExpectedRevision and t.Changes.Coin==prior.Changes.Coin and t.Changes.Gem==prior.Changes.Gem and t.Changes.Sword==prior.Changes.Sword
            why=expected and "replayed" or "id_conflict"
            if expected then commit=prior.ExpectedRevision+1 end
        elseif t.ExpectedRevision==rev then
            local under,over=false,false
            for name,delta in pairs(t.Changes) do
                local value=model[name]+delta
                if value<0 then under=true end
                if value>caps[name] then over=true end
            end
            if under then why="insufficient_balance"
            elseif over then why="profile_cap_exceeded"
            else
                expected=true why="applied" rev=rev+1 commit=rev
                for name,delta in pairs(t.Changes) do model[name]=model[name]+delta end
                journal[#journal+1]=t
                if #journal>32 then table.remove(journal,1) end
            end
        end
        local ok,status,current,committed=w:Apply(t)
        assert(ok==expected and status==why and current==rev and committed==commit,"oracle "..scenario..":"..step)
        for name,v in pairs(model) do assert(w:Get(name)==v,"balance") end
        if draw(8)==0 then
            local cp=w:Checkpoint()
            assert(cp.HistoryBaseRevision==17 and cp.Schema==2 and #cp.Receipts==math.min(32,rev-17))
            if #cp.Receipts>0 then
                local corrupt=w:Checkpoint()
                table.remove(corrupt.Receipts,1)
                assert(not pcall(TM.restore,corrupt),"history truncation")
            end
            w=TM.restore(cp,caps)
            local altered=w:Checkpoint()
            altered.Caps.Sword=999
            assert(not pcall(TM.restore,altered,caps),"external cap pin")
        end
        total=total+1
    end
end
-- Native-specific frozen table inputs must be read safely, without aliasing.
local w=TM.new(table.freeze({Coin=5}),0,table.freeze({Coin=10}))
assert(w:Apply(table.freeze({Id="frozen",ExpectedRevision=0,Changes=table.freeze({Coin=1})})))
assert(w:Get("Coin")==6)
local bad=setmetatable({}, {__metatable=false,__index=function() error("metamethod invoked") end})
assert(not w:Apply(bad))
-- Verify that a shared private empty map cannot escape through an exported receipt.
local other=TM.new({Coin=5})
assert(other:Apply({Id="a",ExpectedRevision=0,Changes={Coin=1}}))
local first=other:GetReceipt("a")
first.Require.Coin=1000 first.Expect.Coin=1000 first.Limit.Coin=0
local r=other:Checkpoint().Receipts[1]
assert(next(r.Require)==nil and next(r.Expect)==nil and next(r.Limit)==nil)
assert(other:Apply({Id="a",ExpectedRevision=0,Changes={Coin=1},Require={Coin=0},Expect={},Limit={}}))
print("PASS: "..total.." independent native profile transitions including caps, history, retries and restore")
