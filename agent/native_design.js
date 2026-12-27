// InoTouchPad V1R7C01SPC6 (Win32, Qt 4). Loaded only by designer.py.
// Commands come from the validated design request, never an external script.
// Keep the Qt event loop responsive. Each step runs on the GUI thread.
if(Process.arch!=='ia32')throw Error('Expected x86 editor');
const core=Process.getModuleByName('QtCore4.dll'),gui=Process.getModuleByName('QtGui4.dll');
function fn(m,n,r,a,abi='thiscall'){return new NativeFunction(m.getExportByName(n),r,a,abi);}
const all=fn(gui,'?allWidgets@QApplication@@SA?AV?$QList@PAVQWidget@@@@XZ','pointer',['pointer'],'mscdecl');
const property=fn(core,'?property@QObject@@QBE?AVQVariant@@PBD@Z','pointer',['pointer','pointer','pointer']);
const toString=fn(core,'?toString@QVariant@@QBE?AVQString@@XZ','pointer',['pointer','pointer']);
const destroy=fn(core,'??1QString@@QAE@XZ','void',['pointer']);
const vd=fn(core,'??1QVariant@@QAE@XZ','void',['pointer']);
const inherits=fn(core,'?inherits@QObject@@QBE_NPBD@Z','bool',['pointer','pointer']);
function get(w,n){const v=Memory.alloc(16),s=Memory.alloc(4);property(w,v,Memory.allocUtf8String(n));try{toString(v,s);try{const d=s.readPointer(),len=d.add(8).readS32();if(len<0||len>100000)throw Error('Invalid QString');return d.add(12).readPointer().readUtf16String(len);}finally{destroy(s);}}finally{vd(v);}}
const metaAccess=new Map();
function meta(w){
 const virtual=w.readPointer().readPointer(),key=virtual.toString();
 if(!metaAccess.has(key))metaAccess.set(key,new NativeFunction(virtual,'pointer',['pointer'],{abi:'thiscall',scheduling:'exclusive'}));
 return metaAccess.get(key)(w);
}
function cls(w){return meta(w).add(4).readPointer().readUtf8String();}

const nil=ptr(0);
const strings=new Map();
function cstr(s){ if(!strings.has(s))strings.set(s,Memory.allocUtf8String(s));return strings.get(s);}
function is(o,t){return o&&!o.isNull()&&!!inherits(o,cstr(t));}
function listOf(q){const d=q.readPointer(),a=d.add(8).readS32(),b=d.add(12).readS32();if(a<0||b<a||b-a>50000)throw Error('Invalid list');const output=[];for(let i=a;i<b;i++)output.push(d.add(20+i*4).readPointer());return output;}
function widgets(){const q=Memory.alloc(4);all(q);return listOf(q);}
function single(a,what){if(a.length!==1)throw Error(what+': '+a.length+' matches');return a[0];}
const popup=fn(gui,'?activePopupWidget@QApplication@@SAPAVQWidget@@XZ','pointer',[],'mscdecl');
const modal=fn(gui,'?activeModalWidget@QApplication@@SAPAVQWidget@@XZ','pointer',[],'mscdecl');
const ancestor=fn(gui,'?isAncestorOf@QWidget@@QBE_NPBV1@@Z','bool',['pointer','pointer']);
const invoke=fn(core,'?invokeMethod@QMetaObject@@SA_NPAVQObject@@PBDW4ConnectionType@Qt@@VQGenericArgument@@333333333@Z','bool',['pointer','pointer','int',...Array(20).fill('pointer')],'mscdecl');
const noargs=Array(20).fill(nil);
let myWindow;
const isVisible=fn(gui,'?isVisible@QWidget@@QBE_NXZ','bool',['pointer']);
const onscreen=w=>!!isVisible(w),label=w=>get(w,'objectName');
function projectName(){
 const data=myWindow.add(0x180).readPointer(),len=data.add(8).readS32();
 if(len<0||len>4096)throw Error('Project name unreadable');
 return len?data.add(12).readPointer().readUtf16String(len).replaceAll('\\','/'):'';
}
let stepScope=null;
function busy(){return myWindow.add(0x233).readU8()!==0 || myWindow.add(0x18c).readU8()!==0;}
function waitFor(what){
 if(!waitStart)waitStart=Date.now();
 if(Date.now()-waitStart>18000)throw Error('Timeout waiting for '+what);
 return {pending:true};
}
function scope(){
 if(stepScope)return stepScope;
 const project=projectName();
 if(project&&!project.toLowerCase().startsWith(job.workspace.toLowerCase()+'/'))throw Error('Project outside this workspace');
 const dlg=modal(),root=dlg.isNull()?myWindow:dlg;
 return stepScope={project,dlg,root,ws:widgets().filter(w=>w.equals(root)||!!ancestor(root,w))};
}
let changed=false;

function invokeButton(w,method){
 if(!invoke(w,cstr(method),2,...noargs))throw Error('Editor refused '+method);
 changed=true;
 return {queued:method};
}

const cache=new Map();
function qcall(sig,rt,...args) {

 let call=cache.get(sig);
 if(!call){const params=args.map(a=>typeof a==='number'?'int':'pointer');
 call=fn(gui.findExportByName(sig)?gui:core,sig,rt,params,/^\?(editingFinished|activated|commitData|closeEditor|edit(Item)?|item(Double)?Clicked|set(CurrentIndex|CurrentItem|Selected))@/.test(sig)?{abi:'thiscall',exceptions:'propagate'}:'thiscall');cache.set(sig,call);}
 return call(...args);
}
function qp(sig,...args){return qcall(sig,'pointer',...args);}
function qi(sig,...args){return qcall(sig,'int',...args);}
function qv(sig,...args){return qcall(sig,'void',...args);}
function jsstr(q){const d=q.readPointer(),n=d.add(8).readS32();if(n<0||n>100000)throw Error('QString too long');return n?d.add(12).readPointer().readUtf16String(n):'';}
function qtText(sig,w,...args){const out=Memory.alloc(4);qp(sig,w,out,...args);try{return jsstr(out);}finally{destroy(out);}}
function qstr(t){const str=Memory.alloc(4),s=Memory.allocUtf16String(t);qp('??0QString@@QAE@PBVQChar@@H@Z',str,s,t.length);return str;}
function setLine(w,t){
 if(!is(w,'QLineEdit')||!['Normal','0'].includes(get(w,'echoMode')))throw Error('Not an ordinary input');
 const val=qstr(t);
 try{changed=true;qv('?setText@QLineEdit@@QAEXABVQString@@@Z',w,val);}finally{destroy(val);}
 if(get(w,'text')!==t)throw Error('Text was rejected');
}
function tableCells(w,max=50){
 if(!is(w,'QTableWidget'))return {class:cls(w),table:false};
 const r=qi('?rowCount@QTableWidget@@QBEHXZ',w),c=qi('?columnCount@QTableWidget@@QBEHXZ',w),rows=[];
 for(let j=0;j<Math.min(max,r);j++){
 const row=[];
 for(let i=0;i<Math.min(12,c);i++){
 const o=qp('?item@QTableWidget@@QBEPAVQTableWidgetItem@@HH@Z',w,j,i);
 const widget=qp('?cellWidget@QTableWidget@@QBEPAVQWidget@@HH@Z',w,j,i);
 row.push((o.isNull()?'':qtText('?text@QTableWidgetItem@@QBE?AVQString@@XZ',o))+(widget.isNull()?'':'<'+cls(widget)+'>'));}
 rows.push(row);}
 return {r,c,current:qi('?currentRow@QTableWidget@@QBEHXZ',w),rows};
}
function treeNodes(w,max=120) {
 if(!is(w,'QTreeWidget'))throw Error('Not a tree');
 const count=qi('?columnCount@QTreeWidget@@QBEHXZ',w),root=qp('?invisibleRootItem@QTreeWidget@@QBEPAVQTreeWidgetItem@@XZ',w),cur=qp('?currentItem@QTreeWidget@@QBEPAVQTreeWidgetItem@@XZ',w);
 const out=[];
 function children(o,path) {
 const n=qi('?childCount@QTreeWidgetItem@@QBEHXZ',o);
 for(let i=0;i<n&&out.length<max;i++){
 const it=qp('?child@QTreeWidgetItem@@QBEPAV1@H@Z',o,i),p=[...path,i],col=[];
 for(let j=0;j<Math.min(count,8);j++)col.push(qtText('?text@QTreeWidgetItem@@QBE?AVQString@@H@Z',it,j));
 out.push({it,path:p,selected:cur.equals(it),col}); if(p.length<22)children(it,p);
 }}
 children(root,[]);return out;
}
function newDialog(){
 const s=scope();
 if(cls(s.root)!=='NewProjectDialog'||s.project)throw Error('New project dialog required');
 const table=single(s.ws.filter(w=>is(w,'ProductTable')&&onscreen(w)),'device list');
 const inputs=s.ws.filter(w=>is(w,'InoLineEdit')&&onscreen(w)).sort((a,b)=>Number(get(a,'y'))-Number(get(b,'y')));
 if(inputs.length!==2)throw Error('Expected name and location');
 return {...s,table,inputs};
}

