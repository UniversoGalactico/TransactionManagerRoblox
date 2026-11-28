"""Adversarial restore campaign with an independent Python integer oracle.

The oracle deliberately accepts consistent alternative histories: a checkpoint
is not authenticated. Corruption, migration and an external cap pin are tested
separately. Generated cases never contain real player data.
"""
import argparse
from collections import Counter
import copy
import json
from functools import lru_cache
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from full_oracle import (ROOT, MAX, KEYS, Reference, choose_request, lua,
                         parse, sample_balance, valid_int, valid_key)


@lru_cache(maxsize=8192)
def quote(value):
    return json.dumps(value,ensure_ascii=True)


def fast_lua(value):
    # Cache scalar strings only, never mutable records or verdicts.
    if type(value) is str: return quote(value)
    if type(value) is dict: return '{'+','.join('['+fast_lua(k)+']='+fast_lua(v) for k,v in value.items())+'}'
    if type(value) is list: return '{'+','.join(fast_lua(v) for v in value)+'}'
    return lua(value)


def table(value):
    if type(value) is dict:
        return value
    if type(value) is list:
        return {i+1:v for i,v in enumerate(value) if v is not None}
    raise ValueError('not a table')


def checked_map(raw, zeros):
    raw=table(raw)
    if len(raw)>1024 or any(not valid_key(k) or not valid_int(v,0,MAX) for k,v in raw.items()):
        raise ValueError('map')
    return {k:int(v) for k,v in raw.items() if v!=0 or zeros}


def restore_reference(record, pin=None):
    """Return canonical record or None. Python integers never round on add/sub."""
    try:
        c=table(record)
        schema=c.get('Schema')
        if not valid_int(schema,1,2): return None
        legacy=schema==1
        allowed={'Schema','Balances','Revision','Receipts'} | (set() if legacy else {'Caps','HistoryBaseRevision'})
        if set(c)-allowed: return None
        if not valid_int(c.get('Revision'),0,MAX): return None
        rev=int(c['Revision'])
        current=checked_map(c.get('Balances'),False)
        if not legacy and 'Caps' not in c: return None
        caps=checked_map(c.get('Caps',{}),True)
        if pin is not None and checked_map(pin,True)!=caps: return None
        if any(current.get(k,0)>v for k,v in caps.items()): return None
        raw=table(c.get('Receipts'))
        n=len(raw)
        if n>32 or n>rev or any(type(k) not in (int,float) or not valid_int(k,1,n) for k in raw): return None
        if set(raw)!=set(range(1,n+1)): return None
        base=rev-n if legacy else c.get('HistoryBaseRevision')
        if not valid_int(base,0,rev) or n!=min(32,rev-base): return None
        receipts=[]
        ids=set()
        for i in range(1,n+1):
            tx=parse(raw[i])
            if tx is None or tx['Id'] in ids or tx['ExpectedRevision']!=rev-n+i-1: return None
            ids.add(tx['Id']);receipts.append(tx)
        # Reconstruct the initial state from summed integer deltas first, then
        # replay forward with the independent Reference model. Unlike the target,
        # no repeated reverse prepare/forward prepare steps are used.
        initial=dict(current)
        for tx in receipts:
            for k,d in tx['Changes'].items(): initial[k]=initial.get(k,0)-d
        initial={k:v for k,v in initial.items() if v}
        if len(initial)>1024 or any(v<0 or v>MAX or v>caps.get(k,MAX) for k,v in initial.items()): return None
        replay=Reference(initial,rev-n,caps)
        for tx in receipts:
            if replay.apply(tx)[1]!='applied': return None
        if replay.revision!=rev or replay.balances!=current: return None
        return {'Schema':2,'Balances':current,'Revision':rev,'Caps':caps,'HistoryBaseRevision':int(base),'Receipts':receipts}
    except (ValueError,TypeError,KeyError,OverflowError):
        return None


