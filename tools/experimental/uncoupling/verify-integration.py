"""Public installed CLI Phase 2 smoke matrix with conservative isolated fixtures."""
import concurrent.futures, hashlib, json, os, re, subprocess, sys
from pathlib import Path
install=Path(sys.argv[1]).resolve(strict=True)
root=Path(sys.argv[2]).absolute()
root.mkdir(mode=0o700,parents=True,exist_ok=False)
freak=install/'bin/freak'
env=dict(HOME=str(root/'home'),PATH='',LC_ALL='C',LANG='C',FREAK_STD='bundled',
         FREAK_EXPERIMENTAL_ELF='phase2',FREAK_IRBUILDER_TRACE='1',NO_COLOR='1',FREAK_PLAIN='1')
(root/'home').mkdir(mode=0o700)
namespaced='--namespace' in sys.argv
if namespaced:
    from namespace_support import mount_list,prefix
    mounts=mount_list(install)
    (root/'namespace-mounts.json').write_text(json.dumps(mounts,indent=2))
    hostworld=prefix(install,root,env,mounts)
    independent='/usr/bin/python3'
    check='import os,shutil; x=("clang","clang++","clang-cl","clang-19","gcc","g++","cc"); assert not any(shutil.which(i) or os.path.lexists("/usr/bin/"+i) or os.path.lexists("/bin/"+i) for i in x); print("No Clang or C compiler in PATH or standard locations")'
    control=subprocess.run([*hostworld,independent,'-I','-c',check], text=True,capture_output=True,timeout=10)
    assert control.returncode==0,(control.stdout,control.stderr)
    (root/'namespace-control.txt').write_text(control.stdout)
def tool(argv,cwd,timeout):
    if namespaced: argv=[*prefix(install,cwd,env,mounts),*argv]
    return subprocess.run(argv,env=env,cwd=cwd,capture_output=True,text=True,timeout=timeout)
base='task main() { say "PHASE2-A" }\n'
def invoke(cwd,mode,opt,action,expect, *,hit=False,source='probe.fk',extra=()):
    route='--llvm' if mode=='native' else '--llvm-text'
    p=tool([str(freak),action,source,route,'--opt='+opt,'--lto=off',*extra],cwd,60)
    if expect is not None:
        assert p.returncode==0,(p.returncode,p.stdout,p.stderr)
        if action=='run':
            assert f'\n{expect}\n' in p.stdout and ('run cache hit' in p.stdout)==hit,(p.stdout,p.stderr)
    else:
        assert p.returncode!=0,(p.stdout,p.stderr)
    return dict(exit=p.returncode,stdout=p.stdout,stderr=p.stderr)
def job(pair):
    mode,opt=pair
    cwd=root/(mode+'-O'+opt)
    cwd.mkdir(mode=0o700)
    src=cwd/'probe.fk'
    src.write_text(base)
    output=cwd/'probe.phase2'
    receipt=cwd/'probe.phase2.freak-phase2-receipt'
    proof=cwd/'probe.phase2.link.json'
    r={}
    for step,marker,hit in [('cold','PHASE2-A',False),('warm','PHASE2-A',True),('edited','PHASE2-B',False),('edited-warm','PHASE2-B',True)]:
        if step=='edited':
            before=src.stat()
            src.write_text(base.replace('PHASE2-A','PHASE2-B'))
            os.utime(src,ns=(before.st_atime_ns,before.st_mtime_ns))
            assert src.stat().st_size==before.st_size and src.stat().st_mtime_ns==before.st_mtime_ns
        if hit:
            old=(output.read_bytes(),receipt.read_bytes(),proof.read_bytes())
        q=invoke(cwd,mode,opt,'run',marker,hit=hit)
        info=json.loads(proof.read_bytes())
        recorded=json.loads(receipt.read_bytes())
        assert info['lane']==recorded['lane']=='phase2-elf-v1'
        assert info['artifact']['sha256']==hashlib.sha256(output.read_bytes()).hexdigest()==recorded['artifact']['sha256']
        assert recorded['link_proof']==hashlib.sha256(proof.read_bytes()).hexdigest()
        assert info['native_pack']['qualification']['profile']=='O'+opt
        if hit: assert old==(output.read_bytes(),receipt.read_bytes(),proof.read_bytes())
        else:
            assert ('irbuilder: irbuilder' if mode=='native' else 'irbuilder: text (--llvm-text)') in q['stdout']
        r[step]=dict(**q,proof=info,receipt=recorded)
    d=cwd/'build-only';d.mkdir(mode=0o700);(d/'probe.fk').write_text(base)
    r['build']=invoke(d,mode,opt,'build','PHASE2-A')
    ran=tool([d/'probe.phase2'],d,5)
    assert (ran.returncode,ran.stdout,ran.stderr)==(0,'PHASE2-A\n','')
    assert not (d/receipt.name).exists()
    (cwd/'evidence.json').write_text(json.dumps(r,indent=2))
    print(mode,opt,"verified build cold hit edit miss hit, exact outputs",flush=True)
    return (mode,opt)