function button(ws,text){
 return single(ws.filter(w=>is(w,'QAbstractButton')&&onscreen(w)&&get(w,'text').replace(/&/g,'')===text),'Button '+text);
}
function prepareNew(){
 const {ws,inputs}=newDialog(),tree=single(ws.filter(w=>is(w,'QTreeWidget')&&onscreen(w)),'Model picker');
 if(!/^[a-zA-Z][a-zA-Z0-9_-]{0,44}$/.test(job.name))throw Error('Use a simple project name');
 const row=single(treeNodes(tree).filter(n=>n.col[0]===job.model),'Model '+job.model);
 const style=button(ws,'浅色模式');
 if(get(style,'checked')!=='true'&&!invoke(style,cstr('click'),1,...noargs))throw Error('Style not accepted');
 changed=true;
 treePick(tree,row,false,0);
 const ch=Memory.alloc(4);ch.writePointer(row.it);
 invokeArg(newDialog().root,'slot_selectItemChanged','QTreeWidgetItem*',ch);
 if(!qp('?currentItem@QTreeWidget@@QBEPAVQTreeWidgetItem@@XZ',tree).equals(row.it))throw Error('Model selection failed');
 setLine(inputs[1],job.workspace);
 setLine(inputs[0],job.name);
 const create=button(ws,'创建');
 return {model:row.col,style:get(style,'checked'),ready:get(create,'enabled'),values:inputs.map(w=>get(w,'text'))};
}

function screenViews(ws) {
 const views=[];
 for(const w of ws) {
  if(!is(w,'QGraphicsView')||!onscreen(w))continue;
  const scene=qp('?scene@QGraphicsView@@QBEPAVQGraphicsScene@@XZ',w);
  if(!scene.isNull())views.push({w,scene});
 }
 return views;
}
function graphicItems(scene){
 const q=Memory.alloc(4);qp('?items@QGraphicsScene@@QBE?AV?$QList@PAVQGraphicsItem@@@@XZ',scene,q);
 // A TrendView owns a chart, table, slider and toolbar. Only the root
 // belongs to the page. Children are not independent design objects.
 return listOf(q).filter(gi=>qp('?parentItem@QGraphicsItem@@QBEPAV1@XZ',gi).isNull())
   .map(gi=>({gi,o:qp('?toGraphicsObject@QGraphicsItem@@QAEPAVQGraphicsObject@@XZ',gi)}));
}

function variantResult(sig,w,...args){const v=Memory.alloc(16),s=Memory.alloc(4);qp(sig,w,v,...args);try{toString(v,s);try{return jsstr(s);}finally{destroy(s);}}finally{vd(v);}}
function listItems(w){
 const items=[];
 let count=qi('?count@QListWidget@@QBEHXZ',w);
 for(let i=0;i<Math.min(120,count);i++){
  const it=qp('?item@QListWidget@@QBEPAVQListWidgetItem@@H@Z',w,i);
  const text=qtText('?text@QListWidgetItem@@QBE?AVQString@@XZ',it);

  items.push({it,w,i,text});
 }return items;
}
function palette(ws){return ws.filter(w=>is(w,'CtrlsListWidget')&&onscreen(w)).flatMap(listItems);}
function getScene(){
 const s=scope(),{ws,root,project}=s;
 if(!project||!root.equals(myWindow))throw Error('Design surface unavailable');
 if(s.view)return s.view; // scoped to one GUI callback
 const view=single(screenViews(ws),'active view');
 // The tree can change before the editor swaps canvases. Validate the
 // actual scene on which the operation is about to run, including batches
 // that continue on an already open page.
 const target=spec.page;
 if(!target||!Number.isInteger(target.number)||!target.name)throw Error('Missing target page');
 const {scene}=view;
 if(cls(scene)!=='ScreenScene'||get(scene,'screenId')!==String(target.number)||
    get(scene,'objectName')!==target.name)throw Error('Active screen does not match target page');
 return s.view={...view,ws,project};
}
function sceneRect(scene){const out=Memory.alloc(32);qp('?sceneRect@QGraphicsScene@@QBE?AVQRectF@@XZ',scene,out);return [0,8,16,24].map(s=>out.add(s).readDouble());}

const postEvent=fn(core,'?postEvent@QCoreApplication@@SAXPAVQObject@@PAVQEvent@@@Z','void',['pointer','pointer'],'mscdecl');
const allocateEvent=fn(Process.getModuleByName('MSVCR90.dll'),'??2@YAPAXI@Z','pointer',['uint'],'mscdecl');
function mouse(v,pt,type,state,button=1) {
 const g=Memory.alloc(8),ev=allocateEvent(128);
 qp('?mapToGlobal@QWidget@@QBE?AVQPoint@@ABV2@@Z',v,g,pt);
 qp('??0QMouseEvent@@QAE@W4Type@QEvent@@ABVQPoint@@1W4MouseButton@Qt@@V?$QFlags@W4MouseButton@Qt@@@@V?$QFlags@W4KeyboardModifier@Qt@@@@@Z',ev,type,pt,g,button,state,0);
 postEvent(v,ev);return true;
}
function rectOf(gi){
 const r=Memory.alloc(32);
 qp('?sceneBoundingRect@QGraphicsItem@@QBE?AVQRectF@@XZ',gi,r);
 return [0,8,16,24].map(n=>r.add(n).readDouble());
}
const selected=fn(gui,'?isSelected@QGraphicsItem@@QBE_NXZ','bool',['pointer']);

function pointIn(w,x,y){
 const p=Memory.alloc(8),f=Memory.alloc(16);
 f.writeDouble(x);f.add(8).writeDouble(y);
 qp('?mapFromScene@QGraphicsView@@QBE?AVQPoint@@ABVQPointF@@@Z',w,p,f);return p;
}
function drag(w,r){
 const [x,y,width,height]=r,v=qp('?viewport@QAbstractScrollArea@@QBEPAVQWidget@@XZ',w);
 const a=pointIn(w,x,y),b=pointIn(w,x+width,y+height);
 const result=[];
 result.push(mouse(v,a,5,0,0),mouse(v,a,2,1));
 if(width||height)result.push(mouse(v,pointIn(w,x+width/2,y+height/2),5,1,0),mouse(v,b,5,1,0));
 result.push(mouse(v,b,3,0));
 return [[a.readS32(),a.add(4).readS32(),b.readS32(),b.add(4).readS32()],result];
}
let pendingDraw=null;
function draw(kind,rect){
 const {w,scene,ws}=getScene(),tool=single(palette(ws).filter(i=>i.text===kind),'tool');
 changed=true;
 qv('?setCurrentItem@QListWidget@@QAEXPAVQListWidgetItem@@@Z',tool.w,tool.it);
 qv('?itemClicked@QListWidget@@IAEXPAVQListWidgetItem@@@Z',tool.w,tool.it);
 pendingDraw=graphicItems(scene).filter(e=>!e.o.isNull()).length;
 const m=drag(w,rect);
 return {drawn:kind};
}

