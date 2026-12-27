from pathlib import Path
import re
import subprocess


def test_native_compile_progress_does_not_allow_interactive_dialogs():
    source = (Path(__file__).parents[1] / 'native_editor.py').read_text(encoding='utf8')
    function = re.search(r'function isCompileProgress\([^\n]+\)\{.*?\n\}', source, re.S).group()
    probe = function + r'''
const assert = require('node:assert/strict');
const progress = {compiling:true,opening:false,modalInfo:{class:'ModalWidget',title:'',controls:[]}};
assert.equal(isCompileProgress(progress,'compile',true),true);
for (const change of [
 {compiling:false}, {opening:true},
 {modalInfo:{class:'QMessageBox',title:'',controls:[]}},
 {modalInfo:{class:'ModalWidget',title:'Confirm',controls:[]}},
 {modalInfo:{class:'ModalWidget',title:'',controls:[{text:'OK'}]}}
]) assert.equal(!!isCompileProgress({...progress,...change},'compile',true),false);
assert.equal(isCompileProgress(progress,'open',true),false);
assert.equal(isCompileProgress(progress,'compile',false),false);
'''
    subprocess.run(['node', '-e', probe], check=True, capture_output=True, text=True)


def test_online_compile_uses_typed_boolean_arguments_in_native_order():
    source = (Path(__file__).parents[1] / 'native_editor.py').read_text(encoding='utf8')
    function = re.search(r'function queue\([^\n]+\)\{.*?\n\}', source, re.S).group()
    probe = r'''
const assert=require('node:assert/strict');
let allowQueue=true;const deadline=Date.now()+10000,keep=[],window='native-window',events=[];
const Memory={alloc:()=>({value:null,writeU8(value){this.value=value;}}),allocUtf8String:x=>x};
const ptr=()=>0;
let invoked;
const invoke=(...args)=>{invoked=args;return true;};
const send=x=>events.push(x);
''' + function + r'''
queue('slot_compiler',[true,false]);
assert.deepEqual(invoked.slice(0,3),['native-window','slot_compiler',2]);
assert.equal(invoked[3].value,1);assert.equal(invoked[4],'bool');
assert.equal(invoked[5].value,0);assert.equal(invoked[6],'bool');
assert.deepEqual(events[0].boolean_arguments,[true,false]);
queue('slot_compiler');
assert.equal(invoked.slice(3).every(x=>x===0),true);
assert.throws(()=>queue('slot_compiler',[true,1]),/compiler boolean arguments/);
'''
    subprocess.run(['node', '-e', probe], check=True, capture_output=True, text=True)
