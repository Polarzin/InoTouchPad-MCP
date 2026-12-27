"""Call existing offline InoTouchPad Qt slots on its GUI thread (SPC6 only)."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import threading
import time
import os
import uuid
import subprocess
import importlib.util
import re

REQUEST_ACTIONS=('design','simulator-press','simulator-release','simulator-inspect','simulator-click','simulator-input','simulator-read','simulator-screenshot','inspect','open','compile','simulate','simulate-online','stop-simulator','cancel-modal','confirm-upgrade','clear-unknown','reload-service','session-close','save-close')
RECOVERY_ACTIONS=('inspect','stop-simulator','cancel-modal','confirm-upgrade','clear-unknown','reload-service','session-close','save-close')
EDITOR_SHA256='39c0ca494f762e46794e2c21fc1ce31aed0937ec2316235dcd9950d04918442a'


def process_identity(pid):
    """Read the executable and creation time, so a recycled PID is not ownership."""
    import ctypes as c
    from ctypes import wintypes as w
    kernel=c.WinDLL('kernel32',use_last_error=True)
    kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)]
    kernel.GetProcessTimes.argtypes=[w.HANDLE,*([c.POINTER(w.FILETIME)]*4)]
    process=kernel.OpenProcess(0x1000,False,int(pid))
    if not process:raise c.WinError(c.get_last_error())
    try:
        size=w.DWORD(32768);image=c.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(process,0,image,c.byref(size)):raise c.WinError(c.get_last_error())
        times=[w.FILETIME() for _ in range(4)]
        if not kernel.GetProcessTimes(process,*(c.byref(value) for value in times)):raise c.WinError(c.get_last_error())
        return {'pid':int(pid),'executable':str(Path(image.value).resolve()),
                'created':str((times[0].dwHighDateTime<<32)|times[0].dwLowDateTime)}
    finally:kernel.CloseHandle(process)


def same_process(identity):
    if not identity:return False
    try:
        current=process_identity(identity['pid'])
        return (current['pid']==identity['pid'] and current['executable']==identity['executable']
                and str(current['created'])==str(identity['created']))
    except (OSError,KeyError,ValueError):return False


def read_json(path, default=None):
    deadline = time.monotonic() + 1.0
    while True:
        try:
            return json.loads(path.read_text(encoding='utf8'))
        except FileNotFoundError:
            return {} if default is None else default
        except PermissionError as error:
            # Windows can refuse a read briefly while another process replaces the IPC file.
            if (os.name != 'nt' or getattr(error, 'winerror', None) not in (None, 5, 32, 33)
                    or time.monotonic() >= deadline):
                raise
            time.sleep(0.025)


def environment_check(install_dir, frida_path=None):
    """Report prerequisites without starting the editor or loading a project."""
    checks={'python':{'available':True,'executable':sys.executable,'version':sys.version.split()[0]}}
    if frida_path:sys.path.insert(0,str(frida_path.resolve()))
    try:
        import frida
        checks['frida']={'available':True,'version':getattr(frida,'__version__',None),'module':str(frida.__file__)}
    except (ImportError,OSError) as error:checks['frida']={'available':False,'reason':str(error)}
    if not install_dir:
        checks['editor']={'available':False,'reason':'Set HMI_INSTALL_DIR or specify install_dir'}
        return {'ready':False,'install_dir':None,'checks':checks}
    install_dir=install_dir.resolve()
    executable=install_dir/'InoTouchPad.exe'
    digest=hashlib.sha256(executable.read_bytes()).hexdigest() if executable.is_file() else None
    checks['editor']={'available':digest==EDITOR_SHA256,'path':str(executable),'sha256':digest,
                      'version':'InoTouchPad V1R7C01SPC6 (1.7.1.6-5)' if digest==EDITOR_SHA256 else None}
    if digest!=EDITOR_SHA256:checks['editor']['reason']='Editor is missing' if digest is None else 'Editor version is not the verified SPC6 build'
    return {'ready':all(item['available'] for item in checks.values()),'install_dir':str(install_dir),'checks':checks}


def include_compile_diagnostic_errors(compiled, events):
    # SPC6 can emit error diagnostics and finish without a count summary.
    count = sum(event.get('event') == 'diagnostic' and event.get('kind') == 2
                for event in events)
    if count:
        compiled['diagnostic_error_count'] = count
        if not compiled.get('errors'):
            compiled['errors'] = count


def request_result(root, identifier):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',identifier):raise ValueError('Invalid request ID')
    root=root.resolve();response=root/(identifier+'.response.json')
    result={'request_id':identifier,'response':str(response)}
    queued=(root/(identifier+'.request.json')).is_file()
    accepted=(root/(identifier+'.request.accepted')).is_file()
    status=read_json(root/'status.json')
    editor_lost=bool(status.get('editor_identity')) and not same_process(status['editor_identity'])
    if editor_lost:result['editor_exited']=True
    helper=status.get('helper_identity')
    helper_lost=accepted and bool(helper) and not same_process(helper)
    # A receipt published during the process checks must take precedence.
    if response.is_file():
        payload=read_json(response)
        state='succeeded'
        if payload.get('error') or any(e.get('event') in ('open_failed','bridge_error','modal_blocked') or e.get('type')=='error' for e in payload.get('events',[])):state='failed'
        compiled = payload.get('compile_result')
        if compiled is not None:
            include_compile_diagnostic_errors(compiled, payload.get('events', []))
            if compiled.get('errors'):
                state = 'failed'
        if payload.get('native_operation')=='unknown':state='unknown'
        result.update(state=state,terminal=True,result=payload)
    else:
        state='running' if accepted else ('queued' if queued else 'not_found')
        # The helper confirms the owned editor's exit before publishing close results.
        closing=(helper and status.get('editor_owned') and status.get('request')==identifier
                 and status.get('state') in ('working','closing')
                 and status.get('request_action') in ('session-close','save-close'))
        if helper_lost or (accepted and editor_lost and not closing):state='unknown'
        if state=='queued' and status.get('state')=='closed':state='failed'
        result.update(state=state,terminal=state in ('unknown','not_found','failed'),service_state=status.get('state'))
        if state=='unknown':result['reason']='Editor or service exited before writing the final response'
        if state=='failed':result['reason']='Session closed before this request ran'
    return result


def wait_request(root, identifier, timeout):
    deadline=time.monotonic()+max(0,float(timeout))
    while True:
        result=request_result(root,identifier)
        if result['terminal']:return result
        remaining=deadline-time.monotonic()
        if remaining<=0:return dict(result,wait_timed_out=True)
        time.sleep(min(.1,remaining))


def submit_request(root, request):
    root=root.resolve();root.mkdir(parents=True,exist_ok=True)
    identifier=uuid.uuid4().hex
    atomic_json(root/(identifier+'.request.json'),request)
    return {'request_id':identifier,'response':str(root/(identifier+'.response.json'))}


def finish_previous_requests(root, previous_session_id):
    """Close the old queue before a different session publishes ready."""
    for pending in root.glob('*.request.json'):
        identifier=pending.name.removesuffix('.request.json')
        response=root/(identifier+'.response.json')
        if not response.exists():
            request=read_json(pending)
            atomic_json(response,{'request_id':identifier,'session_id':previous_session_id,
                'action':request.get('action'),'error':'Previous session ended before this request ran',
                'native_operation':'not_started'})
        pending.replace(root/(identifier+'.request.cancelled'))
    for accepted in root.glob('*.request.accepted'):
        identifier=accepted.name.removesuffix('.request.accepted')
        response=root/(identifier+'.response.json')
        if not response.exists():
            request=read_json(accepted)
            atomic_json(response,{'request_id':identifier,'session_id':previous_session_id,
                'action':request.get('action'),'error':'Previous session accepted this request without a final response',
                'native_operation':'unknown'})


def wait_service_ready(root, session_id, timeout):
    deadline=time.monotonic()+max(0,float(timeout))
    while True:
        status=read_json(root/'status.json')
        launch=read_json(root/'launch-report.json')
        if status.get('session_id')==session_id and status.get('state') in ('ready','needs_attention'):
            return status
        if launch.get('helper_identity') and not same_process(launch['helper_identity']):
            stderr=root/'service.stderr.log'
            return dict(launch,state='failed',error='Service exited before ready',
                        detail=stderr.read_text(encoding='utf8',errors='replace')[-4000:] if stderr.is_file() else '')
        remaining=deadline-time.monotonic()
        if remaining<=0:return dict(launch,state='starting',wait_timed_out=True)
        time.sleep(min(.1,remaining))


def process_integrity(pid):
    """Read Windows TokenIntegrityLevel without elevation or opening a UI."""
    import ctypes as c
    from ctypes import wintypes as w
    kernel=c.WinDLL('kernel32',use_last_error=True);security=c.WinDLL('advapi32',use_last_error=True)
    kernel.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];kernel.OpenProcess.restype=w.HANDLE
    kernel.CloseHandle.argtypes=[w.HANDLE]
    security.OpenProcessToken.argtypes=[w.HANDLE,w.DWORD,c.POINTER(w.HANDLE)]
    security.GetTokenInformation.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD,c.POINTER(w.DWORD)]
    security.GetSidSubAuthorityCount.argtypes=[c.c_void_p];security.GetSidSubAuthorityCount.restype=c.POINTER(c.c_ubyte)
    security.GetSidSubAuthority.argtypes=[c.c_void_p,w.DWORD];security.GetSidSubAuthority.restype=c.POINTER(w.DWORD)
    process=kernel.OpenProcess(0x1000,False,pid);token=w.HANDLE()
    if not process:raise c.WinError(c.get_last_error())
    try:
        if not security.OpenProcessToken(process,8,c.byref(token)):raise c.WinError(c.get_last_error())
        length=w.DWORD();security.GetTokenInformation(token,25,None,0,c.byref(length));buffer=c.create_string_buffer(length.value)
        if not security.GetTokenInformation(token,25,buffer,length,c.byref(length)):raise c.WinError(c.get_last_error())
        sid=c.cast(buffer,c.POINTER(c.c_void_p)).contents.value
        count=security.GetSidSubAuthorityCount(sid).contents.value
        return security.GetSidSubAuthority(sid,count-1).contents.value
    finally:
        if token:kernel.CloseHandle(token)
        kernel.CloseHandle(process)


def invoker_environment():
    environment=os.environ.copy();environment['__COMPAT_LAYER']='RunAsInvoker';return environment


def start_service(args):
    """Create only ordinary-user children; never ShellExecute or RunAs."""
    environment=environment_check(args.install_dir,args.frida_path)
    if not environment['ready']:return {'state':'failed','error':'Environment is not ready','environment':environment}
    if not 0x2000<=process_integrity(os.getpid())<0x3000:raise RuntimeError('Start this service from an ordinary user terminal')
    root=args.ipc_dir.resolve();root.mkdir(parents=True,exist_ok=True)
    workspace=args.workspace.resolve();workspace.mkdir(parents=True,exist_ok=True)
    status_path=root/'status.json'
    if status_path.is_file():
        previous=read_json(status_path)
        live=same_process(previous.get('helper_identity')) and same_process(previous.get('editor_identity'))
        if live:
            if Path(previous.get('workspace','')).resolve()!=workspace:raise ValueError('Live session belongs to another workspace')
            if Path(previous['editor_identity']['executable'])!=(args.install_dir/'InoTouchPad.exe').resolve():raise ValueError('Live session belongs to another editor installation')
            if args.pid and args.pid!=previous['editor_pid']:raise ValueError('Live session belongs to another editor PID')
            if args.restart_service:
                ticket=submit_request(root,{'action':'reload-service','timeout':15})
                result=wait_request(root,ticket['request_id'],args.timeout)
                if result['state']!='succeeded':return result
                return dict(wait_service_ready(root,previous['session_id'],args.timeout),reused=True)
            return dict(previous,reused=True)
        if same_process(previous.get('helper_identity')):
            raise RuntimeError('Existing helper is still alive but its recorded editor has exited; release that helper before reusing the IPC directory')
        # An old live helper cannot be silently replaced by a second owner.
        if previous.get('helper_pid') and not previous.get('helper_identity'):
            try:process_identity(previous['helper_pid'])
            except OSError:pass
            else:raise RuntimeError('Existing service has no ownership identity; release that legacy session before starting a new one')
    startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    if args.pid:
        editor_pid=args.pid
        if not 0x2000<=process_integrity(editor_pid)<0x3000:raise RuntimeError('Selected editor is not an ordinary-user process')
        if Path(process_identity(editor_pid)['executable'])!=(args.install_dir/'InoTouchPad.exe').resolve():raise ValueError('Selected PID is not this InoTouchPad installation')
    else:
        editor=subprocess.Popen([str(args.install_dir/'InoTouchPad.exe')],cwd=args.install_dir,
                                env=invoker_environment(),startupinfo=startup,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        editor_pid=editor.pid
        if not 0x2000<=process_integrity(editor_pid)<0x3000:
            editor.terminate();raise RuntimeError('Unexpected editor integrity; stopped the owned child')
        import ctypes
        from ctypes import wintypes
        user=ctypes.WinDLL('user32');user.WaitForInputIdle.argtypes=[wintypes.HANDLE,wintypes.DWORD]
        user.WaitForInputIdle(wintypes.HANDLE(int(editor._handle)),20000)
    session_id=uuid.uuid4().hex
    command=[sys.executable,'-X','utf8',str(Path(__file__).resolve()),'--serve','--pid',str(editor_pid),
             '--install-dir',str(args.install_dir.resolve()),'--ipc-dir',str(root),'--workspace',str(workspace),
             '--session-id',session_id]
    if not args.pid:command.append('--owns-editor')
    if args.frida_path:command.extend(['--frida-path',str(args.frida_path.resolve())])
    report={'session_id':session_id,'editor_pid':editor_pid,'editor_identity':process_identity(editor_pid),
            'editor_owned':not bool(args.pid),'workspace':str(workspace),'ipc':str(root),
            'launch':'CreateProcess','child_compat_layer':'RunAsInvoker','state':'starting'}
    atomic_json(root/'launch-report.json',report)
    with (root/'service.stdout.log').open('w',encoding='utf8') as stdout,(root/'service.stderr.log').open('w',encoding='utf8') as stderr:
        helper=subprocess.Popen(command,cwd=workspace,startupinfo=startup,stdout=stdout,stderr=stderr)
    report.update(helper_pid=helper.pid,helper_identity=process_identity(helper.pid),
                  editor_integrity=hex(process_integrity(editor_pid)),helper_integrity=hex(process_integrity(helper.pid)))
    atomic_json(root/'launch-report.json',report)
    return wait_service_ready(root,session_id,args.timeout)

SCRIPT = r'''
if(Process.arch!=='ia32')throw Error('Expected original x86 editor');
const core=Process.getModuleByName('QtCore4.dll');
const gui=Process.getModuleByName('QtGui4.dll');
const exe=Process.getModuleByName('InoTouchPad.exe');
const inherits=new NativeFunction(core.getExportByName('?inherits@QObject@@QBE_NPBD@Z'),'bool',['pointer','pointer'],'thiscall');
const all=new NativeFunction(gui.getExportByName('?allWidgets@QApplication@@SA?AV?$QList@PAVQWidget@@@@XZ'),'pointer',['pointer'],'mscdecl');
const list=Memory.alloc(4); all(list);
const data=list.readPointer(),begin=data.add(8).readS32(),end=data.add(12).readS32();
const found=[],cls=Memory.allocUtf8String('MainWindow');
for(let i=begin;i<end;i++){const w=data.add(20+i*4).readPointer();if(inherits(w,cls))found.push(w);}
if(found.length!==1)throw Error('Expected one MainWindow, found '+found.length);
const window=found[0];
function qstring(p){const d=p.readPointer(),n=d.add(8).readS32();if(n<0||n>100000)throw Error('Invalid QString length '+n);return d.add(12).readPointer().readUtf16String(n);}
send({event:'window',object:window.toString(),project:qstring(window.add(0x180))});
const invoke=new NativeFunction(core.getExportByName('?invokeMethod@QMetaObject@@SA_NPAVQObject@@PBDW4ConnectionType@Qt@@VQGenericArgument@@333333333@Z'),'bool',['pointer','pointer','int',...Array(20).fill('pointer')],'mscdecl');
const keep=[];
const deadline=Date.now()+TIMEOUT*1000;let allowQueue=true;
function queue(method,text,target=window){
 if(!allowQueue||Date.now()>deadline)throw Error('Operation no longer permits queued actions');
 const args=Array(20).fill(ptr(0));
 if(Array.isArray(text)){
  if(text.length!==2||!text.every(value=>typeof value==='boolean'))throw Error('Expected two native compiler boolean arguments');
  for(let i=0;i<text.length;i++){
   const value=Memory.alloc(1),name=Memory.allocUtf8String('bool');value.writeU8(text[i]?1:0);keep.push(value,name);
   args[i*2]=value;args[i*2+1]=name;
  }
 }else if(text!==undefined){
  const value=Memory.alloc(4),utf=Memory.allocUtf16String(text);
  const ctor=new NativeFunction(core.getExportByName('??0QString@@QAE@PBVQChar@@H@Z'),'pointer',['pointer','pointer','int'],'thiscall');
  ctor(value,utf,text.length);const name=Memory.allocUtf8String('QString');keep.push(value,utf,name);
  // Qt4 QGenericArgument stores data before name (constructor order differs).
  args[0]=value;args[1]=name;
 }
 const name=Memory.allocUtf8String(method);keep.push(name);
 const accepted=invoke(target,name,2,...args);send({event:'queued',method,accepted,boolean_arguments:Array.isArray(text)?text:undefined});
 if(!accepted)throw Error('Qt rejected '+method);
}
let started=false,finished=false,openEntered=false;
const modalFn=new NativeFunction(gui.getExportByName('?activeModalWidget@QApplication@@SAPAVQWidget@@XZ'),'pointer',[],'mscdecl');
const ancestor=new NativeFunction(gui.getExportByName('?isAncestorOf@QWidget@@QBE_NPBV1@@Z'),'bool',['pointer','pointer'],'thiscall');
const qdestroy=new NativeFunction(core.getExportByName('??1QString@@QAE@XZ'),'void',['pointer'],'thiscall');
const property=new NativeFunction(core.getExportByName('?property@QObject@@QBE?AVQVariant@@PBD@Z'),'pointer',['pointer','pointer','pointer'],'thiscall');
const variantString=new NativeFunction(core.getExportByName('?toString@QVariant@@QBE?AVQString@@XZ'),'pointer',['pointer','pointer'],'thiscall');
const variantDestroy=new NativeFunction(core.getExportByName('??1QVariant@@QAE@XZ'),'void',['pointer'],'thiscall');
function getter(widget,name){const value=Memory.alloc(4),variant=Memory.alloc(16);property(widget,variant,Memory.allocUtf8String(name));try{variantString(variant,value);try{return qstring(value);}finally{qdestroy(value);}}finally{variantDestroy(variant);}}
function className(widget){const meta=new NativeFunction(widget.readPointer().readPointer(),'pointer',['pointer'],'thiscall')(widget);return meta.add(4).readPointer().readUtf8String();}
function modalInfo(modal){
 if(modal.isNull())return null;
 const description={object:modal.toString(),class:className(modal),title:getter(modal,'windowTitle'),controls:[]};
 const widgets=Memory.alloc(4);all(widgets);const block=widgets.readPointer(),first=block.add(8).readS32(),last=block.add(12).readS32();
 for(let i=first;i<last;i++){
  const w=block.add(20+i*4).readPointer();if(!ancestor(modal,w))continue;
  let text,symbol;
  if(inherits(w,Memory.allocUtf8String('QLabel')))symbol='text';
  else if(inherits(w,Memory.allocUtf8String('QAbstractButton')))symbol='text';
  else if(inherits(w,Memory.allocUtf8String('QLineEdit'))){description.controls.push({object:w.toString(),class:className(w),input:true});continue;}
  if(symbol){text=getter(w,symbol);description.controls.push({object:w.toString(),class:className(w),text,visible:getter(w,'visible')==='true',enabled:getter(w,'enabled')==='true'});}
 }
 return description;
}
const winId=new NativeFunction(gui.getExportByName('?winId@QWidget@@QBEPAUHWND__@@XZ'),'pointer',['pointer'],'thiscall');
function snapshot(){const modal=modalFn();return {event:'progress',project:qstring(window.add(0x180)),opening:window.add(0x233).readU8()!==0,compiling:window.add(0x18c).readU8()!==0,modified:getter(window,'windowModified')==='true',window_handle:winId(window).toString(),modal:modal.toString(),modalInfo:modalInfo(modal)};}
function isCompileProgress(observed,action,requested){
 const info=observed.modalInfo;
 return action==='compile'&&requested&&observed.compiling&&!observed.opening&&info&&
  info.class==='ModalWidget'&&info.title===''&&Array.isArray(info.controls)&&info.controls.length===0;
}
// onEnter-only hooks do not span Qt's nested modal event loop. The loader
// assigns project before loading; use the native opening flag for completion.
Interceptor.attach(exe.base.add(0x89220),{
 onEnter(args){if(this.context.ecx.equals(window)){openEntered=true;send({event:'project_open_enter',project:qstring(args[0])});}}
});
Interceptor.attach(exe.base.add(0x71bf0),{
 onEnter(args){if(this.context.ecx.equals(window))send({event:'project_load_enter',project:qstring(args[0])});}
});
Interceptor.attach(exe.base.add(0x45ab0),{onEnter(){if(this.context.ecx.equals(window))send({event:'compile_enter'});}});
Interceptor.attach(exe.base.add(0x2d110),{onEnter(){try{send({event:'editor_message',text:qstring(this.context.esp.add(4))});}catch(e){send({event:'editor_message_decode_error',detail:String(e)});}}});
Interceptor.attach(exe.base.add(0xe7fa0),{onEnter(args){try{send({event:'diagnostic',text:qstring(args[0]),kind:args[1].toInt32()});}catch(e){send({event:'diagnostic_decode_error',detail:String(e)});}}});
Interceptor.attach(exe.base.add(0x243800),{onEnter(){finished=true;send({event:'build_finish'});}});
// Vendor loaders split on '/' rather than accepting native backslashes.
const wanted=PROJECT.replaceAll('\\','/');
const expectedModal=EXPECTED_MODAL;
const compileForWindows=COMPILE_FOR_WINDOWS;
const compileArguments=compileForWindows?[true,false]:undefined;
if(ACTION==='compile'&&compileForWindows&&![-1,0].includes(window.add(0x21c).readS32()))throw Error('Native editor has a pending simulation launch mode; use an idle compile-only session');
if(ACTION==='cancel-modal'||ACTION==='confirm-upgrade'||ACTION==='save-close'){
 const modal=modalFn();if(modal.isNull()||modal.toString()!==expectedModal||!inherits(modal,Memory.allocUtf8String('QDialog')))throw Error('Current modal does not match the inspected QDialog');
 const info=modalInfo(modal);
 if(ACTION==='confirm-upgrade'){
  const text=info.controls.map(x=>x.text||'').join('\n');
  if(info.class!=='CBackupProjectDialog'||!(/是否自动备份工程并升级|Is the project automatically backed up and upgraded/.test(text))||qstring(window.add(0x180)).replaceAll('\\','/').toLowerCase()!==wanted.toLowerCase())throw Error('Not the identified workspace project upgrade dialog');
  send({event:'upgrading_project',project:wanted,modalInfo:info});queue('accept',undefined,modal);
 }else if(ACTION==='save-close'){
  const text=info.controls.map(x=>x.text||'').join('\n');
  if(info.class!=='ItpMessageBox'||!(/是否要保存更改内容到当前工程|save changes.*current project/i.test(text))||qstring(window.add(0x180)).replaceAll('\\','/').toLowerCase()!==wanted.toLowerCase())throw Error('Not the identified workspace project save dialog');
  const save=info.controls.filter(x=>x.class==='QPushButton'&&x.visible&&x.enabled&&/^(保存|Save)(?:\s*\(&?.\))?$/i.test((x.text||'').replace(/&/g,'').trim()));
  if(save.length!==1)throw Error('Expected one visible native Save button');
  send({event:'saving_and_closing',project:wanted,modalInfo:info,button:save[0]});queue('click',undefined,ptr(save[0].object));
 }else{
  const cancel=info.controls.filter(x=>x.class==='QPushButton'&&x.visible&&x.enabled&&/^(取消|Cancel)(?:\s*\(&?.\))?$/i.test((x.text||'').replace(/&/g,'').trim()));
  if(cancel.length!==1)throw Error('Expected one visible native Cancel button; generic dialog reject is not a cancel contract');
  send({event:'cancelling_modal',modalInfo:info,button:cancel[0]});queue('click',undefined,ptr(cancel[0].object));
 }
}else if(ACTION==='compile'&&qstring(window.add(0x180)).replaceAll('\\','/').toLowerCase()===wanted.toLowerCase()&&!window.add(0x233).readU8()&&!window.add(0x18c).readU8()&&modalFn().isNull()){
 // Reuse the loaded idle project; reopening it can reenter the vendor loader.
 started=true;send({event:'project_reused',project:wanted});queue('slot_compiler',compileArguments);
}else if(ACTION!=='inspect')queue('slot_projectOpen',wanted);
let ticks=0;
const timer=setInterval(()=>{
 const current=qstring(window.add(0x180));
 if(ticks%10===0){
  const observed=snapshot();send(observed);
  if(ACTION==='inspect'){clearInterval(timer);send({event:'done'});return;}
  // An empty vendor ModalWidget is the active compiler's progress overlay.
  // Wait for build_finish; interactive/unknown dialogs still stop the request.
  if((ACTION==='open'||ACTION==='compile')&&observed.modal!=='0x0'&&!isCompileProgress(observed,ACTION,started)){allowQueue=false;clearInterval(timer);send({event:'modal_blocked',modalInfo:observed.modalInfo});return;}
 }
 if(ACTION==='save-close'){
  if(++ticks>TIMEOUT){clearInterval(timer);send({event:'timeout',project:current});}return;
 }
 if(ACTION==='cancel-modal'||ACTION==='confirm-upgrade'){
  if(modalFn().toString()!==expectedModal&&!window.add(0x233).readU8()&&!window.add(0x18c).readU8()){
   clearInterval(timer);if(ACTION==='confirm-upgrade'&&current.replaceAll('\\','/').toLowerCase()!==wanted.toLowerCase())send({event:'open_failed',project:current});else {if(ACTION==='confirm-upgrade')send({event:'opened',project:current});send({event:'done'});}return;
  }
  if(++ticks>TIMEOUT){clearInterval(timer);send({event:'timeout',project:current});}return;
 }
 if(openEntered && !window.add(0x233).readU8() && current.replaceAll('\\','/').toLowerCase()===wanted.toLowerCase()){
  if(!started){started=true;send({event:'opened',project:current}); if(ACTION==='compile')queue('slot_compiler',compileArguments);else {clearInterval(timer);send({event:'done'});}}
 }
 if(openEntered && !window.add(0x233).readU8() && !started){clearInterval(timer);send({event:'open_failed',project:current});return;}
 // The compiler emits its summary after build_finish while the window is still compiling.
 if(finished&&!window.add(0x18c).readU8()){clearInterval(timer);send({event:'done'});return;}
 if(++ticks>TIMEOUT){clearInterval(timer);send({event:'timeout',project:current});}
},1000);
'''


def execute(session, action, project, timeout, event_path=None, expected_modal=None, compile_target='panel'):
    if compile_target not in ('panel','win32'):raise ValueError('Compile target must be panel or win32')
    events=[]; done=threading.Event()
    def message(msg,data):
        record=msg.get('payload',msg);events.append(record)
        print(json.dumps(record,ensure_ascii=False),flush=True)
        if event_path:
            with event_path.open('a',encoding='utf8') as stream:
                stream.write(json.dumps(record,ensure_ascii=False)+'\n')
        if msg.get('type')=='error' or record.get('event') in ('done','timeout','open_failed','modal_blocked'):done.set()
    def detached(reason, *unused):
        message({'payload':{'event':'editor_exited','reason':reason}},None)
        done.set()
    source=SCRIPT.replace('PROJECT',json.dumps(str(project))).replace('ACTION',json.dumps(action)).replace('TIMEOUT',str(timeout)).replace('EXPECTED_MODAL',json.dumps(expected_modal)).replace('COMPILE_FOR_WINDOWS',json.dumps(compile_target=='win32'))
    script=session.create_script(source);script.on('message',message)
    observed=False;bridge_error=False
    if hasattr(session,'on'):session.on('detached',detached)
    try:
        script.load()
        observed=done.wait(timeout+10)
    except Exception as error:
        bridge_error=True
        message({'payload':{'event':'bridge_error','detail':str(error)}},None)
    finally:
        if hasattr(session,'off'):session.off('detached',detached)
    queued=[e.get('method') for e in events if e.get('event')=='queued' and e.get('accepted')]
    terminal=any(e.get('event')=='build_finish' for e in events) if 'slot_compiler' in queued else any(e.get('event') in ('opened','open_failed') for e in events)
    native_state='finished' if terminal else ('unknown' if queued else 'not_started')
    if action=='inspect':native_state='not_requested'
    if action in ('cancel-modal','confirm-upgrade') and any(e.get('event') in ('done','open_failed') for e in events):native_state='finished'
    expected_exit=action=='save-close' and bool(queued) and any(e.get('event')=='editor_exited' and e.get('reason')=='process-terminated' for e in events)
    if expected_exit:native_state='finished'
    cleanup='unloaded'
    try:script.unload()
    except Exception as error:
        if expected_exit:cleanup='target_exited'
        else:
            bridge_error=True;cleanup='failed'
            message({'payload':{'event':'cleanup_error','detail':str(error)}},None)
    if bridge_error:native_state='unknown'
    result={'project':str(project),'action':action,'events':list(events),
            'wait_completed':observed,'native_operation':native_state,'script_cleanup':cleanup}
    if action=='compile':
        diagnostics=[event['text'] for event in events if event.get('event')=='diagnostic']
        result['compile_target']=compile_target
        compiled={'target':compile_target,'finished':any(event.get('event')=='build_finish' for event in events)}
        for diagnostic in diagnostics:
            match=re.search(r'(\d+)\s*个错误[，,\s]+(\d+)\s*个警告',diagnostic) or re.search(r'(\d+)\s+errors?[,\s]+(\d+)\s+warnings?',diagnostic,re.I)
            if match:compiled.update(errors=int(match[1]),warnings=int(match[2]),summary=diagnostic)
        include_compile_diagnostic_errors(compiled, events)
        result['compile_result']=compiled
    return result


def atomic_json(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf8')
    deadline = time.monotonic() + 1.0
    while True:
        try:
            temp.replace(path)
            return
        except PermissionError as error:
            # A Windows IPC reader may briefly hold the target without delete sharing.
            if getattr(error, 'winerror', None) not in (5, 32, 33) or time.monotonic() >= deadline:
                raise
            time.sleep(0.025)


def stop_simulators(simulators, timeout):
    deadline=time.monotonic()+timeout
    stopped=[];remaining=[]
    for pid,process in list(simulators.items()):
        if process.poll() is None:process.terminate()
        while process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
        if process.poll() is None:remaining.append(pid)
        else:stopped.append(pid);del simulators[pid]
    result={'action':'stop-simulator','stopped_owned_pids':stopped,'remaining_owned_pids':remaining}
    if remaining:result.update(error='Owned simulators have not exited',native_operation='unknown')
    return result


def post_window_close(handle, pid):
    """Ask Qt to close normally, preserving its unsaved-project dialog."""
    import ctypes as c
    from ctypes import wintypes as w
    user=c.WinDLL('user32',use_last_error=True)
    user.GetWindowThreadProcessId.argtypes=[w.HWND,c.POINTER(w.DWORD)]
    user.PostMessageW.argtypes=[w.HWND,w.UINT,w.WPARAM,w.LPARAM]
    owner=w.DWORD();hwnd=w.HWND(int(handle,0))
    user.GetWindowThreadProcessId(hwnd,c.byref(owner))
    if owner.value!=pid:raise RuntimeError('Editor window no longer belongs to the recorded process')
    if not user.PostMessageW(hwnd,0x0010,0,0):raise c.WinError(c.get_last_error())


def close_owned_session(session, args, simulators, timeout):
    identity=read_json(args.ipc_dir/'launch-report.json').get('editor_identity') if getattr(args,'ipc_dir',None) else None
    if identity and not same_process(identity):
        stopped=stop_simulators(simulators,timeout)
        if stopped['remaining_owned_pids']:return dict(stopped,action='session-close')
        return {'action':'session-close','session_closed':True,'editor_already_exited':True,
                'editor_closed':bool(getattr(args,'owns_editor',False)),'stopped_owned_pids':stopped['stopped_owned_pids'],
                'remaining_owned_pids':[]}
    inspection=execute(session,'inspect',args.workspace,10)
    snapshots=[event for event in inspection['events'] if event.get('event')=='progress']
    if inspection.get('native_operation')=='unknown' or not snapshots:
        return {'action':'session-close','error':'Cannot determine editor state','native_operation':'unknown'}
    snapshot=snapshots[-1]
    if snapshot['opening'] or snapshot['compiling']:
        return {'action':'session-close','state':'busy','error':'Editor is opening or compiling','editor':snapshot}
    if snapshot['modal']!='0x0':
        unsaved=is_save_dialog(snapshot.get('modalInfo'))
        return {'action':'session-close','state':'unsaved' if unsaved else 'modal',
                'error':'Editor has unsaved project changes' if unsaved else 'Resolve the editor dialog before closing','editor':snapshot}
    owned=bool(getattr(args,'owns_editor',False))
    if owned and snapshot.get('modified'):
        return {'action':'session-close','state':'unsaved','error':'Editor has unsaved project changes','editor':snapshot}
    stopped=stop_simulators(simulators,timeout)
    if stopped.get('remaining_owned_pids'):return dict(stopped,action='session-close')
    if owned:
        identity=process_identity(args.pid)
        post_window_close(snapshot['window_handle'],args.pid)
        deadline=time.monotonic()+min(timeout,10)
        while same_process(identity) and time.monotonic()<deadline:time.sleep(.1)
        if same_process(identity):
            after=execute(session,'inspect',args.workspace,10)
            latest=[event for event in after['events'] if event.get('event')=='progress']
            observed=latest[-1] if latest else {}
            if observed.get('modal') not in (None,'0x0'):
                unsaved=is_save_dialog(observed.get('modalInfo'))
                return {'action':'session-close','state':'unsaved' if unsaved else 'modal',
                        'error':'Editor has unsaved project changes' if unsaved else 'Native close requires a dialog response',
                        'editor':observed,**{key:value for key,value in stopped.items() if key!='action'}}
            return {'action':'session-close','state':'closing','error':'Editor close completion is unknown',
                    'native_operation':'unknown','editor':observed}
    return {'action':'session-close','session_closed':True,'editor_closed':owned,'editor_retained':not owned,
            'stopped_owned_pids':stopped['stopped_owned_pids'],'remaining_owned_pids':[]}


def is_save_dialog(info):
    return bool(info and info.get('class')=='ItpMessageBox' and re.search(
        r'是否要保存更改内容到当前工程|save changes.*current project',
        '\n'.join(control.get('text','') for control in info.get('controls',[])),re.I))


def save_and_close(session,args,request,event_path,simulators,project,timeout):
    if not getattr(args,'owns_editor',False):raise ValueError('save-close is only available for the session-owned editor; attached editor is retained')
    before=project.stat().st_mtime_ns
    result=execute(session,'save-close',project,timeout,event_path,request['expected_modal'])
    identity=read_json(args.ipc_dir/'launch-report.json').get('editor_identity')
    if not identity or same_process(identity):return result
    stopped=stop_simulators(simulators,timeout)
    save_message=any(event.get('event')=='editor_message' and re.search(
        r'工程已保存|project (?:has been |is )?saved',event.get('text',''),re.I) for event in result['events'])
    saved=save_message and project.is_file() and project.stat().st_size>0 and project.stat().st_mtime_ns!=before
    result.update(session_closed=not stopped['remaining_owned_pids'],editor_closed=True,editor_retained=False,
                  stopped_owned_pids=stopped['stopped_owned_pids'],remaining_owned_pids=stopped['remaining_owned_pids'],
                  save_observed=saved)
    if not saved or stopped['remaining_owned_pids']:result['native_operation']='unknown'
    return result


def close_session(root, timeout):
    root=root.resolve();status=read_json(root/'status.json')
    if not status:raise ValueError('No service status at --ipc-dir')
    deadline=time.monotonic()+max(0,float(timeout))
    if status.get('state')=='closed':
        while same_process(status.get('helper_identity')) or (status.get('editor_owned') and same_process(status.get('editor_identity'))):
            if time.monotonic()>=deadline:break
            time.sleep(.05)
        return {'state':'closed','released':not same_process(status.get('helper_identity')) and
                (not status.get('editor_owned') or not same_process(status.get('editor_identity'))),
                'editor_retained':not status.get('editor_owned',False)}
    if status.get('state') in ('working','closing') and status.get('request_action')=='session-close':
        ticket={'request_id':status['request']}
    else:
        queued=next((path for path in root.glob('*.request.json') if read_json(path).get('action')=='session-close'),None)
        ticket=({'request_id':queued.name.removesuffix('.request.json')} if queued else
                submit_request(root,{'action':'session-close','timeout':max(5,min(float(timeout),30))}))
    result=wait_request(root,ticket['request_id'],max(0,deadline-time.monotonic()))
    if result.get('result',{}).get('session_closed'):
        while same_process(status.get('helper_identity')) or (status.get('editor_owned') and same_process(status.get('editor_identity'))):
            if time.monotonic()>=deadline:return dict(result,released=False,wait_timed_out=True)
            time.sleep(.05)
        result['released']=True
    return result


def handle_request(session, args, request, event_path, simulators):
    """Fixed local handler, reloaded for each IPC request; no caller code/path."""
    action=request['action'];allowed=args.workspace.resolve()
    project=Path(request.get('project',str(allowed))).resolve()
    if not project.is_relative_to(allowed):raise ValueError('Project must stay inside declared workspace')
    if action in ('open','compile','simulate','simulate-online','confirm-upgrade','save-close') and not project.is_file():raise FileNotFoundError(project)
    timeout=max(5,min(int(request.get('timeout',120)),300))
    if action=='design':
        if any(child.poll() is None for child in simulators.values()):
            raise RuntimeError('Stop the active simulator before using the designer')
        import designer
        return importlib.reload(designer).native_design(session,args,request,timeout)
    if action=='session-close':return close_owned_session(session,args,simulators,timeout)
    if action in ('open','compile','simulate','simulate-online','clear-unknown'):
        inspection=execute(session,'inspect',project,10)
        snapshots=[e for e in inspection['events'] if e.get('event')=='progress']
        if inspection['native_operation']=='unknown' or not snapshots:raise RuntimeError('Could not inspect native idle state')
        snapshot=snapshots[-1]
        if snapshot['opening'] or snapshot['compiling'] or snapshot['modal']!='0x0':
            raise RuntimeError('Editor is busy or has a modal; inspect and cancel the identified dialog first')
        if action=='clear-unknown':return {'action':action,'cleared':True,'inspection':inspection}
    if action.startswith('simulator-'):
        import simulator
        simulator_execute=importlib.reload(simulator).execute
        simulator_pid=int(request.get('simulator_pid',0))
        process=simulators.get(simulator_pid)
        if process is None:raise ValueError('Simulator PID is not a live child owned by this service')
        if process.poll() is not None:
            raise ValueError(f'Owned simulator {simulator_pid} exited with 0x{process.returncode & 0xFFFFFFFF:08x}')
        if action=='simulator-screenshot':
            output=Path(request.get('output','')).resolve()
            if not output.is_relative_to(allowed) or output.suffix.lower()!='.png':raise ValueError('Screenshot must be a PNG inside the workspace')
            output.parent.mkdir(parents=True,exist_ok=True)
            request=dict(request,output=str(output))
        return simulator_execute(simulator_pid,request)
    if action in ('simulate','simulate-online'):
        if not (project.parent/'runtime.db').is_file():raise FileNotFoundError('No compiled runtime.db')
        # Runtime controls/screenshots require a visible window; keep the editor/helper hidden.
        startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=4  # SW_SHOWNOACTIVATE
        executable='HMIRuntime.exe' if action=='simulate-online' else 'HMISimulator.exe'
        process=subprocess.Popen([str(args.install_dir/executable),str(project.parent),project.stem],cwd=str(args.install_dir),env=invoker_environment(),startupinfo=startup)
        simulators[process.pid]=process
        return {'action':action,'simulator_pid':process.pid,'project':str(project),'state':'started','executable':executable,'integrity':hex(process_integrity(process.pid))}
    if action=='stop-simulator':
        return stop_simulators(simulators,timeout)
    expected=request.get('expected_modal')
    if action in ('cancel-modal','confirm-upgrade','save-close') and (not isinstance(expected,str) or not re.fullmatch(r'0x[0-9a-fA-F]+',expected)):
        raise ValueError('Modal action requires the exact inspected --expected-modal object')
    if action=='save-close':return save_and_close(session,args,request,event_path,simulators,project,timeout)
    return execute(session,action,project,timeout,event_path,expected,request.get('compile_target','panel'))


def current_handler():
    # Only this implementation path is reloadable, never a request-supplied file.
    spec=importlib.util.spec_from_file_location('_hmi_editor_current',Path(__file__).resolve())
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.handle_request


def serve(session, args):
    root=args.ipc_dir.resolve();root.mkdir(parents=True,exist_ok=True)
    allowed=args.workspace.resolve()
    previous=read_json(root/'status.json')
    launch=read_json(root/'launch-report.json')
    same_editor=bool(launch.get('editor_identity')) and previous.get('editor_identity')==launch['editor_identity']
    uncertain=previous.get('native_operation') if same_editor and isinstance(previous.get('native_operation'),dict) else None
    if same_editor and previous.get('state')=='working' and not uncertain:uncertain={'request':previous.get('request'),'action':'unknown'}
    state={'helper_pid':os.getpid(),'editor_pid':args.pid,'workspace':str(allowed),'state':'ready',
           'session_id':getattr(args,'session_id',None) or launch.get('session_id'),
           'editor_owned':bool(getattr(args,'owns_editor',False)),
           'editor_identity':launch.get('editor_identity'),'helper_identity':process_identity(os.getpid())}
    if state['session_id'] and state['session_id']!=previous.get('session_id'):
        finish_previous_requests(root,previous.get('session_id'))
    if state['session_id']:
        startup=execute(session,'inspect',allowed,5)
        snapshots=[event for event in startup['events'] if event.get('event')=='progress']
        if not snapshots or startup.get('native_operation')=='unknown':raise RuntimeError('Native editor did not become inspectable')
        state['editor']=snapshots[-1]
        if snapshots[-1]['opening'] or snapshots[-1]['compiling'] or snapshots[-1]['modal']!='0x0':
            uncertain=uncertain or {'request':None,'action':'startup_native_busy'}
    if uncertain:state.update(state='needs_attention',native_operation=uncertain)
    atomic_json(root/'status.json',state)
    print(json.dumps(state),flush=True)
    simulators={}
    while True:
        if state.get('editor_identity') and not same_process(state['editor_identity']):
            stopped=stop_simulators(simulators,10)
            if not stopped['remaining_owned_pids']:
                atomic_json(root/'status.json',dict(state,state='closed',reason='editor_exited',native_operation=uncertain))
                return False
        jobs=sorted(root.glob('*.request.json'))
        if not jobs:time.sleep(.25);continue
        job=jobs[0];request=json.loads(job.read_text(encoding='utf8'))
        accepted=job.with_suffix('.accepted');job.replace(accepted)
        identifier=job.name.removesuffix('.request.json')
        try:
            action=request.get('action')
            handler=current_handler()
            if action not in handler.__globals__['REQUEST_ACTIONS']:raise ValueError('Unsupported fixed action')
            if uncertain and action not in handler.__globals__['RECOVERY_ACTIONS']:
                raise RuntimeError('Previous native operation has unknown completion; inspect the editor before explicitly restarting the service')
            if action=='reload-service':
                if any(p.poll() is None for p in simulators.values()):raise RuntimeError('Stop owned simulators before reloading the service')
                # Reload detaches this session. Never detach across a native
                # modal/open/build operation; resolve it through this session.
                inspection=handler.__globals__['execute'](session,'inspect',allowed,10)
                snapshots=[e for e in inspection['events'] if e.get('event')=='progress']
                if not snapshots or snapshots[-1]['opening'] or snapshots[-1]['compiling'] or snapshots[-1]['modal']!='0x0':
                    raise RuntimeError('Resolve the current native operation before reloading the service')
                atomic_json(root/(identifier+'.response.json'),{'action':action,'state':'reloading','editor_pid':args.pid})
                atomic_json(root/'status.json',dict(state,state='reloading',native_operation=uncertain))
                return True
            else:
                atomic_json(root/'status.json',dict(state,state='working',request=identifier,request_action=action,native_operation=uncertain))
                result=handler(session,args,request,root/(identifier+'.events.jsonl'),simulators)
                if result.get('native_operation')=='unknown':uncertain={'request':identifier,'action':action}
                if action=='clear-unknown' and result.get('cleared'):uncertain=None
        except Exception as error:
            result={'error':str(error),'action':request.get('action')}
            if getattr(error,'native_operation',None)=='unknown':
                result['native_operation']='unknown'
                for detail in ('native_read','native_write'):
                    if hasattr(error,detail):result[detail]=getattr(error,detail)
                uncertain={'request':identifier,'action':action}
        result['request_id']=identifier
        atomic_json(root/(identifier+'.response.json'),result)
        if result.get('session_closed'):
            atomic_json(root/'status.json',dict(state,state='closing',request=identifier,request_action=action))
            return False
        status=dict(state,state='needs_attention',native_operation=uncertain) if uncertain else dict(state,state='ready')
        if not uncertain:status.pop('native_operation',None)
        atomic_json(root/'status.json',status)


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', choices=('inspect','open','compile','submit','start-service','check','request-get','request-wait','close'))
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--ipc-dir', type=Path)
    parser.add_argument('--workspace', type=Path)
    parser.add_argument('--request-action', choices=REQUEST_ACTIONS, default='inspect')
    parser.add_argument('--expected-modal', help='Exact object identity from the preceding inspect result')
    parser.add_argument('--restart-service', action='store_true', help='Ask the existing idle service to reload itself')
    parser.add_argument('--request-id')
    parser.add_argument('--session-id',help=argparse.SUPPRESS)
    parser.add_argument('--owns-editor',action='store_true',help=argparse.SUPPRESS)
    parser.add_argument('--pid', type=int, help='Existing offline editor PID')
    parser.add_argument('--project', type=Path)
    parser.add_argument('--install-dir', type=Path, default=os.environ.get('HMI_INSTALL_DIR') or None)
    parser.add_argument('--frida-path', type=Path)
    parser.add_argument('--timeout', type=float, default=120)
    parser.add_argument('--compile-target',choices=('panel','win32'),default='panel',help='Native panel build or Windows online-simulation build')
    parser.add_argument('--report', type=Path)
    args=parser.parse_args()
    if args.action=='check':
        print(json.dumps(environment_check(args.install_dir,args.frida_path),ensure_ascii=False));return
    if args.action in ('request-get','request-wait','close'):
        if not args.ipc_dir:parser.error('--ipc-dir is required')
        if args.action=='close':result=close_session(args.ipc_dir,args.timeout)
        else:
            if not args.request_id:parser.error('--request-id is required')
            result=(wait_request(args.ipc_dir,args.request_id,args.timeout) if args.action=='request-wait'
                    else request_result(args.ipc_dir,args.request_id))
        print(json.dumps(result,ensure_ascii=False));return
    if args.action=='start-service':
        workspace=Path.cwd()/'var/hmi_agent'
        if not args.workspace:args.workspace=workspace
        if not args.ipc_dir:args.ipc_dir=args.workspace/'editor_service/ipc'
        print(json.dumps(start_service(args),ensure_ascii=False));return
    if args.action=='submit':
        if not args.ipc_dir:parser.error('--ipc-dir is required')
        args.ipc_dir.mkdir(parents=True,exist_ok=True)
        request={'action':args.request_action,'timeout':args.timeout}
        if args.request_action=='compile':request['compile_target']=args.compile_target
        if args.project:request['project']=str(args.project.resolve())
        if args.expected_modal:request['expected_modal']=args.expected_modal
        print(json.dumps(submit_request(args.ipc_dir,request)))
        return
    if not args.pid:parser.error('--pid is required')
    if args.serve and (not args.ipc_dir or not args.workspace):parser.error('--serve requires --ipc-dir and --workspace')
    if not args.serve and (not args.action or not args.report):parser.error('Direct action requires --report')
    if not args.serve and (args.report.exists() or args.report.is_symlink()):
        parser.error('Report must use a new path')
    if not args.install_dir:parser.error('Set HMI_INSTALL_DIR or specify --install-dir')
    if hashlib.sha256((args.install_dir/'InoTouchPad.exe').read_bytes()).hexdigest()!=EDITOR_SHA256:
        parser.error('Native offsets only verified for InoTouchPad V1R7C01SPC6')
    if not args.serve and args.action!='inspect' and (not args.project or not args.project.is_file()):parser.error('Project does not exist')
    if args.frida_path:sys.path.insert(0,str(args.frida_path.resolve()))
    if not (0x2000<=process_integrity(os.getpid())<0x3000 and 0x2000<=process_integrity(args.pid)<0x3000):
        parser.error('Editor and bridge must both run as ordinary-user processes; no elevation fallback')
    import frida
    session=frida.attach(args.pid)
    reload_service=False
    try:
        if args.serve:
            reload_service=serve(session,args)
        else:
            result=execute(session,args.action,args.project.resolve() if args.project else Path(),args.timeout,compile_target=args.compile_target)
            args.report.parent.mkdir(parents=True,exist_ok=True)
            with args.report.open('x', encoding='utf8') as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
    finally:
        try:session.detach()
        except Exception:
            editor_alive=same_process(read_json(args.ipc_dir/'launch-report.json').get('editor_identity')) if args.ipc_dir else True
            if editor_alive:raise
    if args.serve:
        if reload_service:
            command=[sys.executable,'-X','utf8',str(Path(__file__).resolve()),'--serve','--pid',str(args.pid),
                     '--install-dir',str(args.install_dir.resolve()),'--ipc-dir',str(args.ipc_dir.resolve()),
                     '--workspace',str(args.workspace.resolve()),'--session-id',args.session_id]
            if args.owns_editor:command.append('--owns-editor')
            if args.frida_path:command.extend(['--frida-path',str(args.frida_path.resolve())])
            os.execv(sys.executable,command)
        status=read_json(args.ipc_dir/'status.json')
        if status.get('state')=='closing':atomic_json(args.ipc_dir/'status.json',dict(status,state='closed'))
        return
    complete=any(e.get('event')==('build_finish' if args.action=='compile' else 'done') for e in result['events'])
    if not complete:raise SystemExit(1)


if __name__=='__main__':main()