function snap(o,keys=['objectName','text','font','alignment','tagId','writeTagId','autoResize',
 'editMode','decimals','maxLength','pixmapName','isSystemStyle','styleSheet']){
 const p={};
 for(const k of keys){try{p[k]=get(o,k);}catch(e){p[k]=String(e);}}
 return p;
}
function snapshot(){const {scene}=getScene();return {canvas:sceneRect(scene),items:graphicItems(scene).filter(({o})=>!o.isNull()).map(({gi,o})=>({c:cls(o),r:rectOf(gi),p:snap(o,job.keys||(cls(o)==='TrendView'?['objectName','timeInterval','leftYMin','leftYMax','rightYMin','rightYMax','trendInfomation']:undefined))}))};}
const put=fn(core,'?setProperty@QObject@@QAE_NPBDABVQVariant@@@Z','bool',['pointer','pointer','pointer']);
function setP(o,k,v){
 const variant=Memory.alloc(32);
 if(typeof v==='string'){
  const val=qstr(v);
  try{qp('??0QVariant@@QAE@ABVQString@@@Z',variant,val);}finally{destroy(val);}
 }else if(typeof v==='boolean'){
  qp('??0QVariant@@QAE@_N@Z',variant,Number(v));
 }else if(typeof v==='number'&&Number.isInteger(v)){
  qp('??0QVariant@@QAE@H@Z',variant,v);

 }else if(['geometry','rect'].includes(k)&&v.length===4){
  const r=Memory.alloc(16),[x,y,w,h]=v;
  [x,y,x+w-1,y+h-1].forEach((z,i)=>r.add(i*4).writeS32(z));
  qp('??0QVariant@@QAE@ABVQRect@@@Z',variant,r);
 }else throw Error('Unsupported value type');
 try{
  changed=true;
  if(!put(o,cstr(k),variant))throw Error('Property rejected: '+k);
 }finally{vd(variant);}
}
function selectedItem(scene){return single(graphicItems(scene).filter(({gi,o})=>!o.isNull()&&selected(gi)),'selected item');}
function editCurrent(){
 const {scene}=getScene();
 const {o,gi}=job.name?locate(scene,job.name):selectedItem(scene);
 if(cls(o)!==job.kind || (job.expect && label(o)!==job.expect))throw Error('Control type or identity changed');
 if(job.add && (pendingDraw===null || graphicItems(scene).filter(e=>!e.o.isNull()).length!==pendingDraw+1))throw Error('New control was not drawn');
 const keys=Object.keys(job.set),before=snap(o,keys);
 for(const [k,v] of Object.entries(job.set)){
 if(!['autoResize','text','objectName','geometry','rect','pixmapName','isSystemStyle'].includes(k))throw Error('Not supported');
 setP(o,k,v);
 }
 if(job.pos)moveTo(gi,...job.pos);
 if(!invoke(scene,cstr('slot_setModified'),1,...noargs))throw Error('Unable to notify scene');
 return {c:cls(o),r:rectOf(gi),before,after:snap(o,keys)};
}
function locate(scene,name){
 return single(graphicItems(scene).filter(({o})=>!o.isNull()&&label(o)===name),'control '+name);
}
function moveTo(gi,x,y){
 const p=Memory.alloc(16);p.writeDouble(x);p.add(8).writeDouble(y);
 qv('?setPos@QGraphicsItem@@QAEXABVQPointF@@@Z',gi,p);
}
function mainTree(){
 const {project,ws,root}=scope();
 if(!project||!root.equals(myWindow))throw Error('Require project with no dialog');
 const tree=single(ws.filter(w=>is(w,'ProjectTreeWidget')&&onscreen(w)),'project tree');
 return {tree,rows:treeNodes(tree,900)};
}
function gotoNode(text){
 const {tree,rows}=mainTree();
 const found=single(rows.filter(r=>r.col[0]===text),'tree item '+text);
 changed=true;
 qv('?setCurrentItem@QTreeWidget@@QAEXPAVQTreeWidgetItem@@@Z',tree,found.it);
 qv('?itemDoubleClicked@QTreeWidget@@IAEXPAVQTreeWidgetItem@@H@Z',tree,found.it,0);
 return {activated:text};
}

function choose(prop){
 const {ws,scene}=getScene();
 if(prop){
  const tree=single(scope().ws.filter(w=>cls(w)==='InoTreeWidget'&&onscreen(w)&&treeNodes(w,45).some(n=>n.col[0]==='属性')),'property tree');
  const it=single(treeNodes(tree).filter(n=>n.col[0]===prop),'property category '+prop).it;
  qv('?setCurrentItem@QTreeWidget@@QAEXPAVQTreeWidgetItem@@@Z',tree,it);
  qv('?itemClicked@QTreeWidget@@IAEXPAVQTreeWidgetItem@@H@Z',tree,it,0);
 }
 return {category:prop};
}
function widgetText(w){
 if(is(w,'QAbstractButton')||is(w,'QLabel'))return (get(w,'text')||get(w,'toolTip')).slice(0,60);
 if(is(w,'QLineEdit')&&['Normal','0'].includes(get(w,'echoMode')))return get(w,'text').slice(0,66);
 if(is(w,'QComboBox'))return get(w,'currentText').slice(0,66);
 if(is(w,'QPlainTextEdit'))return get(w,'plainText').slice(0,66);
 return '';
}

function editorChild(type){const {ws}=scope();return single(ws.filter(w=>is(w,type)&&onscreen(w)),type);}
function userAction(clsName,title){
 const root=editorChild(clsName);
 const choices=scope().ws.filter(w=>onscreen(w)&&is(w,'QAbstractButton')&&ancestor(root,w)&&widgetText(w).replace(/&/g,'')===title);
 const b=single(choices,title);
 if(get(b,'enabled')!=='true')throw Error('Disabled '+title);
 return invokeButton(b,'click');
}

function under(parent,k,visible=true){
 return single(scope().ws.filter(w=>(!visible||onscreen(w))&&!w.equals(parent)&&ancestor(parent,w)&&is(w,k)),k);
}
function treePick(t,node,dbl=false,col=0){
 qv('?setCurrentItem@QTreeWidget@@QAEXPAVQTreeWidgetItem@@@Z',t,node.it);
 if(dbl)qv('?itemDoubleClicked@QTreeWidget@@IAEXPAVQTreeWidgetItem@@H@Z',t,node.it,col);
 else qv('?itemClicked@QTreeWidget@@IAEXPAVQTreeWidgetItem@@H@Z',t,node.it,col);
}
function addFunction(name,dbl=true) {
 if(!['ActivateScreen','IncreaseValue','SetBit','ResetBit'].includes(name))throw Error('Unsupported');
 const parent=editorChild('FuncEditor'),tree=under(parent,'InoTreeWidget',false);
 const row=single(treeNodes(tree,750).filter(n=>n.col[0]===name),name);
 changed=true;
 treePick(tree,row,dbl);
 return {chosen:row.col[0]};
}
function funRows(){
 const tree=editorChild('FuncView');
 return treeNodes(tree).map(r=>[r.path,r.col,r.selected,r.col.map((v,i)=>{
 const w=qp('?itemWidget@QTreeWidget@@QBEPAVQWidget@@PAVQTreeWidgetItem@@H@Z',tree,r.it,i);
 return w.isNull()?'':[cls(w),widgetText(w)];})]);
}
function table(t){
 const view=editorChild(t);
 if(!is(view,'QTableView'))throw Error('Not a table '+t);
 const m=qp('?model@QAbstractItemView@@QBEPAVQAbstractItemModel@@XZ',view);
 const vh=qp('?verticalHeader@QTableView@@QBEPAVQHeaderView@@XZ',view);
 const hh=qp('?horizontalHeader@QTableView@@QBEPAVQHeaderView@@XZ',view);
 const r=qi('?count@QHeaderView@@QBEHXZ',vh),c=qi('?count@QHeaderView@@QBEHXZ',hh);
 const nullIndex=Memory.alloc(16);qp('??0QModelIndex@@QAE@XZ',nullIndex);
 function idx(y,x){
  const i=Memory.alloc(16);
  if(y<0||x<0||y>=r||x>=c)throw Error('Bad cell '+y+','+x+' in '+r+','+c);
  qp('?sibling@QAbstractItemModel@@QBE?AVQModelIndex@@HHABV2@@Z',m,i,y,x,nullIndex);
  if(i.readS32()!==y||i.add(4).readS32()!==x)throw Error('Invalid cell index '+y+','+x+' received '+i.readS32()+','+i.add(4).readS32());
  return i;
 }
 return {view,m,r,c,idx};
}
function modelValue(i,role=0){
 return variantResult('?data@QModelIndex@@QBE?AVQVariant@@H@Z',i,role);
}
function grid(type,top=0,limit=5,columns,role){
 const {view,m,r,c,idx}=table(type);
 const headers=[],rows=[];
 for(let x=0;x<Math.min(c,48);x++){
  if(!columns||columns.includes(x))headers.push([x,variantResult('?headerData@QAbstractItemModel@@UBE?AVQVariant@@HW4Orientation@Qt@@H@Z',m,x,1,0)]);
 }
 for(let y=top;y<Math.min(r,top+limit);y++)rows.push(headers.map(([x])=>modelValue(idx(y,x),role)));
 return {r,c,headers,rows};
}
function editCell(t,y,x){
 const {view,idx}=table(t);
 const i=idx(y,x);
 qv('?setCurrentIndex@QAbstractItemView@@QAEXABVQModelIndex@@@Z',view,i);
 qv('?edit@QAbstractItemView@@QAEXABVQModelIndex@@@Z',view,i);
 return {editing:[y,x]};
}

