"""QA21 preview-only fail-closed source contracts, never a VM or fake evidence."""
from copy import deepcopy
from pathlib import Path
import runpy
qa=Path(__file__).resolve().parent
n=runpy.run_path(str(qa/"preview-native.py"));w=runpy.run_path(str(qa/"preview-check.py"))
def rejects(f):
    try:f()
    except (ValueError,KeyError,TypeError):return
    raise AssertionError("unsafe preview accepted")
A=n["NAMES_A"];B=n["NAMES_B"];assert len(A+B)==17 and len(set(A+B))==17 and "oobe-account" not in B
assert len(n["OOBE"])==10 and "account" in n["OOBE"]
rejects(lambda:n["main"]([]));rejects(lambda:w["main"]([]))
def record():return {"capture_order":list(B),"captures":dict.fromkeys(B,{}),"third_party_notify_send":True,"real_notification_center":True}
class Proc:
    def __init__(self):self.code=None;self.exitcode=0
    def poll(self):return self.code
    def wait(self,timeout):assert timeout==20;self.code=self.exitcode;return self.code
class Q:
    def __init__(self,action="clean",quit="ack"):
        self.p=Proc();self.diag={"phase":"installed","stage":"shutdown","last_gate":"notification","active_gate":"none"};self.events=[];self.calls=[]
        self.action=action;self.quit=quit
    def call(self,cmd):
        self.calls.append(cmd)
        if cmd=="system_powerdown":return {} if self.action!="bad-acpi" else {"invalid":True}
        assert cmd=="quit"
        if self.quit=="ack":return {}
        if self.quit=="event":
            self.events.append({"event":"SHUTDOWN","data":{"guest":False,"reason":"host-qmp-quit"}})
            raise ValueError("QMP ended before required receipt")
        if self.quit=="bad-event":
            self.events.append({"event":"SHUTDOWN","data":{"guest":True,"reason":"guest-shutdown"}})
            raise ValueError("QMP ended before required receipt")
        if self.quit=="bad-ack":return {"unexpected":True}
        if self.quit=="nonzero":self.p.exitcode=2;return {}
        if self.quit=="no-receipt":raise ValueError("QMP ended before required receipt")
        raise AssertionError()
    def wait_shutdown(self):
        if self.action=="clean":
            self.events.append({"event":"SHUTDOWN","data":{"guest":True,"reason":"guest-shutdown"}});self.p.code=0;return
        if self.action=="bad-exit":self.p.code=2;raise ValueError("guest QEMU exit was not clean")
        if self.action=="unexpected":raise ValueError("missing QMP reply")
        if self.action=="unexpected-shutdown":
            self.events.append({"event":"SHUTDOWN","data":{"guest":False,"reason":"host-signal"}})
        raise ValueError("QMP timed out")
finish=n["finish_preview_vm"]
for action,quit,term,guest,calls in (("clean","ack","guest-acpi-clean",True,["system_powerdown"]),("timeout","ack","host-qmp-quit-ack-exit-zero",False,["system_powerdown","quit"]),("timeout","event","host-qmp-quit-event-exit-zero",False,["system_powerdown","quit"])):
    q=Q(action,quit);assert finish(q,record())=={"guest_shutdown":guest,"preview_termination":term} and q.calls==calls
bad=0
for change in ({"phase":"installer"},{"stage":"guest"},{"last_gate":"bell"},{"active_gate":"power"}):
    q=Q();q.diag.update(change);rejects(lambda:finish(q,record()));assert q.calls==[];bad+=1
for change in ({"capture_order":list(reversed(B))},{"captures":dict.fromkeys(B[:-1],{})},{"real_notification_center":False},{"third_party_notify_send":False}):
    q=Q();r=record();r.update(change);rejects(lambda:finish(q,r));assert q.calls==[];bad+=1
q=Q();q.p.code=0;rejects(lambda:finish(q,record()));assert q.calls==[];bad+=1
q=Q();q.events.append({"event":"SHUTDOWN"});rejects(lambda:finish(q,record()));assert q.calls==[];bad+=1
for action,quit,allowed_calls in (("bad-acpi","ack",["system_powerdown"]),("bad-exit","ack",["system_powerdown"]),("unexpected","ack",["system_powerdown"]),("unexpected-shutdown","ack",["system_powerdown"]),("timeout","bad-event",["system_powerdown","quit"]),("timeout","bad-ack",["system_powerdown","quit"]),("timeout","nonzero",["system_powerdown","quit"]),("timeout","no-receipt",["system_powerdown","quit"])):
    q=Q(action,quit);rejects(lambda:finish(q,record()));assert q.calls==allowed_calls;bad+=1
assert bad==18
print("PASS 3 honest bounded owned-QMP cleanup classes / 18 fail-closed guards; call-edge fixture only.")
def phase(opt):
    fd={"firmware-code":"ro","firmware-vars":"rw","sealed-base":"ro","disposable-top":"rw"}
    if opt:fd["verified-optical"]="ro"
    return {"paused_graph":True,"pre_cpu_uart_bytes":0,"no_nic":True,"no_share":True,"guest_shutdown":True,"optical":opt,"exit_code":0,"fd_access":{k:{"access":v,"count":1} for k,v in fd.items()}}