def valid_record(rng,profile):
    caps={k:rng.choice([0,1,20,MAX-1,MAX]) for k in rng.sample(KEYS,rng.randrange(len(KEYS)+1))}
    initial={k:sample_balance(rng,caps.get(k,MAX)) for k in KEYS}
    base=rng.choice([0,17,MAX-4,MAX-1000]) if profile%3==0 else rng.randrange(100)
    ref=Reference(initial,base,caps)
    # Force diverse valid prefixes, including full 32-receipt windows.
    for step in range(rng.randrange(0,70)):
        k=rng.choice(KEYS)
        before=ref.balances.get(k,0)
        after=sample_balance(rng,caps.get(k,MAX))
        if before==after: continue
        req={'Id':f'base-{profile}-{step}','ExpectedRevision':ref.revision,'Changes':{k:after-before}}
        if rng.randrange(2): req['Require']={k:before}
        if rng.randrange(2): req['Expect']={k:before}
        if rng.randrange(2): req['Limit']={k:after}
        ref.apply(req)
    return copy.deepcopy(ref.checkpoint())


def mutate(rng,original):
    c=copy.deepcopy(original)
    pin=copy.deepcopy(original['Caps']) if rng.randrange(3)==0 else None
    r=c['Receipts']
    selected=rng.choice(r) if r else None
    field=rng.choice(['Changes','Require','Expect','Limit'])
    k=rng.choice(KEYS)
    mode=rng.randrange(40)
    if mode==0: return c,pin,'valid-control'
    if mode==1: c['Schema']=rng.choice([0,3,True,'2',float('nan')])
    elif mode==2: c.pop('Revision')
    elif mode==3: c['Revision']=rng.choice([-1,MAX+1,0,c['Revision']+1,c['Revision']-1])
    elif mode==4: c.pop('Caps')
    elif mode==5: c['Caps'][k]=rng.choice([0,1,MAX,-1,MAX+1,True])
    elif mode==6: c['Caps'].pop(k,None)
    elif mode==7: c['Caps']={}
    elif mode==8: c['Caps']='invalid'
    elif mode==9: c.pop('HistoryBaseRevision')
    elif mode==10: c['HistoryBaseRevision']=rng.choice([-1,MAX+1,c['Revision']+1,c['Revision'],0])
    elif mode==11: c['HistoryBaseRevision']=max(0,c['HistoryBaseRevision']-1)
    elif mode==12: c['Balances'][k]=rng.choice([0,1,MAX,-1,MAX+1,True,float('nan')])
    elif mode==13: c['Balances'].pop(k,None)
    elif mode==14: c['Balances']={}
    elif mode==15: c['Balances']['bad key']=1
    elif mode==16: c['Unexpected']=True
    elif mode==17: c['Receipts']=[]
    elif mode==18 and r: del r[0]
    elif mode==19 and r: r.pop()
    elif mode==20 and r: del r[rng.randrange(len(r))]
    elif mode==21 and r:
        c['Receipts']={i+1:tx for i,tx in enumerate(r)};c['Receipts'].pop(rng.randrange(len(r))+1)
        c['Receipts'][len(r)+1]=copy.deepcopy(r[-1])
    elif mode==22 and r:
        c['Receipts']={i+1:tx for i,tx in enumerate(r)};c['Receipts']['foreign']=True
    elif mode==23 and r: r.append(copy.deepcopy(r[-1]))
    elif mode==24 and len(r)>1: r[0],r[-1]=r[-1],r[0]
    elif mode==25 and len(r)>1: r[0]['Id']=r[-1]['Id']
    elif mode==26 and selected: selected['ExpectedRevision']=rng.choice([-1,MAX+1,selected['ExpectedRevision']+1])
    elif mode==27 and selected: selected['Id']='bad id'
    elif mode==28 and selected: selected[field][k]=rng.choice([-MAX,-1,0,1,MAX,MAX+1,False,float('nan')])
    elif mode==29 and selected: selected[field].pop(k,None)
    elif mode==30 and selected: selected[field]={}
    elif mode==31 and selected: selected[field]='bad'
    elif mode==32 and selected: selected['Foreign']=True
    elif mode==33:
        # Legacy import is not authenticated; migrate only actual suffix.
        c['Schema']=1;c.pop('Caps');c.pop('HistoryBaseRevision')
    elif mode==34 and r:
        # Deliberate coherent truncation + adjusted base may be valid.
        del r[0];c['HistoryBaseRevision']=c['Revision']-len(r)
    elif mode==35: c['Caps'][k]=MAX;pin={**original['Caps'],k:0}
    elif mode==36: pin='invalid'
    elif mode==37: c['Receipts']='invalid'
    elif mode==38: c['Balances']={f'K{i}':1 for i in range(1025)}
    elif mode==39 and selected: selected[field]={f'K{i}':1 for i in range(65)}
    return c,pin,'mutation-'+str(mode)