function commitView(v,ed) {
 qv('?commitData@QAbstractItemView@@MAEXPAVQWidget@@@Z',v,ed);
 if(onscreen(ed))qv('?closeEditor@QAbstractItemView@@MAEXPAVQWidget@@W4EndEditHint@QAbstractItemDelegate@@@Z',v,ed,0);
}
function writeCell(t,value,mode='line'){
 const v=editorChild(t);
 const w=under(v,mode==='line'?'QLineEdit':'QComboBox');
 if(mode==='line')setLine(w,value);
 else setCombo(w,value);
 changed=true;commitView(v,w);
 return {entered:value};
}
function choices(w) {
 const n=Number(get(w,'count'));
 if(n<0||n>5000)throw Error('too many options');
 return Array.from({length:n},(_,i)=>qtText('?itemText@QComboBox@@QBE?AVQString@@H@Z',w,i));
}
function setCombo(w,value,activate=false){
 const items=choices(w),i=items.indexOf(value);
 if(i<0)throw Error('Missing option '+value);
 changed=true;
 qv('?setCurrentIndex@QComboBox@@QAEXH@Z',w,i);
 if(activate)qv('?activated@QComboBox@@IAEXH@Z',w,i);
}
function editFun(p){
 const t=editorChild('FuncView');
 const r=single(treeNodes(t).filter(n=>n.path.join(',')===p.join(',')),'function parameter');
 qv('?setCurrentItem@QTreeWidget@@QAEXPAVQTreeWidgetItem@@H@Z',t,r.it,2);
 qv('?editItem@QTreeWidget@@QAEXPAVQTreeWidgetItem@@H@Z',t,r.it,2);
 return {param:r.col};
}
function panelOption(type,opt){
 const parent=editorChild(type),box=single(scope().ws.filter(w=>ancestor(parent,w)&&is(w,'QComboBox')&&onscreen(w)&&choices(w).includes(opt)),opt);
 setCombo(box,opt,true);
 const selected=get(box,'currentText');
 if(selected!==opt)throw Error('Unexpected option selected for '+type);
 return {selected};
}
function invokeArg(w,method,type,v,mode=1){
 const args=[...noargs];args[0]=v;args[1]=cstr(type);
 if(!invoke(w,cstr(method),mode,...args))throw Error('Editor did not accept '+method+'('+type+')');
}
function setStyle(qss){
 const ed=editorChild('QSSEditor');
 if(!editorChild('StyleEditor')||!onscreen(ed)||get(ed,'readOnly')==='true')throw Error('Need QSS editor');
 qv('?setFocus@QWidget@@QAEXXZ',ed);
 const val=qstr(qss);changed=true;
 try{invokeArg(ed,'setText','QString',val);}finally{destroy(val);}
 qv('?clearFocus@QWidget@@QAEXXZ',ed);
 return {style:get(selectedItem(getScene().scene).o,'styleSheet')};
}
function focusEvent(w,input){
 const ev=allocateEvent(64);
 qp('??0QFocusEvent@@QAE@W4Type@QEvent@@W4FocusReason@Qt@@@Z',ev,input?8:9,7);
 postEvent(w,ev);
 return {focus:input};
}
function activeProps(){
 const {gi,o}=selectedItem(getScene().scene);
 return {rect:rectOf(gi),...snap(o,job.keys||['objectName','styleSheet'])};
}
let waitStart=0;
function waitState(expect){
 const p=projectName(),m=modal(),dialog=m.isNull()?'':cls(m);
 const title=get(myWindow,'windowTitle').replaceAll('\\','/').toLowerCase();
 const match=!expect||title.includes(expect.toLowerCase()+'-its7100e(1024x600)');
 if(!dialog&&!busy()&&p.toLowerCase()===expect.toLowerCase()&&match)return {active:p};
 if(dialog&&!['QDialog','NewProjectDialog','ModalWidget'].includes(dialog))throw Error('Native dialog requires attention: '+dialog);
 if(!waitStart)waitStart=Date.now();
 if(Date.now()-waitStart>60000)throw Error('Project state has not settled');
 return {pending:true};
}

function deviceInfo(){
 const {ws,table}=newDialog(),tree=single(ws.filter(w=>is(w,'QTreeWidget')&&onscreen(w)),'model picker');
 const items=treeNodes(tree,260);
 const sel=fn(gui,'?isSelected@QTreeWidgetItem@@QBE_NXZ','bool',['pointer']);
 return {items:items.filter(r=>r.selected||sel(r.it)||['ITS7070E','ITS7100E'].includes(r.col[0])).map(r=>{
 const rect=Memory.alloc(16);qp('?visualItemRect@QTreeWidget@@QBE?AVQRect@@PBVQTreeWidgetItem@@@Z',tree,rect,r.it);
 const wd=qp('?itemWidget@QTreeWidget@@QBEPAVQWidget@@PAVQTreeWidgetItem@@H@Z',tree,r.it,0);
 return [r.col,r.path,r.selected,sel(r.it),[0,1].map(col=>qi('?checkState@QTreeWidgetItem@@QBE?AW4CheckState@Qt@@H@Z',r.it,col)),[0,4,8,12].map(i=>rect.add(i).readS32()),wd.isNull()?'':cls(wd)];
 }),product:tableCells(table).rows[1],controls:ws.filter(w=>onscreen(w)&&is(w,'QAbstractButton')&&get(w,'checked')==='true').map(w=>get(w,'text'))};
}
function clickProduct(model){
 const {ws}=newDialog();
 const tree=single(ws.filter(w=>is(w,'QTreeWidget')&&onscreen(w)),'model picker');
 const row=single(treeNodes(tree,260).filter(n=>n.col[0]===model),'device');
 qv('?scrollToItem@QTreeWidget@@QAEXPBVQTreeWidgetItem@@W4ScrollHint@QAbstractItemView@@@Z',tree,row.it,0);
 const r=Memory.alloc(16);
 qp('?visualItemRect@QTreeWidget@@QBE?AVQRect@@PBVQTreeWidgetItem@@@Z',tree,r,row.it);
 const p=Memory.alloc(8),x=r.readS32()+32,y=Math.round((r.add(4).readS32()+r.add(12).readS32())/2);
 p.writeS32(x);p.add(4).writeS32(y);
 const v=qp('?viewport@QAbstractScrollArea@@QBEPAVQWidget@@XZ',tree);
 changed=true;mouse(v,p,5,0,0);mouse(v,p,2,1);mouse(v,p,3,0);
 return {model,click:[x,y]};
}
function finishNew(){
 const {ws,inputs}=newDialog(),v=deviceInfo();
 if(inputs.some((w,i)=>get(w,'text')!==[job.name,job.workspace][i])||!v.items.some(r=>r[0][0]===job.model&&r[2]&&r[3]))throw Error('Creation form mismatch');
 return invokeButton(button(ws,'创建'),'click');
}

