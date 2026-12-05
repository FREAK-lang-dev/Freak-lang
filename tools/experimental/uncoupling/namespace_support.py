"""Enumerated mounts for the installed pilot; no filesystem-wide compiler exposure."""
from pathlib import Path
import json, os, re, subprocess, sysconfig
def mount_list(install):
    host=json.loads((install/'phase2/lab-qualification.json').read_text())['host']
    entries={}
    def add(path):
        q=Path(os.path.normpath(path))
        for p in list(q.parents)[::-1]+[q]:
            if p.is_symlink():
                dest=os.readlink(p)
                entries[str(p)]=('symlink',dest,str(p))
                target=Path(dest)
                if not target.is_absolute(): target=p.parent/target
                add(target/q.relative_to(p))
                return
        assert q.is_file() or q.is_dir(),q
        entries[str(q)]=('ro-bind',str(q),str(q))
    for role in (*host['sysroot'].values(),*host['lld']['loader_dependencies'].values()):
        add(role['path'])
    stdlib=Path(sysconfig.get_path('stdlib'))
    add(stdlib)
    bins=['/usr/bin/python3','/usr/bin/openssl']
    for tool in bins:add(tool)
    known=[install/'bin/freak',*map(lambda p: Path(p).resolve(),bins)]
    for m in ['_hashlib','_struct','_posixsubprocess','math','_json','_bisect','_datetime','_random',
              'binascii','select','zlib','_lzma','_bz2','_blake2','_sha2','_sha3']:
        known+=list(stdlib.glob('lib-dynload/'+m+'.*.so'))
    for binary in known:
        raw=subprocess.check_output(['/usr/bin/ldd',str(binary)],text=True,env={'LC_ALL':'C','PATH':'/usr/bin'})
        assert 'not found' not in raw,raw
        for p in re.findall(r'(?:=>\s*|^\s*)(/[^\s]+)\s+\(0x[0-9a-f]+\)',raw,re.M):
            add(p)
    forbidden=re.compile(r'(?:clang(?:\+\+|-cl|-\d+)?|gcc(?:-\d+)?|g\+\+(?:-\d+)?|cc|c\+\+|libclang[^/]*)\Z')
    for k in (install,stdlib): assert not any(forbidden.fullmatch(p.name) for p in k.rglob('*')),k
    assert not any(forbidden.fullmatch(Path(x[-1]).name) for x in entries.values())
    return sorted(entries.values(),key=lambda x: (x[0]=='symlink',x[-1]))
def prefix(install,cwd,env,mounts):
    args=['/usr/bin/bwrap','--die-with-parent','--clearenv','--unshare-pid','--tmpfs','/',
          '--dev','/dev','--proc','/proc','--tmpfs','/tmp','--ro-bind',str(install),str(install),
          '--bind',str(cwd),str(cwd),'--chdir',str(cwd)]
    for k,v in (env|dict(HOME='/tmp',TMPDIR='/tmp')).items():
        args+=['--setenv',k,v]
    for action,host,dest in mounts: args+=['--'+action,host,dest]
    return args+['--']
