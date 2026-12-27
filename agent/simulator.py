"""Fixed Qt4 operations for service-owned native HMI simulation processes."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
import threading
import uuid

ACTIONS = ('simulator-inspect','simulator-press','simulator-release','simulator-click','simulator-input','simulator-read','simulator-screenshot')
READ_ACTIONS = ('simulator-read', 'simulator-inspect')
READ_BUDGET_S = 5.0
WRITE_RESULT_BUDGET_S = 5.0
SCRIPT = r'''
if(Process.arch!=='ia32')throw Error('Expected x86 simulator');
const core=Process.getModuleByName('QtCore4.dll'),gui=Process.getModuleByName('QtGui4.dll');
function fn(m,n,r,a,abi='thiscall'){return new NativeFunction(m.getExportByName(n),r,a,abi);}
const all=fn(gui,'?allWidgets@QApplication@@SA?AV?$QList@PAVQWidget@@@@XZ','pointer',['pointer'],'mscdecl');
const property=fn(core,'?property@QObject@@QBE?AVQVariant@@PBD@Z','pointer',['pointer','pointer','pointer']);
const toString=fn(core,'?toString@QVariant@@QBE?AVQString@@XZ','pointer',['pointer','pointer']);
const destroy=fn(core,'??1QString@@QAE@XZ','void',['pointer']);
const vd=fn(core,'??1QVariant@@QAE@XZ','void',['pointer']);
const inherits=fn(core,'?inherits@QObject@@QBE_NPBD@Z','bool',['pointer','pointer']);
function get(w,n){const v=Memory.alloc(16),s=Memory.alloc(4);property(w,v,Memory.allocUtf8String(n));try{toString(v,s);try{const d=s.readPointer(),len=d.add(8).readS32();if(len<0||len>100000)throw Error('Invalid QString');return d.add(12).readPointer().readUtf16String(len);}finally{destroy(s);}}finally{vd(v);}}
function meta(w){return new NativeFunction(w.readPointer().readPointer(),'pointer',['pointer'],'thiscall')(w);}
function cls(w){return meta(w).add(4).readPointer().readUtf8String();}
function metadata(w,readProperties=true){const m=meta(w),strings=m.add(4).readPointer(),table=m.add(8).readPointer(),methods=[],properties={};const mc=table.add(16).readU32(),mo=table.add(20).readU32(),pc=table.add(24).readU32(),po=table.add(28).readU32();if(mc>1000||pc>1000)throw Error('Unexpected Qt metadata');for(let i=0;i<mc;i++)methods.push(strings.add(table.add(4*(mo+5*i)).readU32()).readUtf8String());if(readProperties)for(let i=0;i<pc;i++){const name=strings.add(table.add(4*(po+3*i)).readU32()).readUtf8String();properties[name]=get(w,name);}let parent=m.readPointer();let depth=0;while(!parent.isNull()&&depth++<6){const names=parent.add(4).readPointer(),data=parent.add(8).readPointer(),count=data.add(16).readU32(),offset=data.add(20).readU32();if(count>1000)break;for(let i=0;i<count;i++)methods.push(names.add(data.add(4*(offset+5*i)).readU32()).readUtf8String());const parentCount=data.add(24).readU32(),parentOffset=data.add(28).readU32();if(parentCount>1000)break;if(readProperties)for(let i=0;i<parentCount;i++){const name=names.add(data.add(4*(parentOffset+3*i)).readU32()).readUtf8String();if(!(name in properties))properties[name]=get(w,name);}parent=parent.readPointer();}return {methods,properties};}
// Match by name/visibility before reading native metadata. Full scene inspection
// is expensive and unnecessary for one queued button signal.
function describe(w,isGraphics){
 const result={name:get(w,'objectName'),visible:get(w,'visible')};
 const inspect=REQUEST.action==='simulator-inspect';
 if(!inspect&&(result.name!==REQUEST.object_name||result.visible!=='true'))return result;
 result.class=cls(w);result.enabled=get(w,'enabled');
 const full=inspect||REQUEST.action==='simulator-read';
 if(full){result.text=get(w,'text');result.value=get(w,'value');if(!isGraphics)result.title=get(w,'windowTitle');}
 if(isGraphics||(REQUEST.action==='simulator-read'&&result.class==='RecipeView'))Object.assign(result,metadata(w,full||REQUEST.action==='simulator-input'));
 return result;
}
const list=Memory.alloc(4);all(list);const d=list.readPointer(),start=d.add(8).readS32(),end=d.add(12).readS32();
const widgets=[];for(let i=start;i<end;i++){const w=d.add(20+i*4).readPointer();widgets.push({w,object:w.toString(),...describe(w,false)});}
const graphics=[];const scenes=new Set();
const sceneOf=fn(gui,'?scene@QGraphicsView@@QBEPAVQGraphicsScene@@XZ','pointer',['pointer']);
const itemsOf=fn(gui,'?items@QGraphicsScene@@QBE?AV?$QList@PAVQGraphicsItem@@@@XZ','pointer',['pointer','pointer']);
const asObject=fn(gui,'?toGraphicsObject@QGraphicsItem@@QAEPAVQGraphicsObject@@XZ','pointer',['pointer']);
for(const item of widgets){if(item.visible!=='true')continue;if(!inherits(item.w,Memory.allocUtf8String('QGraphicsView')))continue;const scene=sceneOf(item.w);if(scene.isNull()||scenes.has(scene.toString()))continue;scenes.add(scene.toString());
 const items=Memory.alloc(4);itemsOf(scene,items);const block=items.readPointer(),first=block.add(8).readS32(),last=block.add(12).readS32();
 for(let i=first;i<last;i++){const gi=block.add(20+i*4).readPointer(),o=asObject(gi);if(o.isNull())continue;graphics.push({w:o,gi,view:item.w,object:o.toString(),graphics_item:gi.toString(),scene:scene.toString(),...describe(o,true)});}
}
if(REQUEST.action==='simulator-inspect'){send({widgets:widgets.map(({w,...x})=>x),graphics:graphics.map(({w,gi,view,...x})=>x)});}else{
 const matches=[...widgets,...graphics].filter(x=>x.name===REQUEST.object_name&&x.visible==='true');if(!REQUEST.object_name||matches.length!==1)throw Error('Expected one exact objectName, found '+matches.length);
 const item=matches[0];
 if(REQUEST.action==='simulator-read'){const {w,gi,view,...result}=item;send({widget:result});}else if(item.gi){
 if(item.enabled!=='true'||item.visible!=='true')throw Error('Target is not visible and enabled');
 if(['Button','ButtonItem'].includes(item.class)){
 const invoke=fn(core,'?invokeMethod@QMetaObject@@SA_NPAVQObject@@PBDW4ConnectionType@Qt@@VQGenericArgument@@333333333@Z','bool',['pointer','pointer','int',...Array(20).fill('pointer')],'mscdecl');
 if(!['simulator-click','simulator-press','simulator-release'].includes(REQUEST.action))throw Error('Button supports click/press/release');
 const methods=REQUEST.action==='simulator-press'?['pressed']:REQUEST.action==='simulator-release'?['released']:['pressed','released','clicked'];
 for(const method of methods)if(!item.methods.includes(method+'()'))throw Error('Missing native signal '+method);
 send({native_write_started:true});
 for(const method of methods){if(!invoke(item.w,Memory.allocUtf8String(method),2,...Array(20).fill(ptr(0))))throw Error('Qt rejected '+method);}
 setTimeout(()=>send({queued_native_signals:methods,object_name:item.name}),300);
 }else if(['NumberIOField','StringIOField'].includes(item.class)&&REQUEST.action==='simulator-input'){
 if(item.properties.editMode!=='1')throw Error(item.class+' is not in input mode (editMode=1)');
 // Let the original field parse or store the text and enforce its configured limits.
 // In Qt4 QSSLineEdit, clear() enters editing; returnPressed alone can merely
 // start editing and therefore cannot be reported as a completed PLC write.
 const text=String(REQUEST.value);
 if(text.length>256||text.includes('\0'))throw Error('Input text exceeds the native input adapter limit');
 if(!item.methods.includes('clear()')||!item.methods.includes('slot_returnPressed()'))throw Error('Missing native field editor methods');
 const str=Memory.alloc(4),utf=Memory.allocUtf16String(text),variant=Memory.alloc(16);
 fn(core,'??0QString@@QAE@PBVQChar@@H@Z','pointer',['pointer','pointer','int'])(str,utf,text.length);
 fn(core,'??0QVariant@@QAE@ABVQString@@@Z','pointer',['pointer','pointer'])(variant,str);
 const invoke=fn(core,'?invokeMethod@QMetaObject@@SA_NPAVQObject@@PBDW4ConnectionType@Qt@@VQGenericArgument@@333333333@Z','bool',['pointer','pointer','int',...Array(20).fill('pointer')],'mscdecl');
 const writeProperty=fn(core,'?setProperty@QObject@@QAE_NPBDABVQVariant@@@Z','bool',['pointer','pointer','pointer']);
 // Qt4 can dispatch queued slots through static metacalls, bypassing the
 // object's virtual qt_metacall. Use the owned window's queued update event
 // to prepare editing on its GUI thread instead.
 const hosts=widgets.filter(x=>x.name==='MainWindow'&&x.visible==='true');
 if(hosts.length!==1)throw Error('Expected one native MainWindow for field input');
 const host=hosts[0].w;
 let prepared=false;
 const hook=Interceptor.attach(gui.getExportByName('?event@QWidget@@MAE_NPAVQEvent@@@Z'),{
   onEnter(){if(prepared||!this.context.ecx.equals(host))return;prepared=true;hook.detach();send({native_write_started:true});
     if(!invoke(item.w,Memory.allocUtf8String('clear'),1,...Array(20).fill(ptr(0)))){send({input_error:'Native edit initialization was rejected'});return;}
     const written=writeProperty(item.w,Memory.allocUtf8String('text'),variant);vd(variant);destroy(str);
     if(!written){send({input_error:'Native text property rejected input'});return;}
     const accepted=invoke(item.w,Memory.allocUtf8String('slot_returnPressed'),2,...Array(20).fill(ptr(0)));
     if(!accepted){send({input_error:'Native input commit was rejected'});return;}
     setTimeout(()=>send({queued_ui_input:true,object_name:item.name,requested_text:text,native_path:['clear','text','slot_returnPressed']}),300);
   }
 });
 if(!invoke(host,Memory.allocUtf8String('update'),2,...Array(20).fill(ptr(0)))){hook.detach();vd(variant);destroy(str);throw Error('Native GUI dispatch was rejected');}
 }else{throw Error('Unsupported graphics action; use input for NumberIOField or StringIOField');}
 }else{
 if(!['simulator-click','simulator-input'].includes(REQUEST.action))throw Error('Standard widget supports click/input only');
 const click=REQUEST.action==='simulator-click';
 if(!inherits(item.w,Memory.allocUtf8String(click?'QAbstractButton':'QLineEdit')))throw Error('Target is not a supported '+(click?'QAbstractButton':'QLineEdit'));
 if(item.enabled!=='true'||item.visible!=='true')throw Error('Target is not visible and enabled');
 const invoke=fn(core,'?invokeMethod@QMetaObject@@SA_NPAVQObject@@PBDW4ConnectionType@Qt@@VQGenericArgument@@333333333@Z','bool',['pointer','pointer','int',...Array(20).fill('pointer')],'mscdecl');
 const args=Array(20).fill(ptr(0));const keep=[];
 if(!click){const str=String(REQUEST.value),s=Memory.alloc(4),u=Memory.allocUtf16String(str),name=Memory.allocUtf8String('QString');fn(core,'??0QString@@QAE@PBVQChar@@H@Z','pointer',['pointer','pointer','int'])(s,u,str.length);args[0]=s;args[1]=name;keep.push(s,u,name);}
 const method=Memory.allocUtf8String(click?'click':'setText');keep.push(method);
 send({native_write_started:true});
 const accepted=invoke(item.w,method,2,...args);if(!accepted)throw Error('Qt rejected operation');
 setTimeout(()=>{send({queued:true,method:click?'click':'setText',object_name:item.name});},400);
 }
}
'''


def screenshot(pid, output):
    import ctypes as c
    from ctypes import wintypes as w
    from PIL import ImageGrab
    user=c.WinDLL('user32',use_last_error=True)
    user.GetWindowThreadProcessId.argtypes=[w.HWND,c.POINTER(w.DWORD)]
    user.IsWindowVisible.argtypes=[w.HWND]
    found=[]
    callback_type=c.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    def visit(hwnd, unused):
        owner=w.DWORD();user.GetWindowThreadProcessId(hwnd,c.byref(owner))
        if owner.value==pid and user.IsWindowVisible(hwnd):found.append(hwnd)
        return True
    callback=callback_type(visit)
    user.EnumWindows(callback,0)
    if not found:raise RuntimeError('Owned simulator has no visible top-level window')
    # Capture each owned top-level window, including a modal if present.
    images=[]
    captures=[]
    for index,hwnd in enumerate(found):
        target=output if index==0 else output.with_name(output.stem+'-'+str(index)+output.suffix)
        grab_started_epoch_ms=time.time_ns()/1_000_000
        captured=ImageGrab.grab(window=hwnd)
        grab_returned_epoch_ms=time.time_ns()/1_000_000
        captured.save(target)
        images.append(str(target))
        captures.append({'image':str(target),'window_handle':int(hwnd),
                         'grab_started_epoch_ms':grab_started_epoch_ms,
                         'grab_returned_epoch_ms':grab_returned_epoch_ms})
    return {'action':'simulator-screenshot','simulator_pid':pid,'images':images,'captures':captures}


class NativeReadTimeout(TimeoutError):
    native_operation = 'unknown'

    def __init__(self, details):
        self.native_read = details
        super().__init__('Native read deadline expired during '+details['stage']+'; no automatic replay')


class NativeReadCleanupError(RuntimeError):
    native_operation = 'unknown'

    def __init__(self, details, error):
        self.native_read = details
        super().__init__('Native read cleanup completion unknown: '+str(error))


class NativeWriteUncertain(RuntimeError):
    native_operation = 'unknown'

    def __init__(self, details, error):
        self.native_write=details
        super().__init__('Native write completion unknown: '+str(error)+'; no automatic replay')


def execute_read(pid, request):
    """Bound cooperative Frida calls for reads only; never queue a GUI action."""
    if request['action'] not in READ_ACTIONS:
        raise ValueError('Read cancellation must not be used for native writes or clicks')
    import frida
    started = time.monotonic()
    deadline = started + READ_BUDGET_S
    token = frida.Cancellable()
    timer = threading.Timer(max(0, deadline-time.monotonic()), token.cancel)
    timer.daemon = True
    result = []
    received = threading.Event()
    session = None
    stage = 'attach'
    completed = []
    cleanup = 'no session returned'
    cleanup_error = None
    failure = None
    payload = None

    def check_deadline():
        if time.monotonic() >= deadline:
            token.cancel()
        token.raise_if_cancelled()

    def receive(message, data):
        result.append(message)
        received.set()

    timer.start()
    try:
        with token:
            try:
                check_deadline()
                session = frida.attach(pid)
                check_deadline(); completed.append(stage)
                stage = 'create_script'
                script = session.create_script('const REQUEST='+json.dumps(request,ensure_ascii=False)+';\n'+SCRIPT)
                check_deadline(); completed.append(stage)
                script.on('message', receive)
                stage = 'load'
                check_deadline()
                script.load()
                check_deadline(); completed.append(stage)
                stage = 'result'
                if not received.wait(max(0, deadline-time.monotonic())):token.cancel()
                check_deadline()
                if not result:
                    raise TimeoutError('Simulator read did not return')
                errors = [x for x in result if x.get('type') == 'error']
                if errors:
                    raise RuntimeError(errors[0].get('description', str(errors[0])))
                payload = result[-1]['payload']
                if payload.get('input_error'):
                    raise RuntimeError(payload['input_error'])
                completed.append(stage)
            except Exception as error:
                failure = error
            finally:
                if session is not None:
                    if token.is_cancelled or time.monotonic() >= deadline:
                        cleanup = 'not started; deadline exhausted'
                    else:
                        stage = 'detach'
                        try:
                            check_deadline()
                            session.detach()
                            check_deadline(); completed.append(stage)
                            cleanup = 'detached'
                        except Exception as error:
                            cleanup = 'unknown'
                            cleanup_error = error
                            if failure is None:
                                failure = error
    finally:
        timer.cancel()
    details = dict(budget_s=READ_BUDGET_S, elapsed_s=time.monotonic()-started,
                   stage=stage, completed_stages=completed, result_received=bool(result), cleanup=cleanup,
                   frida_version=getattr(frida, '__version__', None))
    if token.is_cancelled or time.monotonic() >= deadline:
        raise NativeReadTimeout(details) from failure
    if cleanup_error is not None:
        details['cleanup_error'] = str(cleanup_error)
        if failure is not cleanup_error:
            details['operation_error'] = str(failure)
        raise NativeReadCleanupError(details, cleanup_error) from failure
    if failure is not None:
        raise failure
    return {'action':request['action'], 'simulator_pid':pid, **payload,
            'native_operation':'finished', 'native_read':details}


def execute(pid, request):
    if request['action']=='simulator-screenshot':return screenshot(pid,Path(request['output']))
    if request['action'] in READ_ACTIONS:return execute_read(pid, request)
    import frida
    result = []; started=False; received=threading.Event()
    def receive(message, data):
        nonlocal started
        if message.get('payload',{}).get('native_write_started'):
            started=True;return
        result.append(message)
        received.set()
    session = frida.attach(pid)
    stage='create_script';failure=None;payload=None
    try:
        script = session.create_script('const REQUEST='+json.dumps(request,ensure_ascii=False)+';\n'+SCRIPT)
        script.on('message', receive)
        stage='load'
        try:script.load()
        except Exception as error:
            raise NativeWriteUncertain({'stage':stage,'action_started':started},error) from error
        stage='result'
        received.wait(WRITE_RESULT_BUDGET_S)
        if not result:raise NativeWriteUncertain({'stage':stage,'action_started':started},'Result deadline expired')
        errors=[x for x in result if x.get('type')=='error']
        if errors:
            detail=errors[0].get('description',str(errors[0]))
            if started:raise NativeWriteUncertain({'stage':stage,'action_started':True},detail)
            raise RuntimeError(detail)
        payload=result[-1]['payload']
        if payload.get('input_error'):raise NativeWriteUncertain({'stage':stage,'action_started':started},payload['input_error'])
    except Exception as error:failure=error
    finally:
        try:session.detach()
        except Exception as error:
            raise NativeWriteUncertain({'stage':'detach','action_started':started,
                                        'operation_error':str(failure) if failure else None},error) from error
    if failure is not None:raise failure
    return {'action':request['action'],'simulator_pid':pid,**payload,'native_operation':'finished'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('inspect','click','press','release','input','read','screenshot'))
    parser.add_argument('--ipc-dir',type=Path,required=True)
    parser.add_argument('--simulator-pid',type=int,required=True)
    parser.add_argument('--object-name')
    parser.add_argument('--value')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.action in ('click','press','release','input','read') and not args.object_name:parser.error('--object-name is required')
    if args.action=='input' and args.value is None:parser.error('--value is required')
    if args.action=='screenshot' and not args.output:parser.error('--output is required')
    if not (args.ipc_dir/'status.json').is_file():parser.error('No service status at --ipc-dir')
    request={'action':'simulator-'+args.action,'simulator_pid':args.simulator_pid,'object_name':args.object_name,'value':args.value}
    if args.output:request['output']=str(args.output.resolve())
    identifier=uuid.uuid4().hex
    pending=args.ipc_dir/(identifier+'.tmp')
    pending.write_text(json.dumps(request,ensure_ascii=False),encoding='utf8')
    pending.replace(args.ipc_dir/(identifier+'.request.json'))
    print(json.dumps({'request_id':identifier,'response':str(args.ipc_dir/(identifier+'.response.json'))}))

if __name__=='__main__':main()