def legacy_control(preflight):
    legacy=root/'legacy-without-clang'
    legacy.mkdir(mode=0o700)
    legacy_environment={k:v for k,v in env.items() if k!='FREAK_EXPERIMENTAL_ELF'}
    for action in ('build','run'):
        directory=legacy/action
        directory.mkdir(mode=0o700)
        (directory/'probe.fk').write_text(base)
        legacy_world=prefix(install,directory,legacy_environment,mounts)
        result=subprocess.run([*legacy_world,freak,action,'probe.fk','--llvm-text',
                               '--opt=0','--lto=off'], cwd=directory, text=True,
                              capture_output=True, timeout=30)
        diagnostic=result.stdout+result.stderr
        assert result.returncode!=0, result
        entries={x.name for x in directory.iterdir()}
        if preflight:
            assert 'Clang was not found' in diagnostic, result
            assert entries=={'probe.fk'}, entries
        else:
            # The older stacked base has no early preflight: build can
            # leave textual IR and run reports an empty compiler command.
            # Both still must refuse and produce no binary or receipt.
            assert ('supported Clang executable was not found' in diagnostic
                    or (action=='run' and 'empty or NUL-containing OS argument' in diagnostic)), result
            assert entries in ({'probe.fk'}, {'probe.fk','probe.fk.ll'}), entries
            if 'probe.fk.ll' in entries:
                ir=directory/'probe.fk.ll'
                assert ir.is_file() and not ir.is_symlink() and ir.stat().st_mode & 0o111==0
    print('Ordinary build/run remain on the legacy Clang-required route.',flush=True)


if __name__=='__main__':
    pairs=[(mode,opt) for mode in ('native','text') for opt in ('0','2','3')]
    if '--legacy-control-only' in sys.argv:
        assert namespaced
        legacy_control('--legacy-preflight' in sys.argv)
        sys.exit(0)
    wanted=[x for x in sys.argv[3:] if x not in ('--namespace','--legacy-preflight')]
    if wanted: pairs=[tuple(x.split(':')) for x in wanted]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        completed=list(pool.map(job,pairs))
    print('Complete rows:',completed)
    if namespaced and not wanted:
        refused=root/'unsupported'
        refused.mkdir(mode=0o700)
        (refused/'probe.fk').write_text(base)
        for args in (('--c','--opt=0','--lto=off'),
                     ('--llvm','--opt=1','--lto=off')):
            result=tool([str(freak),'build','probe.fk',*args],refused,20)
            assert result.returncode!=0 and 'Phase 2 ELF' in result.stdout+result.stderr, result
            assert sorted(x.name for x in refused.iterdir())==['probe.fk']
        print('Unsupported code generation is refused without output or fallback.')
        legacy_control("--legacy-preflight" in sys.argv)