function fontInfo(){
 const {root,ws}=scope();
 if(cls(root)!=='QtFontDialog')throw Error('Font picker expected');
 const edits=ws.filter(w=>is(w,'InoLineEdit')&&onscreen(w)).sort((a,b)=>+get(a,'x')-(+get(b,'x')));
 const lists=ws.filter(w=>is(w,'QFontListView')&&onscreen(w)).sort((a,b)=>+get(a,'x')-(+get(b,'x')));
 if(lists.length!==3)throw Error('Invalid font lists');
 const header=lists.map(w=>single(edits.filter(e=>get(e,'x')===get(w,'x')),'font setting'));
 return {header,lists,ws};
}
function listData(v,limit=48){
 const m=qp('?model@QAbstractItemView@@QBEPAVQAbstractItemModel@@XZ',v);
 const parent=Memory.alloc(16);qp('??0QModelIndex@@QAE@XZ',parent);
 const out=[];
 for(let y=0;y<limit;y++){
  const i=Memory.alloc(16);
  qp('?sibling@QAbstractItemModel@@QBE?AVQModelIndex@@HHABV2@@Z',m,i,y,0,parent);
  if(i.readS32()!==y)break;
  out.push({i,text:modelValue(i)});
 }
 return out;
}
function applyFont(size,bold=false){
 const {header,lists,ws}=fontInfo();
 const [family,style,pixels]=header;
 const styles=listData(lists[1],15);
 const st=styles.find(r=>(bold?/^(?:粗体|加粗|Bold)$/i:/^(?:普通|常规|正常|Regular|Normal)$/i).test(r.text));
 if(!st)throw Error('Requested font weight is unavailable');
 qv('?setCurrentIndex@QAbstractItemView@@QAEXABVQModelIndex@@@Z',lists[1],st.i);
 setLine(pixels,String(size));
 const s=qstr(String(size));
 try{invokeArg(scope().root,'_q_sizeChanged','QString',s);}finally{destroy(s);}
 const current=header.map(w=>get(w,'text'));
 return {current,available:styles.map(r=>r.text),...invokeButton(button(ws,'确定'),'click')};
}

function connectTab(i){
 const b=editorChild('ConnectTabBar');
 if(!is(b,'QTabBar')||i<0||i>=qi('?count@QTabBar@@QBEHXZ',b))throw Error('Bad tab');
 qv('?setCurrentIndex@QTabBar@@QAEXH@Z',b,i);
 return {current:get(b,'currentIndex')};
}
function addDriverUI(title){
 if(!['OPCUA Tags 协议'].includes(title))throw Error('Unsupported driver');
 const t=editorChild('DriverTree');
 const row=single(treeNodes(t,500).filter(r=>r.col[0]===title),title);
 changed=true;
 treePick(t,row,true);
 return {driver:title};
}
function relativeTo(w,parent){
 const p=Memory.alloc(8),origin=Memory.alloc(8);qp('?mapTo@QWidget@@QBE?AVQPoint@@PAV1@ABV2@@Z',w,p,parent,origin);
 return [p.readS32(),p.add(4).readS32()];
}
function spinValue(spin,val){
 if(!is(spin,'QSpinBox'))throw Error('Invalid number editor');
 changed=true;
 qv('?setValue@QSpinBox@@QAEXH@Z',spin,val);
 qv('?editingFinished@QAbstractSpinBox@@IAEXXZ',spin);
 if(+get(spin,'value')!==val)throw Error('Rejected number '+val);
}
function localEndpoint(port){
 const parent=editorChild('OPCUAPropertiesEditor'),frame=under(parent,'InoIpLineEdit'),{ws}=scope();
 const octets=ws.filter(w=>is(w,'QLineEdit')&&onscreen(w)&&ancestor(frame,w)&&label(w)==='ipEdit').sort((a,b)=>+get(a,'x')-get(b,'x'));
 const radios=ws.filter(w=>is(w,'QRadioButton')&&onscreen(w)&&ancestor(parent,w)&&get(w,'checked')==='true').map(w=>get(w,'text'));
 if(octets.length!==4||!radios.includes('匿名'))throw Error('Dedicated local anonymous driver required');
 const y=relativeTo(frame,parent)[1];
 const num=single(ws.filter(w=>is(w,'QSpinBox')&&onscreen(w)&&ancestor(parent,w)&&relativeTo(w,parent)[1]===y),'port');
 if(port!==undefined){
  if(!Number.isInteger(port)||port<1024||port>65535)throw Error('Expected a test port');
  ['127','0','0','1'].forEach((s,i)=>{setLine(octets[i],s);qv('?editingFinished@QLineEdit@@IAEXXZ',octets[i]);});
  spinValue(num,port);
 }
 return {address:octets.map(w=>get(w,'text')).join('.'),port:+get(num,'value'),anonymous:true};
}

function activateConnection(){
 const {r,idx,view}=table('ConnectTable');
 if(r!==1||modelValue(idx(0,2))!=='OPCUA Tags 协议')throw Error('One OPC UA connection required');
 qv('?setCurrentIndex@QAbstractItemView@@QAEXABVQModelIndex@@@Z',view,idx(0,1));
 return {connection:modelValue(idx(0,1))};
}
function browseTags(){
 const endpoint=localEndpoint();
 if(endpoint.address!=='127.0.0.1'||endpoint.port!==job.port)throw Error('Loopback mismatch');
 return userAction('OPCUAPropertiesEditor','浏览标签');
}
function tagBrowser(){
 const {ws,root}=scope();
 if(cls(root)!=='BrowserTagsDialog')throw Error('Expected OPC UA tag browser');
 const t=single(ws.filter(w=>is(w,'QTreeWidget')&&onscreen(w)),'tag browser');
 return {t,rows:treeNodes(t,1000),ws};
}

function goOPC(name){
 const {rows,t}=tagBrowser();
 const n=rows.filter(s=>s.col[0]===name);
 if(!n.length) return waitFor('OPC UA folder '+name);
 if(n.length!==1)throw Error('Ambiguous OPC UA folder');
 qv('?expandItem@QTreeWidget@@QAEXPBVQTreeWidgetItem@@@Z',t,n[0].it);
 return {ok:name};
}

