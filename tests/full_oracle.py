"""Cross-feature differential testing against a Python arbitrary-precision model.

Generates bounded, reproducible scenarios, compares every result and balance,
checks the full checkpoint (all retained envelopes), and reloads periodically.
The Python reference uses a journal and recomputed candidate state, not the
implementation's staged-write or reverse-recovery algorithms.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAX = 2**53 - 1
KEYS = ('Coin', 'Gem', 'Sword', 'Potion', 'A', 'B', 'C', 'D')


def valid_int(v, low, high):
    return type(v) in (int, float) and low <= v <= high and v % 1 == 0


def valid_key(k):
    return type(k) is str and re.fullmatch(r'[A-Za-z0-9_:.\-]{1,64}', k) is not None


def parse(req):
    if type(req) is not dict or not set(req) <= {'Id','ExpectedRevision','Changes','Require','Expect','Limit'}:
        return None
    if not valid_key(req.get('Id')) or not valid_int(req.get('ExpectedRevision'),0,MAX):
        return None
    out={'Id':req['Id'],'ExpectedRevision':int(req['ExpectedRevision'])}
    for field in ('Changes','Require','Expect','Limit'):
        raw=req.get(field,{} if field!='Changes' else None)
        if type(raw) is not dict or len(raw)>64:
            return None
        if any(not valid_key(k) or not valid_int(v,-MAX if field=='Changes' else 0,MAX) for k,v in raw.items()):
            return None
        out[field]={k:int(v) for k,v in raw.items() if v!=0 or field in ('Expect','Limit')}
    return out if out['Changes'] else None


class Reference:
    def __init__(self, initial, base, caps):
        self.balances={k:v for k,v in initial.items() if v}
        self.revision=self.base=base
        self.caps=dict(caps)
        self.journal=[]
        self.archive=[]

    def apply(self, req):
        tx=parse(req)
        def reject(why): return False,why,self.revision,None
        if tx is None: return reject('invalid_request')
        old=next((r for r in self.journal if r['Id']==tx['Id']),None)
        if old is not None:
            if old==tx: return True,'replayed',self.revision,old['ExpectedRevision']+1
            return reject('id_conflict')
        if self.revision!=tx['ExpectedRevision']: return reject('revision_conflict')
        if self.revision==MAX: return reject('revision_exhausted')
        if any(self.balances.get(k,0)<v for k,v in tx['Require'].items()): return reject('requirement_failed')
        if any(self.balances.get(k,0)!=v for k,v in tx['Expect'].items()): return reject('expectation_failed')
        next_balances=dict(self.balances)
        for k,d in tx['Changes'].items(): next_balances[k]=next_balances.get(k,0)+d
        if any(v<0 for v in next_balances.values()): return reject('insufficient_balance')
        if any(v>MAX for v in next_balances.values()): return reject('balance_overflow')
        next_balances={k:v for k,v in next_balances.items() if v}
        if len(next_balances)>1024: return reject('asset_capacity')
        if any(next_balances.get(k,0)>v for k,v in self.caps.items()): return reject('profile_cap_exceeded')
        if any(next_balances.get(k,0)>v for k,v in tx['Limit'].items()): return reject('limit_exceeded')
        self.balances=next_balances
        self.revision+=1
        self.archive.append(tx)
        self.journal=self.archive[-32:]
        return True,'applied',self.revision,self.revision

    def checkpoint(self):
        return {'Schema':2,'Balances':self.balances,'Revision':self.revision,'Caps':self.caps,
                'HistoryBaseRevision':self.base,'Receipts':self.journal}


def lua(v):
    # Only synthetic ASCII strings enter this generator. All integers are
    # float literals to exercise binary64 even on Lua 5.4.
    if v is None: return 'nil'
    if type(v) is bool: return 'true' if v else 'false'
    if type(v) is str: return json.dumps(v,ensure_ascii=True)
    if type(v) is int: return str(v)+'.0'
    if type(v) is float:
        if math.isnan(v): return '(0/0)'
        if math.isinf(v): return '(1/0)' if v>0 else '(-1/0)'
        return repr(v)
    if type(v) is list: return '{'+','.join(lua(a) for a in v)+'}'
    if type(v) is dict: return '{'+','.join('['+lua(k)+']='+lua(a) for k,a in v.items())+'}'
    raise TypeError(v)


def sample_balance(rng, maximum=MAX):
    return rng.choice([0, min(1,maximum), min(2,maximum), maximum, max(0,maximum-1), rng.randrange(maximum+1),rng.randrange(min(50,maximum)+1)])


def copy_request(tx):
    return {k:dict(v) if type(v) is dict else v for k,v in tx.items()}


def choose_request(rng, ref, scenario, step):
    # Mix legitimate commands, changed retained IDs, and evicted original retries.
    if ref.archive and rng.randrange(6)==0:
        pool=ref.journal if rng.randrange(3) else ref.archive
        req=copy_request(rng.choice(pool))
        if rng.randrange(4)==0: req['ExpectedRevision']=ref.revision
        if rng.randrange(4)==0: req['Changes'][rng.choice(KEYS)]=rng.choice([-1,0,1,MAX])
        if rng.randrange(4)==0: req[rng.choice(['Require','Expect','Limit'])][rng.choice(KEYS)]=rng.choice([0,1,MAX])
        return req
    req={'Id':f'S{scenario}-T{step}','ExpectedRevision':ref.revision,'Changes':{}}
    for key in rng.sample(KEYS,rng.randint(1,4)):
        before=ref.balances.get(key,0)
        cap=ref.caps.get(key,MAX)
        mode=rng.randrange(12)
        if mode<4: # keep enough successful operations to exercise retained history
            after=sample_balance(rng,cap)
            delta=after-before
        elif mode==4: delta=-before-1
        elif mode==5: delta=MAX-before+1
        elif mode==6: delta=cap-before+1
        elif mode==7: delta=rng.choice([-MAX,MAX,-1,0,1])
        else: delta=rng.randint(-8,8)
        req['Changes'][key]=delta
    for field in ('Require','Expect','Limit'):
        if rng.randrange(3)==0:
            field_map={}
            for key in rng.sample(KEYS,rng.randint(1,3)):
                before=ref.balances.get(key,0)
                after=before+req['Changes'].get(key,0)
                if field=='Require': val=rng.choice([0,before,max(0,before-1),min(MAX,before+1)])
                elif field=='Expect': val=rng.choice([before,before,max(0,before-1),min(MAX,before+1)])
                else: val=rng.choice([0,MAX,max(0,min(MAX,after)),max(0,min(MAX,after-1))])
                field_map[key]=val
            req[field]=field_map
    if rng.randrange(10)==0 and ref.revision>0: req['ExpectedRevision']=ref.revision-1
    if rng.randrange(12)==0:
        defect=rng.randrange(10)
        if defect==0: req['Id']='bad id'
        elif defect==1: req['ExpectedRevision']=-1
        elif defect==2: req['Changes']={}
        elif defect==3: req['Changes']={'Coin':0}
        elif defect==4: req['Changes']={'Coin':float('nan')}
        elif defect==5: req['Changes']={'Coin':1.5}
        elif defect==6: req['Changes']={'Coin':True}
        elif defect==7: req['Require']={'Coin':-1}
        elif defect==8: req['Extra']=True
        else: req['Limit']={'Coin':MAX+1}
    return req


HEADER='''local TM
if type(dofile)=="function" then TM=dofile("TransactionManager.lua") else TM=require("../TransactionManager") end
local function equal(a,b)
    if type(a)~=type(b) then return false end
    if type(a)~="table" then return a==b end
    for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
    for k,v in pairs(b) do if not equal(v,a[k]) then return false end end
    return true
end
local total=0
local function scenario(initial,base,caps,ops,id)
    local wallet=TM.new(initial,base,caps)
    for step,op in ipairs(ops) do
        local ok,why,rev,commit=wallet:Apply(op[1])
        local expected=op[2]
        assert(ok==expected[1] and why==expected[2] and rev==expected[3] and commit==expected[4],"result "..id..":"..step.." got "..tostring(why).." expected "..tostring(expected[2]))
        local snap=wallet:Snapshot()
        assert(snap.Revision==rev and equal(snap.Balances,op[3]),"balances "..id..":"..step)
        if op[4] then
            local actual=wallet:Checkpoint()
            assert(equal(actual,op[4]),"checkpoint "..id..":"..step)
            wallet=TM.restore(actual,caps)
            assert(equal(wallet:Checkpoint(),op[4]),"restore "..id..":"..step)
            if #actual.Receipts>0 then
                table.remove(actual.Receipts,1)
                assert(not pcall(TM.restore,actual,caps),"truncated history accepted")
            end
        end
        total=total+1
    end
    local before=wallet:Checkpoint()
    wallet:Close()
    assert(not wallet:Apply({Id="closed",ExpectedRevision=wallet:GetRevision(),Changes={Coin=1}}))
    assert(equal(wallet:Checkpoint(),before),"closed mutation")
end
'''


def batch(rng, start, count, steps, statuses):
    lines=[HEADER]
    for scenario in range(start,start+count):
        caps={k:rng.choice([0,1,99,MAX-1,MAX]) for k in rng.sample(KEYS,rng.randrange(len(KEYS)+1))}
        initial={k:sample_balance(rng,caps.get(k,MAX)) for k in KEYS}
        base=rng.choice([0,17,MAX-4,MAX-steps,MAX-1000]) if scenario%5==0 else rng.randrange(100)
        ref=Reference(initial,base,caps)
        lines.append('scenario('+lua(initial)+','+lua(base)+','+lua(caps)+',{')
        for step in range(steps):
            req=choose_request(rng,ref,scenario,step)
            result=ref.apply(req)
            statuses[result[1]]+=1
            cp=ref.checkpoint() if step%29==0 or step==steps-1 else None
            lines.append(lua([req,list(result),ref.balances,cp])+',')
        lines.append('},'+str(scenario)+')')
    lines.append('print("PASS: Python full oracle transitions "..total)')
    return '\n'.join(lines)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--luau',type=Path)
    p.add_argument('--optimization',type=int,choices=(0,1,2),default=1)
    p.add_argument('--seed',type=int,default=410327)
    p.add_argument('--scenarios',type=int,default=48)
    p.add_argument('--steps',type=int,default=500)
    args=p.parse_args()
    assert 1<=args.scenarios<=1000 and 1<=args.steps<=2000
    rng=random.Random(args.seed)
    statuses=Counter()
    # Separate temporary file per batch; no generated files retained in distribution.
    with tempfile.TemporaryDirectory(prefix='.oracle-',dir=ROOT/'tests') as temp:
        path=Path(temp)/'cases.lua'
        # Luau relative require resolves from this nested temporary directory.
        for start in range(0,args.scenarios,4):
            content=batch(rng,start,min(4,args.scenarios-start),args.steps,statuses)
            content=content.replace('require("../TransactionManager")','require("../../TransactionManager")',1)
            path.write_text(content,encoding='utf-8')
            cmd=[str(args.luau.resolve()),f'-O{args.optimization}',str(path)] if args.luau else [sys.executable,str(ROOT/'tests/run.py'),str(path)]
            subprocess.run(cmd,cwd=ROOT,check=True,timeout=90)
    print('FULL ORACLE',args.seed,sum(statuses.values()),json.dumps(statuses,sort_keys=True))
    if args.scenarios>=48:
        required={'applied','replayed','id_conflict','invalid_request','revision_conflict','revision_exhausted','requirement_failed','expectation_failed','insufficient_balance','balance_overflow','profile_cap_exceeded','limit_exceeded'}
        assert required<=set(statuses),f'missing required coverage: {required-set(statuses)}'


if __name__=='__main__': main()
