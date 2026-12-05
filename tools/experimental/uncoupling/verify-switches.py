"""One standalone project: source, backend and profile selections must not cross-admit."""
from pathlib import Path
import hashlib, json, os, subprocess,sys
from namespace_support import mount_list,prefix
install=Path(sys.argv[1]).resolve(strict=True)
cwd=Path(sys.argv[2]).absolute();cwd.mkdir(mode=0o700,parents=True,exist_ok=False)
env={'PATH':'','LC_ALL':'C','LANG':'C','FREAK_STD':'bundled','FREAK_EXPERIMENTAL_ELF':'phase2',
     'FREAK_IRBUILDER_TRACE':'1','FREAK_PLAIN':'1','NO_COLOR':'1'}
mounts=mount_list(install)
outer=prefix(install,cwd,env,mounts)
(cwd/'probe.fk').write_text('task main() { say "SWITCH-PROOF" }\n')
def run(mode,opt,expected_hit):
    p=subprocess.run([*outer,str(install/'bin/freak'),'run','probe.fk',mode,'--opt='+opt,'--lto=off'],
                     text=True,capture_output=True,timeout=60)
    assert p.returncode==0 and '\nSWITCH-PROOF\n' in p.stdout and ('run cache hit' in p.stdout)==expected_hit,(p.stdout,p.stderr)
    r=json.loads((cwd/'probe.phase2.freak-phase2-receipt').read_bytes())
    proof=json.loads((cwd/'probe.phase2.link.json').read_bytes())
    assert r['fingerprint']==proof['fingerprint'] and proof['native_pack']['qualification']['profile']=='O'+opt
    return dict(mode=mode,opt=opt,warm=expected_hit,fingerprint=r['fingerprint'],stdout=p.stdout,
                artifact=hashlib.sha256((cwd/'probe.phase2').read_bytes()).hexdigest())
rows=[]
for mode,opt in [('--llvm','0'),('--llvm-text','0'),('--llvm-text','2'),('--llvm-text','3')]:
    a=run(mode,opt,False);b=run(mode,opt,True)
    assert a['fingerprint']==b['fingerprint']
    rows.extend((a,b))
assert len({r['fingerprint'] for r in rows})==4
(cwd/'rows.json').write_text(json.dumps(rows,indent=2))
print('Same-project route and profile changes miss; unchanged verified runs hit.')