function collectLocalTags(){
 const {rows,t,ws}=tagBrowser();
 const f=single(rows.filter(n=>n.col[0]===job.program),'program');
 const p=f.path.join('.')+'.';
 const kids=rows.filter(n=>n.path.join('.').startsWith(p)&&n.path.length===f.path.length+1);
 const fullPath=rows.filter(n=>f.path.join('.').startsWith(n.path.join('.')+'.')).map(n=>n.col[0]).concat([job.program]);
 const identity=rows[0].col[0],expected='opc.tcp://127.0.0.1:'+job.port;
 if(identity!==expected||fullPath.join('/')!==job.route.join('/'))throw Error('Wrong server or branch');
 const table='OPCUAClientTagsTable';
 const initial=grid(table,0,128,[2,3,4]).rows;
 if(kids.length<Object.keys(job.tags).length)return waitFor('OPC UA fields');
 const picks=Object.entries(job.tags).map(([tag,type])=>single(kids.filter(n=>n.col[0]===tag+'['+type+']'),'typed field '+tag));
 for(const n of picks){
  const tag=n.col[0].split('[')[0];
  if(initial.some(a=>a[0].split('@|')[0]===tag))continue;
  changed=true;treePick(t,n,true);
 }
 const group=button(ws,'添加变量到组：');
 if(get(group,'checked')!=='true')invoke(group,cstr('click'),1,...noargs);
 return {chosen:picks.length,group:get(group,'checked'),path:fullPath};
}
function confirmLocalTags(){
 const {ws}=tagBrowser();
 const rows=grid('OPCUAClientTagsTable',0,256,[2,3,4]).rows;
 const actual={};
 for(const [fullName,node,type] of rows){
  const tag=fullName.split('@|')[0];
  if(actual[tag]||job.tags[tag]!==type||!node.endsWith('.'+job.program+'.'+tag))throw Error('Unexpected field '+tag);
  actual[tag]=node;
 }
 if(Object.keys(job.tags).length!==rows.length||get(button(ws,'添加变量到组：'),'checked')!=='true')throw Error('OPC tag selection incomplete '+rows.length);
 const group=get(single(ws.filter(w=>is(w,'QComboBox')&&onscreen(w)),'tag group'),'currentText');
 if(group!=='变量组_2')throw Error('Unexpected target group');
 return {count:rows.length,group,...invokeButton(button(ws,'确定'),'click')};
}
function allowEmptyImport(){
 const {ws,root}=scope();
 if(cls(root)!=='ItpMessageBox'||!ws.some(w=>is(w,'QLabel')&&onscreen(w)&&get(w,'text').replace(/\s/g,'')==='创建变量会覆盖已有变量，确定要创建变量吗?'))throw Error('No recognized import prompt');
 return invokeButton(button(ws,'确定'),'click');
}
function nameTags(idx){
 const t=table('TagTable');
 const read=col=>modelValue(t.idx(idx,col));
 const tag=read(1).split('@|')[0],node=read(6),type=read(3);
 if(!spec.tags[tag]||!node.endsWith('.'+spec.program+'.'+tag)||type!==(spec.tags[tag]==='Boolean'?'Bool':spec.tags[tag]))throw Error('Unexpected tag row '+idx+' '+tag);
 if(read(1)!==tag){
  editCell('TagTable',idx,1);
  stepScope=null;
  writeCell('TagTable',tag,'line');
 }
 if(read(7)!=='100ms'){
  editCell('TagTable',idx,7);
  stepScope=null;
  writeCell('TagTable','100ms','combo');
 }
 if(read(1)!==tag||read(6)!==node||read(7)!=='100ms')throw Error('Check failed for '+tag);
 return tag;
}
function precision(width,places){
 const parent=editorChild('NumberIOFieldEditor'),{ws}=scope();
 const boxes=ws.filter(w=>is(w,'QSpinBox')&&onscreen(w)&&ancestor(parent,w)).sort((a,b)=>relativeTo(a,parent)[1]-relativeTo(b,parent)[1]);
 if(boxes.length!==2)throw Error('Expected decimal places and width');
 spinValue(boxes[1],width);
 spinValue(boxes[0],places);
 return {places:get(boxes[0],'value'),digits:get(boxes[1],'value')};
}