def receipts():
    b={"schema":1,"variant":w["VARIANT"],"source_tree":w["TREE"],"release":"0.5.4","source_lock_sha256":w["SOURCE"],"payload":"esd","bios_catalog":True,"uefi_catalog":True,"hp5":False,"iso_sha256":"a"*64,"root_sha256":"b"*64,"sdk_sha256":"c"*64,"seat_receipt":"debian/local-seat.json"}
    a,d=phase(True),phase(False)
    a.update({k:True for k in ("media_verified","blank_disk_checked","explicit_native_confirmation","zero_prior_write")})
    d.update({k:True for k in ("native_oobe","installed_no_iso","classic_desktop","about","classic_appearance","ordinary_linux_shell","third_party_notify_send","real_notification_center")})
    d["all_oobe_pages"]=list(n["OOBE"]);d["preview_termination"]="guest-acpi-clean"
    for x,ns in ((a,A),(d,B)):
        x["captures"]={v:{"sha256":f"{i+1 if x is a else i+20:064x}","origin":"QMP screendump PNG","width":1920,"height":1080} for i,v in enumerate(ns)};x["capture_order"]=list(ns)
    native={k:b[k] for k in ("schema","variant","source_tree","source_lock_sha256","iso_sha256")}
    native.update({"virtual_disk_bytes":32*(1<<30),"sealed_input_unchanged":True,"preview_only":True,"full_qa_passed":False,"power_panel_verified":False,"sealed_base_sha256":"d"*64,"phase_a":a,"phase_b":d,"install_disk":{"stock_gpt_verified":True,"slot_a_sha256":b["root_sha256"],"inactive_b_zero":True,"home_ext4":True}})
    pk={k:{} for k in ("fastfetch","libyyjson0","libc6","libgcc-s1","gcc-14-base","linux-image-6.12.122+deb13-amd64")};pk["fastfetch"]={"Architecture":"amd64","Version":"2.40.4+dfsg-1","SHA256":"bcb27d235d2a44b18a44345b5667d382d945891fd3d1b5d8bc4e003c32f44"}
    # The signed exact value originates in existing witness contract, not fabricated authority.
    pk["fastfetch"]["SHA256"]="bcb27d235d2a44b18a44345b5667d382d945891fd3d1b53b1d8bc4e003c32f44"
    package={"proof":"signed APT closure plus installed byte comparison, not execution","fastfetch_sha256":"e"*64,"package_versions":pk}
    seat={"root_sha256":b["root_sha256"],"members":{"/etc/pam.d/runuser":{"sha256":"0e69c94e9e228b89d6fcdc99d736943adf17b1bdef61a75b43122ab73d6ef8e1","mode":0o644,"size":396}}}
    return b,native,package,seat
verify=w["verify_schema"]
for label,guest in (("guest-acpi-clean",True),("host-qmp-quit-ack-exit-zero",False),("host-qmp-quit-event-exit-zero",False)):
    b,r,p,s=receipts();r["phase_b"].update(preview_termination=label,guest_shutdown=guest)
    assert set(verify(b,r,p,s))==set(A+B)
def invalid(path,value):
    b,r,p,s=receipts();t=r
    for key in path[:-1]:t=t[key]
    t[path[-1]]=value;rejects(lambda:verify(b,r,p,s))
cases=[
 (("preview_only",),False),(("full_qa_passed",),True),(("power_panel_verified",),True),(("sealed_base_sha256",),"wrong"),
 (("sealed_input_unchanged",),False),(("source_tree",),"x"),(("source_lock_sha256",),"x"),(("virtual_disk_bytes",),64<<30),
 (("phase_a","guest_shutdown"),False),(("phase_a","zero_prior_write"),False),(("phase_a","explicit_native_confirmation"),False),
 (("phase_a","optical"),False),(("phase_a","capture_order"),list(reversed(A))),
 (("phase_b","preview_termination"),"signal-kill"),(("phase_b","guest_shutdown"),False),(("phase_b","exit_code"),2),
 (("phase_b","optical"),True),(("phase_b","no_nic"),False),(("phase_b","no_share"),False),(("phase_b","paused_graph"),False),
 (("phase_b","fd_access","sealed-base","access"),"rw"),(("phase_b","fd_access","sealed-base","count"),0),
 (("phase_b","all_oobe_pages"),list(n["OOBE"][:-1])),(("phase_b","capture_order"),list(reversed(B))),
 (("phase_b","real_notification_center"),False),(("phase_b","third_party_notify_send"),False),(("phase_b","ordinary_linux_shell"),False),
 (("phase_b","captures",B[0],"origin"),"fixture"),(("phase_b","captures",B[0],"width"),1280),
 (("install_disk","inactive_b_zero"),False),(("install_disk","home_ext4"),False)]
for path,value in cases:invalid(path,value)
b,r,p,s=receipts();del r["phase_b"]["captures"][B[0]];rejects(lambda:verify(b,r,p,s))
b,r,p,s=receipts();r["phase_b"]["captures"]["oobe-account"]=dict(r["phase_b"]["captures"][B[0]]);rejects(lambda:verify(b,r,p,s))
b,r,p,s=receipts();r["phase_b"]["captures"][B[1]]["sha256"]=r["phase_b"]["captures"][B[0]]["sha256"];rejects(lambda:verify(b,r,p,s))
print("PASS 3 preview metadata classes / 34 independent schema negative contracts; not guest evidence, no PNG/VM generated.")
