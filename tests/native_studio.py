"""Run the actual Studio smoke + scheduler double in Luau CLI.

The source loader exposes three reviewed local files only. No Roblox service
or real task scheduler is available in the CLI. This is a smoke double.
"""
from pathlib import Path
import argparse
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
FILES=('TransactionManager.lua','tests/studio_mock.lua','tests/Smoke.server.lua')


def literal(text):
    for n in range(1,32):
        fence='='*n
        if ']'+fence+']' not in text:
            return '['+fence+'[\n'+text+']'+fence+']'
    raise ValueError('unrepresentable source')


def main():
    p=argparse.ArgumentParser();p.add_argument('luau',type=Path);p.add_argument('--optimization',type=int,choices=(0,1,2),default=1);args=p.parse_args()
    mapping='\n'.join(f'    ["{name}"]={literal((ROOT/name).read_text(encoding="utf-8"))},' for name in FILES)
    script='''local sources = {
'''+mapping+'''
}
local env=setmetatable({}, {__index=getfenv(0)})
env._G=env
function env.loadfile(name,mode,custom)
    local source=sources[name]
    if not source then return nil,"unreviewed file" end
    local fn,err=loadstring(source,"@"..name)
    if fn then setfenv(fn,custom or env) end
    return fn,err
end
function env.dofile(name) return assert(env.loadfile(name))() end
env.dofile("tests/studio_mock.lua")
'''
    with tempfile.TemporaryDirectory(prefix='tm-native-studio-') as tmp:
        runner=Path(tmp)/'runner.luau';runner.write_text(script,encoding='utf-8')
        subprocess.run([str(args.luau.resolve()),f'-O{args.optimization}',str(runner)],cwd=ROOT,check=True,timeout=30)
    print(f'PASS: native Luau O{args.optimization} Studio scheduler double')


if __name__=='__main__': main()