function stateCell(y,cmd){
 const {view,idx}=table('StatusTable');
 const i=idx(y,1);
 qv('?setCurrentIndex@QAbstractItemView@@QAEXABVQModelIndex@@@Z',view,i);
 if(cmd==='clear')return invokeButton(view,'slot_currentStatusImageClear');
 if(cmd==='add')return invokeButton(view,'slot_insertRow');
 return {table:is(view,'QTableWidget'),rows:table('StatusTable').r};
}
function stateText(txt){
 const v=editorChild('StatusTable'),ed=under(v,'QPlainTextEdit'),s=qstr(txt);
 changed=true;
 try{qv('?setPlainText@QPlainTextEdit@@QAEXABVQString@@@Z',ed,s);}finally{destroy(s);}
 commitView(v,ed);
 return {text:txt};
}
function colorPicker(w,s){
 if(!/^#[0-9a-fA-F]{6}$/.test(s))throw Error('Hex color expected');
 const col=Memory.alloc(24);
 qp('??0QColor@@QAE@PBD@Z',col,cstr(s));
 changed=true;invokeArg(w,'slot_colorChanged','QColor',col);
}
function stateColor(c){
 const v=editorChild('StatusTable'),ed=under(v,'ColorComboBox');
 colorPicker(ed,c);
 if(onscreen(ed))commitView(v,ed);
 return {color:c};
}
function checkUI(parent,type,txt,val){
 const w=editorChild(parent);
 const box=single(scope().ws.filter(b=>ancestor(w,b)&&is(b,type)&&onscreen(b)&&get(b,'text')===txt),'option '+txt);
 if(get(box,'checked')!==String(val)){
  changed=true;
  if(!invoke(box,cstr('click'),1,...noargs))throw Error('Check state unchanged');
 }
 if(get(box,'checked')!==String(val))throw Error('Button did not toggle');
 return txt;
}
function paintShape(stroke,fill){
 const v=editorChild('ShapeAppearanceEditor'),{ws}=scope();
 const boxes=ws.filter(w=>is(w,'ColorComboBox')&&onscreen(w)&&ancestor(v,w)).sort((a,b)=>relativeTo(a,v)[1]-relativeTo(b,v)[1]);
 if(boxes.length!==2)throw Error('Expected two colors');
 colorPicker(boxes[0],stroke);colorPicker(boxes[1],fill);
 const {gi,o}=selectedItem(getScene().scene);
 return {bounds:rectOf(gi),...snap(o,['foregroundColor','backgroundColor','penWidth','x','y'])};
}

function selectedControl() {
 const {o,gi}=selectedItem(getScene().scene);
 const name=label(o);
 if(name!==job.name||cls(o)!==job.kind)throw Error('Control selection mismatch: '+job.name);
 return {name,rect:rectOf(gi),p:snap(o)};
}
function pages(){
 return mainTree().rows.filter(n=>n.path.length===2&&n.path[0]===0&&/^\d{5}:/.test(n.col[0]))
  .map(n=>({number:Number(n.col[0].slice(0,5)),name:n.col[0].slice(6)}));
}
function driverTable(){
 const info=grid('ConnectTable',0,2,[1,2,3]);
 if(info.r!==job.count)throw Error('Unexpected driver(s) in this project');
 return info.rows;
}
function checkEvents(){
 const entries=funRows();
 for(let i=0;i<job.events.length;i++){
  const op=single(entries.filter(e=>e[0].join('.')===String(i)),'event binding');
  const arg=single(entries.filter(e=>e[0].join('.')===i+'.0'),'event parameter');
  if(op[1][1]!==job.events[i][0] || arg[1][2]!==job.events[i][1])throw Error('Event binding mismatch');
 }
 return job.events;
}

// SPC6 reports one local OPC UA link through TCP bit 0. Do not hide stale
// indications using an external tag, which can itself be stale on link loss.
function lossSettings(apply){
 if(apply)checkUI('SetupWidget','QCheckBox','显示断连标志',true);
 const setup=editorChild('SetupWidget');
 for(const [name,expected] of [['显示断连标志','true'],['当连接断开时显示0值','false'],['当连接断开时显示中断前值','false']]){
  const box=single(scope().ws.filter(w=>ancestor(setup,w)&&is(w,'QCheckBox')&&onscreen(w)&&get(w,'text')===name),name);
  if(get(box,'checked')!==expected)throw Error('Check project setting '+name);
 }
 return {showDisconnect:true,holdLast:false,replaceWithZero:false};
}
function systemTags(apply){
 const hints={'$TCPConnectionStatus':['UInt16','LW 10055'],'$TCPErrorCode':['Int32','LW 9244'],'$TCPErrorCount':['Int16','LW 9243']};
 const tree=editorChild('SystemTagsTree');
 const table=grid('TagTable',0,512,[1,2,3,6]);
 if(table.r!==table.rows.length)throw Error('Too many system variables');
 for(const [name,[type,address]] of Object.entries(hints)){
  const rows=table.rows.filter(r=>r[0]===name);
  if(!rows.length&&apply){
   const row=single(treeNodes(tree,400).filter(n=>n.col[0]===name),name);
   changed=true;
   treePick(tree,row,true);
  }else if(rows.length!==1||rows[0][1]!=='<内部变量>'||rows[0][2]!==type||rows[0][3]!==address){
   throw Error('Check system variable '+name);
  }
 }
 return {variables:Object.keys(hints)};
}
function visibility(up){
 const root=editorChild('VisibilityEditor');
 const boxes=scope().ws.filter(w=>ancestor(root,w)&&is(w,'QLongLongSpinBox')&&onscreen(w));
 if(boxes.length!==2||boxes.some(w=>get(under(w,'QLineEdit'),'text')!=='0'))throw Error('Expected visibility range 0..0');
 checkUI('VisibilityEditor','QRadioButton',up?'可见':'隐藏',true);
 return {when:up?'connected':'disconnected'};
}

function pickTrend(){
 const d=editorChild('DlgComboBox'),pos=Memory.alloc(8);
 if(!ancestor(editorChild('TrendTable'),d))throw Error('Not a trend picker');
 const x=+get(d,'width')-9,y=(+get(d,'height'))>>1;
 pos.writeS32(x);pos.add(4).writeS32(y);
 changed=true;mouse(d,pos,5,0,0);mouse(d,pos,2,1);mouse(d,pos,3,0);
 return [x,y];
}
function cyclePopup(){
 const win=popup();if(win.isNull()||cls(win)!=='TrendRealCycleDlg')throw Error('No trend cycle popup');
 const ws=widgets().filter(w=>onscreen(w)&&ancestor(win,w));
 const cmb=single(ws.filter(w=>is(w,'QComboBox')),'trend tag');
 const spin=single(ws.filter(w=>is(w,'QDoubleSpinBox')),'trend pulse');
 return {win,ws,cmb,spin};
}
function setCycle(tag,interval){
 const {ws,win,cmb,spin}=cyclePopup();
 if(!ancestor(myWindow,editorChild('TrendTable'))||!tag.startsWith('标签通讯_301.'))throw Error('Use selected local trend settings');
 setCombo(cmb,tag,true);
 const change=fn(gui,'?setValue@QDoubleSpinBox@@QAEXN@Z','void',['pointer','double']);
 change(spin,interval/10);
 qv('?editingFinished@QAbstractSpinBox@@IAEXXZ',spin);
 const button=single(ws.filter(w=>is(w,'QPushButton')&&label(w)==='primaryButton'&&get(w,'default')==='true'),'trend confirm');
 if(+get(spin,'value')!==interval/10||get(cmb,'currentText')!==tag)throw Error('Trend settings not applied');
 return {tag,interval,...invokeButton(button,'click')};
}
function trendInteger(val){
 const view=editorChild('TrendTable'),spin=under(view,'QSpinBox');
 changed=true;
 qv('?setValue@QSpinBox@@QAEXH@Z',spin,val);
 if(+get(spin,'value')!==val)throw Error('Trend value is out of range');
 commitView(view,spin);
 return {value:val};
}
function trendColor(val){
 const view=editorChild('TrendTable'),box=under(view,'ColorComboBox');
 colorPicker(box,val);
 if(onscreen(box))commitView(view,box);
 return {color:val};
}
function chartFields(parent,k,enabled=true){
 return scope().ws.filter(w=>onscreen(w)&&is(w,k)&&ancestor(parent,w)&&(!enabled||get(w,'enabled')==='true')).map(w=>[w,...relativeTo(w,parent)]).sort((a,b)=>a[1]-b[1]||a[2]-b[2]).map(v=>v[0]);
}
function nonEmptyNumber(w,v){
 setLine(w,String(v));qv('?editingFinished@QLineEdit@@IAEXXZ',w);
 if(+get(w,'text')!==v)throw Error('Axis value rejected');
}
function axisRange(lo,hi,side){
 const parent=editorChild('LRValueAxisEditor');
 const header=chartFields(parent,'QLabel').some(w=>get(w,'text')===side);
 const fields=chartFields(parent,'InoLineEdit');
 if(!header||fields.length<2)throw Error('No static values on '+side);
 if(lo>=Number(get(fields[1],'text'))){
  nonEmptyNumber(fields[1],hi);
  nonEmptyNumber(fields[0],lo);
 }else{
  nonEmptyNumber(fields[0],lo);
  nonEmptyNumber(fields[1],hi);
 }
 return {lo,hi,side};
}
function axisTime(seconds){
 const parent=editorChild('XAxisEditor');
 const labels=chartFields(parent,'QLabel',false).filter(w=>get(w,'text')==='时间间隔(秒)');
 const y=relativeTo(single(labels,'time interval'),parent)[1];
 const spin=single(chartFields(parent,'QSpinBox').filter(w=>Math.abs(relativeTo(w,parent)[1]-y)<5),'time interval');
 spinValue(spin,seconds);
 panelOption('XAxisEditor','居右');

 return {seconds};
}
function axisTicks(intervals){
 const parent=editorChild('AxisEditor'),inc=chartFields(parent,'InoLineEdit'),ticks=chartFields(parent,'QSpinBox');
 if(inc.length<3||ticks.length<3)throw Error('Expected X and two Y axes');
 for(let i=0;i<3;i++){
  nonEmptyNumber(inc[i],intervals[i]);
  spinValue(ticks[i],1);
 }
 return {intervals};
}
function noTrendTable(){
 checkUI('TrendViewEditor','QCheckBox','显示标尺',false);
 checkUI('TrendViewEditor','QCheckBox','显示数值表',false);
 return {table:false};
}
function verifyCurves(curves){
 const data=grid('TrendTable',0,4,[0,6,7,8,9,14]);
 if(curves.length!==data.r)throw Error('Unexpected curve count');
 for(let i=0;i<curves.length;i++){
  const c=curves[i],values=data.rows[i];
  if(values[0]!==c.text||values[1]!=='实时周期触发'||values[2]!=='标签通讯_301.'+c.tag||
    values[3]!== (c.axis==='left'?'左侧Y1轴':'右侧Y2轴')||
    values[4].toLowerCase()!==c.color.toLowerCase()||+values[5]!==0.1)throw Error('Trend series mismatch '+i);
 }
 return data.rows;
}
function removeDefault(){
 const view=editorChild('StatusTable'),choice=under(view,'ImageComboBox');
 changed=true;
 qv('?setCurrentIndex@QComboBox@@QAEXH@Z',choice,-1);
 if(onscreen(choice))commitView(view,choice);
 return grid('StatusTable',0,1,[0,1]).rows;
}
function stateFont(row) {
 const {view,idx}=table('StatusTable'),index=idx(row,3);
 const v=qp('?viewport@QAbstractScrollArea@@QBEPAVQWidget@@XZ',view);
 qv('?setCurrentIndex@QAbstractItemView@@QAEXABVQModelIndex@@@Z',view,index);
 const r=Memory.alloc(16);
 qp('?visualRect@QTableView@@UBE?AVQRect@@ABVQModelIndex@@@Z',view,r,index);
 const pt=Memory.alloc(8);
 pt.writeS32(r.add(8).readS32()-9);
 pt.add(4).writeS32((r.add(4).readS32()+r.add(12).readS32())>>1);
 changed=true;
 mouse(v,pt,5,0,0);mouse(v,pt,2,1);mouse(v,pt,3,0);
 return {row};
}
function plotAppearance(fill,ink,secondary){
 const p=editorChild('TrendAppearanceEditor'),boxes=chartFields(p,'ColorComboBox',false);
 if(boxes.length!==9)throw Error('Expected nine plot colors');
 for(const [idx,value] of [[0,fill],[2,ink],[5,ink],[6,secondary]])colorPicker(boxes[idx],value);
 const {o}=selectedItem(getScene().scene);
 return snap(o,['backgroundView','scaleColor','Y1AxisColor','Y2AxisColor']);
}
function verifyStates(states,word){
 const contents=grid('StatusTable',0,17,[0,1,2,3,5],2);
 if(contents.r!==states.length+Number(word)||contents.rows[0][1])throw Error('Unexpected status table');
 for(let i=0;i<states.length;i++){
  const [value,image,text,font,color]=contents.rows[i+Number(word)],expected=states[i];
  if((word && +value!==i)||image||text!==expected.text||color.toLowerCase()!==expected.color.toLowerCase()
   ||(expected.size&&+font.split(',')[2]!==expected.size)
   ||('bold' in expected && (+font.split(',')[4]>50)!==expected.bold))throw Error('Status row mismatch '+i);
 }
 return states.length;
}
function dispatch(){
 if(job.op==='default-image')return removeDefault();
 if(job.op==='status-font')return stateFont(job.row);
 if(job.op==='plot-appearance')return plotAppearance(job.fill,job.ink,job.secondary);
 if(job.op==='verify-states')return verifyStates(job.states,job.word);
 if(job.op==='axis-range')return axisRange(job.low,job.high,job.side);
 if(job.op==='axis-time')return axisTime(job.seconds);
 if(job.op==='axis-ticks')return axisTicks(job.intervals);
 if(job.op==='plot-only')return noTrendTable();
 if(job.op==='trend-int')return trendInteger(job.value);
 if(job.op==='trend-color')return trendColor(job.color);
 if(job.op==='cycle')return setCycle(job.tag,job.interval);
 if(job.op==='trend-add')return invokeButton(editorChild('TrendTable'),'slot_insertRow');
 if(job.op==='trend-dialog')return pickTrend();
 if(job.op==='verify-curves')return verifyCurves(job.curves);
 if(job.op==='settings-other')return userAction('SetupWidget','其他');
 if(job.op==='loss-settings')return lossSettings(job.apply);
 if(job.op==='system-tags')return systemTags(job.apply);
 if(job.op==='show-check')return checkUI('VisibilityEditor','QCheckBox','启用',true);
 if(job.op==='visibility')return visibility(job.up);
 if(job.op==='model'){
  const title=get(myWindow,'windowTitle');
  if(!title.includes('ITS7100E')||!title.includes('1024x600'))throw Error('Expected ITS7100E 1024x600');
  return {model:'ITS7100E'};
 }
 if(job.op==='state'){
  if(!modal().isNull()||busy())throw Error('Native editor busy or waiting for user input');
  return {project:projectName(),modified:get(myWindow,'windowModified')==='true'};
 }
 if(job.op==='check-events')return checkEvents();
 if(job.op==='pages')return pages();
 if(job.op==='driver-table')return driverTable();
 if(job.op==='selected')return selectedControl();
 if(job.op==='pick')return drag(getScene().w,[...job.at,0,0]);
 if(job.op==='go')return gotoNode(job.text);
 if(job.op==='select')return choose(job.cat);
 if(job.op==='assert-local'){
  const e=localEndpoint();
  if(e.address!=='127.0.0.1'||e.port!==job.port)throw Error('Loopback mismatch');
  return e;
 }
 if(job.op==='paint')return paintShape(job.stroke,job.fill);
 if(job.op==='access-check')return checkUI('EnableObjectEditor','QCheckBox','启用',true);
 if(job.op==='gate-invert')return checkUI('EnableObjectEditor','QRadioButton','启用',true);
 if(job.op==='state-color')return stateColor(job.color);
 if(job.op==='state-text')return stateText(job.text);
 if(job.op==='state-cell')return stateCell(job.y,job.cmd);
 if(job.op==='precision')return precision(job.width,job.places);
 if(job.op==='tag-alias')return nameTags(job.row);
 if(job.op==='import-empty-group')return allowEmptyImport();
 if(job.op==='collect-local')return collectLocalTags();
 if(job.op==='confirm-local')return confirmLocalTags();
 if(job.op==='opc-folder')return goOPC(job.name);
 if(job.op==='browse-opc')return browseTags();
 if(job.op==='choose-opc')return activateConnection();
 if(job.op==='local-opc')return localEndpoint(job.port);
 if(job.op==='add-driver')return addDriverUI(job.driver);
 if(job.op==='connect-tab')return connectTab(job.index);
 if(job.op==='set-font')return applyFont(job.size,job.bold);
 if(job.op==='font-dialog')return userAction('FontEditor','...');
 if(job.op==='pick-model')return clickProduct(job.model);
 if(job.op==='create-now')return finishNew();
 if(job.op==='wait-state')return waitState(job.expect);
 if(job.op==='current')return activeProps();
 if(job.op==='qss')return setStyle(job.value);
 if(job.op==='focus')return focusEvent(editorChild('QSSEditor'),job.enter);
 if(job.op==='option')return panelOption(job.cls,job.option);
 if(job.op==='arg')return editFun(job.path);
 if(job.op==='enter')return writeCell(job.cls||'TagTable',job.value,job.mode);
 if(job.op==='grid')return grid(job.cls||'TagTable',job.start,job.limit,job.cols,job.role);
 if(job.op==='tag-add')return invokeButton(editorChild('ItpCommTableToolTagWidget'),'slot_Add');
 if(job.op==='cell')return editCell(job.cls||'TagTable',...job.at);
 if(job.op==='new-function')return addFunction(job.name,job.dbl);
 if(job.op==='edit')return editCurrent();
 if(job.op==='snapshot')return snapshot();
 if(job.op==='draw')return draw(job.kind,job.rect);
 if(job.op==='fill-new')return prepareNew();

 if(['save','save-as','close-project'].includes(job.op)){
  const {project,root}=scope();
  if(!project||!root.equals(myWindow))throw Error('Expected project and no modal dialog');
  if(job.op!=='save' && get(myWindow,'windowModified')==='true')throw Error('Save changes first');
  return invokeButton(myWindow,{'save':'slot_projectSave','save-as':'slot_projectSaveAs','close-project':'slot_projectClose'}[job.op]);
 }
 if(job.op==='new-dialog'){
  const {root,project}=scope();
  if(!root.equals(myWindow)||project)throw Error('Close current project first');
  return invokeButton(root,'slot_projectNew');
 }
 throw Error('Unknown internal design step');
}
const steps=spec.steps,receipts=[];
const app=fn(core,'?instance@QCoreApplication@@SAPAV1@XZ','pointer',[],'mscdecl')();
if(app.isNull())throw Error('Editor is not ready');
const guiThread=qp('?thread@QObject@@QBEPAVQThread@@XZ',app);
const receiver=allocateEvent(128);
qp('??0QObject@@QAE@PAV0@@Z',receiver,nil);
qv('?moveToThread@QObject@@QAEXPAVQThread@@@Z',receiver,guiThread);
if(!qp('?thread@QObject@@QBEPAVQThread@@XZ',receiver).equals(guiThread))throw Error('GUI dispatch unavailable');
let job,marker=nil,hook=null,done=false;
function complete(payload){
 if(done)return;
 done=true;
 if(hook)hook.detach();
 qv('?deleteLater@QObject@@QAEXXZ',receiver);
 send(payload);
}
function next(){
 if(done)return;
 try{
  marker=allocateEvent(64);
  qp('??0QEvent@@QAE@W4Type@0@@Z',marker,1092);
  postEvent(receiver,marker);
 }catch(e){complete({error:String(e.stack||e),changed});}
}
function inGui(){
 const i=receipts.length;
 stepScope=null;
 job={...steps[i],workspace:spec.workspace};
 try{
  if(!myWindow)myWindow=single(widgets().filter(w=>is(w,'MainWindow')),'main window');
  if(spec.expected!==undefined && projectName().toLowerCase()!==spec.expected.toLowerCase())throw Error('Active project changed');
  if(job.op!=='wait-state'&&busy())throw Error('Editor is busy');
  if(!waitStart&&i%10===0)send({progress:i,op:job.op});
  if(spec.page&&job.op!=='go'&&modal().isNull())getScene();
  const value=dispatch();
  if(value&&value.pending){setTimeout(next,175);return;}
  waitStart=0;
  receipts.push(value);
  if(receipts.length>=steps.length)return complete({value:receipts,changed});
  setTimeout(next,job.delay||18);
 }catch(e){complete({error:'Step '+(i+1)+' '+job.op+' '+String(e.message||e),changed});}
}
hook=Interceptor.attach(core.getExportByName('?event@QObject@@UAE_NPAVQEvent@@@Z'),{onEnter(args){
 if(done||!this.context.ecx.equals(receiver)||!args[0].equals(marker))return;
 marker=nil;
 inGui();
}});
next();
