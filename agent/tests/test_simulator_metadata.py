"""Exercise metadata selection without attaching to a native application."""
import ast
from pathlib import Path
import subprocess


def test_targeted_actions_skip_unrelated_metadata_and_preserve_read_inspect():
    source = Path(__file__).parents[1] / "simulator.py"
    module = ast.parse(source.read_text(encoding="utf-8-sig"))
    script = next(ast.literal_eval(node.value) for node in module.body
                  if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == "SCRIPT"
                          for target in node.targets))
    helper = script[script.index("function describe("):script.index("const list=Memory.alloc(4)")]
    test = r"""
const assert = require('node:assert/strict');
const calls = [];
let REQUEST = {action: 'simulator-click', object_name: 'Target'};
function get(w, name) {calls.push([w.objectName, name]); return w[name];}
function cls(w) {calls.push([w.objectName, 'class']); return w.class||'Button';}
function metadata(w, readProperties) {
    calls.push([w.objectName, 'metadata', readProperties]);
    return {methods: ['pressed()', 'released()', 'clicked()'],
        properties: readProperties ? {editMode: '1'} : {}};
}
""" + helper + r"""
const target = {objectName:'Target',visible:'true',enabled:'true',text:'actual',value:'7',windowTitle:'Window'};
const other = {...target,objectName:'Other'};
for (const action of ['simulator-click','simulator-press','simulator-release']) {
    REQUEST.action=action;calls.length=0;
    for(let i=0;i<60;i++)describe({...other,objectName:'Other'+i},true);
    const actual=describe(target,true);
    assert.equal(calls.filter(c=>c[1]==='metadata').length,1);
    assert.equal(calls.filter(c=>c[1]==='class').length,1);
    assert.deepEqual(calls.filter(c=>c[1]==='metadata')[0],['Target','metadata',false]);
    assert.equal(actual.enabled,'true');
    assert.deepEqual(actual.methods,['pressed()','released()','clicked()']);
    assert.equal('text' in actual,false);
}
REQUEST.action='simulator-read';calls.length=0;
assert.equal(describe(target,true).properties.editMode,'1');
assert.equal(describe(target,false).title,'Window');
assert.equal(describe(target,true).text,'actual');
assert.equal(describe(target,true).value,'7');
assert.deepEqual(describe(other,true),{name:'Other',visible:'true'});
REQUEST.action='simulator-input';
assert.equal(describe(target,true).properties.editMode,'1');
REQUEST.action='simulator-inspect';calls.length=0;
assert.equal(describe(other,true).text,'actual');
assert.equal(describe(other,false).title,'Window');
assert.equal(calls.filter(c=>c[1]==='metadata')[0][2],true);
REQUEST.action='simulator-click';calls.length=0;
assert.deepEqual(describe({...target,visible:'false'},true),{name:'Target',visible:'false'});
assert.equal(calls.some(c=>c[1]==='metadata'),false);
const recipe={...target,class:'RecipeView'};
REQUEST.action='simulator-read';calls.length=0;
assert.equal(describe(recipe,false).class,'RecipeView');
assert.deepEqual(calls.filter(c=>c[1]==='metadata'),[['Target','metadata',true]]);
for(const action of ['simulator-inspect','simulator-click','simulator-input']) {
    REQUEST.action=action;calls.length=0;
    assert.equal('properties' in describe(recipe,false),false);
    assert.equal(calls.some(c=>c[1]==='metadata'),false);
}
REQUEST.action='simulator-read';calls.length=0;
describe({...recipe,objectName:'Other'},false);
describe({...recipe,visible:'false'},false);
describe({...recipe,class:'QTableWidget'},false);
assert.equal(calls.some(c=>c[1]==='metadata'),false);
"""
    result = subprocess.run(["node", "-e", test], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_native_buttonitem_dispatch_preserves_visibility_and_signal_checks():
    source = Path(__file__).parents[1] / "simulator.py"
    module = ast.parse(source.read_text(encoding="utf-8-sig"))
    script = next(ast.literal_eval(node.value) for node in module.body
                  if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == "SCRIPT"
                          for target in node.targets))
    dispatch = script[script.index("if(REQUEST.action==='simulator-inspect'){"):]
    import json
    test = r"""
const assert=require('node:assert/strict');
const dispatch=new Function('REQUEST','widgets','graphics','fn','core','Memory','ptr','send','setTimeout',BODY);
const ack={name:'Ack',class:'ButtonItem',visible:'true',enabled:'true',gi:1,w:'target',
 methods:['clicked()','pressed()','released()','toggled(bool)']};
function run(items,action='simulator-click') {
 const calls=[],messages=[];
 dispatch({action,object_name:'Ack'},[],items,()=>((target,method)=>{calls.push(method);return true;}),{},
  {allocUtf8String:x=>x},()=>0,x=>messages.push(x),callback=>callback());
 return {calls,messages};
}
assert.deepEqual(run([{...ack,visible:'false'},ack]).calls,['pressed','released','clicked']);
assert.deepEqual(run([ack],'simulator-press').calls,['pressed']);
assert.deepEqual(run([ack],'simulator-release').calls,['released']);
assert.deepEqual(run([{...ack,class:'Button'}]).calls,['pressed','released','clicked']);
assert.throws(()=>run([ack,{...ack,w:'other'}]),/Expected one exact objectName/);
assert.throws(()=>run([{...ack,visible:'false'}]),/Expected one exact objectName/);
assert.throws(()=>run([{...ack,enabled:'false'}]),/visible and enabled/);
assert.throws(()=>run([{...ack,methods:['clicked()']}]),/Missing native signal/);
assert.throws(()=>run([{...ack,class:'OtherItem'}]),/Unsupported graphics action/);
assert.throws(()=>run([ack],'simulator-input'),/supports click\/press\/release/);
assert.deepEqual(run([ack]).messages.at(-1),{queued_native_signals:['pressed','released','clicked'],object_name:'Ack'});
""".replace('BODY', json.dumps(dispatch))
    result = subprocess.run(["node", "-e", test], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