HEADER='''local TM
if type(dofile)=="function" then TM=dofile("TransactionManager.lua") else TM=require("../../TransactionManager") end
local function equal(a,b)
    if type(a)~=type(b) then return false end
    if type(a)~="table" then return a==b end
    for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
    for k,v in pairs(b) do if not equal(v,a[k]) then return false end end
    return true
end
local accepted,rejected=0,0
local function test(rows)
    for _,row in ipairs(rows) do
        local ok,w=pcall(TM.restore,row[1],row[2])
        assert(ok==(row[3]~=nil),"restore verdict "..row[4].." got "..tostring(ok).." expected "..tostring(row[3]~=nil).." "..(ok and "" or tostring(w)))
        if ok then
            local cp=w:Checkpoint()
            assert(equal(cp,row[3]),"restore canonical state "..row[4])
            if #cp.Receipts>0 then
                local replay,status,rev,committed=w:Apply(cp.Receipts[1])
                assert(replay and status=="replayed" and rev==cp.Revision and committed==cp.Receipts[1].ExpectedRevision+1,"restored replay "..row[4])
                assert(equal(w:Checkpoint(),cp),"replay changed checkpoint "..row[4])
            end
            accepted=accepted+1
        else rejected=rejected+1 end
    end
end
'''


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--luau',type=Path)
    p.add_argument('--optimization',type=int,choices=(0,1,2),default=1)
    p.add_argument('--seed',type=int,default=411729)
    p.add_argument('--profiles',type=int,default=32)
    p.add_argument('--mutations',type=int,default=64)
    args=p.parse_args()
    assert 1<=args.profiles<=2000 and 1<=args.mutations<=512
    rng=random.Random(args.seed)
    outcomes=Counter()
    modes=Counter()
    with tempfile.TemporaryDirectory(prefix='.restore-fuzz-',dir=ROOT/'tests') as tmp:
        path=Path(tmp)/'cases.lua'
        for start in range(0,args.profiles,4):
            lines=[HEADER,'test({']
            for profile in range(start,min(start+4,args.profiles)):
                original=valid_record(rng,profile)
                assert restore_reference(original)==original,'invalid oracle control'
                for step in range(args.mutations):
                    record,pin,kind=mutate(rng,original)
                    expected=restore_reference(record,pin)
                    verdict='accepted' if expected is not None else 'rejected'
                    outcomes[verdict]+=1;modes[kind+'-'+verdict]+=1
                    label=f'{args.seed}/{profile}/{step}/{kind}'
                    lines.append(fast_lua([record,pin,expected,label])+',')
            lines+=['})','print("PASS: restore fuzz accepted="..accepted.." rejected="..rejected)']
            path.write_text('\n'.join(lines),encoding='utf-8')
            cmd=[str(args.luau.resolve()),f'-O{args.optimization}',str(path)] if args.luau else [sys.executable,str(ROOT/'tests/run.py'),str(path)]
            subprocess.run(cmd,cwd=ROOT,check=True,timeout=90)
    assert outcomes['accepted']>0 and outcomes['rejected']>0
    print('RESTORE FUZZ',args.seed,json.dumps(outcomes,sort_keys=True),'mode/outcome pairs',len(modes))
    if args.profiles*args.mutations>=2000:
        assert len({k.rsplit('-',1)[0] for k in modes})==40,'mutation modes not all reached'


if __name__=='__main__': main()
