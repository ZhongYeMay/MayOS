#!/usr/bin/python3
"""Additional non-root guard regressions. Run from a separate writable ext4 data volume.
Mocks are confined to space, mount identity and fault injection; the files, Ed25519
signature, directory checks and readback/atomic renames are real."""
from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from portable_fixtures import store as s, keys, fixture
from test_portable import reject

def expect(ok, label):
    assert ok, label
    print("PASS", label)

def capacity():
    block = 4096
    v = s.Volume('/data/apps','ext4','/data',(), '1', 0, 0, 5*block)
    files = {'bin/test':{'bytes':11}}
    def test(disk, home, *, shared, free_inodes=100, first=False, shared_fsid=False):
        def get(fd):
            return SimpleNamespace(f_fsid=1 if shared_fsid else fd, f_frsize=block,
                                   f_bavail=s.RESERVE//block + (home if fd==2 else disk),
                                   f_favail=free_inodes)
        with patch.object(s.os,'fstatvfs',side_effect=get), patch.object(s.os,'fstat',
             side_effect=lambda fd:SimpleNamespace(st_dev=1 if shared else fd)), \
             patch.object(s,'mount',return_value=('2','/home','ext4','/')):
            return s.budget(1,v,2,block+1,files,first=first)
    reject("same device false positive if counted separately", lambda:test(7,7,shared=True),message="共用")
    reject("first registry requires another block", lambda:test(8,8,shared=True,first=True),message="空间不足")
    reject("different st_dev, same filesystem ID", lambda:test(7,7,shared=False,shared_fsid=True),message="共用")
    reject("combined inode limit",lambda:test(20,20,shared=True,free_inodes=4),message="节点")
    reject("split registration volume low space",lambda:test(100,2,shared=False),message="用户分区")
    reject("split app volume low space",lambda:test(4,100,shared=False),message="安装分区")
    b=test(8,8,shared=True)
    expect(b.same_volume and b.target_bytes==8*block and b.home_after==b.target_after==s.RESERVE,
           "same volume rounds registry up and reserves once at exact boundary")
    b=test(5,4,shared=False,first=True)
    expect(not b.same_volume and b.home_bytes==4*block and b.target_after==b.home_after==s.RESERVE,
           "split volume reserves both devices separately at exact boundary")

def fixtures(home):
    os.environ['HOME']=str(home)
    secret,s.KEY=keys(home)
    ink,m=fixture(home,secret)
    ident=m['id']
    old=home/'old disk'
    new=home/'重新接入'
    original=old/'studio'
    target=new/'studio'
    original.mkdir(parents=True)
    (home/'Desktop').mkdir()
    reg=home/s.REGISTRY/(ident+'.json')
    shortcut=home/'Desktop'/(ident+'.maylink')
    real=s.mount
    def mount(fd):
        p=Path(os.readlink(f'/proc/self/fd/{fd}'))
        for i,base in enumerate((old,new),100):
            if p==base or base in p.parents:
                return (str(i),str(base),'ext4','/')
        return real(fd)
    volume_uuid='600bc5a1-d1db-4f8f-81dc-c772e91e70c7'
    with patch.object(s,'mount',side_effect=mount),patch.object(s,'ext4_uuid',return_value=volume_uuid), \
            patch.object(s,'volumes',return_value=[(str(new),'ext4')]):
        plan=s.preview(ink,original)
        expect(not reg.parent.exists() and plan.budget.same_volume,'preview did not create registry')
        for stage in (1,2):
            failure=[None]*(stage-1)+[s.Problem('changed-space')]
            with patch.object(s,'check_reserve',side_effect=failure):
                reject('reserve lost before activation step '+str(stage),s.install,plan,message='changed-space')
            expect(not list(reg.parent.iterdir()) and not list(original.iterdir()),'rollback both destinations '+str(stage))
        s.install(plan)
        s.create_shortcut(ident)
        raw=reg.read_bytes()
        link=shortcut.read_bytes()
        data=s.decode(raw)
        legacy=dict(data,volume=data['volume'][:5])
        reg.write_bytes(s.encode(legacy))
        with s.opened(s.load(ident)): pass
        print('PASS old record still opens exact original directory')
        reject('legacy record cannot infer new mount',s.prepare_reconnect,ident,message='未记录')
        reg.write_bytes(raw)
        old.rename(new)
        reject('no path fallback on mountpoint change',s.launch,ident)
        with patch.object(s,'ext4_uuid',return_value='00000000-1111-2222-3333-444444444444'):
            reject('same path, different UUID',s.prepare_reconnect,ident,message='未检测')
        with patch.object(s,'volumes',return_value=[(str(new),'ext4'),(str(home),'ext4')]):
            reject('ambiguous mounted aliases',s.prepare_reconnect,ident,message='多个')
        p=s.prepare_reconnect(ident)
        expect(p.destination==str(target) and raw==reg.read_bytes(),'read-only verified path preview in Chinese')
        reject('stale mount ID after preview',s.reconnect,replace(p,mount_id='456'),message='变化')
        reject('unconfirmed different selection',s.reconnect,replace(p,destination=str(home)),message='变化')
        resource=target/ident/'data/line.txt'
        content=resource.read_bytes()
        resource.chmod(0o600)
        resource.write_bytes(b'x'*len(content));resource.chmod(0o400)
        reject('rehash changed payload after preview',s.reconnect,p,message='摘要')
        resource.chmod(0o600);resource.write_bytes(content);resource.chmod(0o400)
        with patch.object(s.os,'replace',side_effect=OSError('write refused')):
            reject('registration write failed',s.reconnect,p,message='write refused')
        expect(reg.read_bytes()==raw and list(reg.parent.iterdir())==[reg],'no temporary records or registration changes after failures')
        with patch.object(s.subprocess,'Popen',wraps=s.subprocess.Popen) as calls:
            s.reconnect(p)
            expect(all(c.args[0][0]==s.OPENSSL for c in calls.call_args_list),'confirmation never launches app')
        expect(s.load(ident).location==str(target) and shortcut.read_bytes()==link,'only registration changes')
        expect(s.launch_shortcut(ident,shortcut).wait(4)==0,'old shortcut uses reverified new path')
        reject('replay previously confirmed path',s.reconnect,p)
        saved=reg.read_bytes()
        reg.write_bytes(saved.replace(b'Ink',b'Red',1))
        reject('tampered manifest before reconnect',s.prepare_reconnect,ident,message='签名')

if __name__=='__main__':
    capacity()
    with TemporaryDirectory(dir=Path.cwd(),prefix="portable-storage-") as d:
        fixtures(Path(d))
