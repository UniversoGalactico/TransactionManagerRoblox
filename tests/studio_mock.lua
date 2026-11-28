-- Executes the exact smoke script with serial scheduler doubles.
-- Not a replacement for running Roblox Studio.
local TM=dofile("TransactionManager.lua")
local function run(studio,reverse)
    local output,tasks={},{}
    local env=setmetatable({
        game={GetService=function(_,name) assert(name=="RunService") return {IsStudio=function() return studio end} end},
        script={Parent={TransactionManager="module"}},
        require=function(name) assert(name=="module" and studio) return TM end,
        task={spawn=function(fn) tasks[#tasks+1]=fn end,wait=function()
            while #tasks>0 do table.remove(tasks,reverse and #tasks or 1)() end
        end},
        print=function(text) output[#output+1]=text end,
    },{__index=_G})
    assert(loadfile("tests/Smoke.server.lua","t",env))()
    assert(#tasks==0)
    if studio then
        assert(#output==1 and output[1]=="[TransactionManager TEST] PASS: 22 checks")
    else
        assert(#output==0)
    end
end
run(false,false)
run(true,false)
run(true,true)
print("PASS: exact Studio smoke script in serial scheduler doubles; non-Studio exits")
