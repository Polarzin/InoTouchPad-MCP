import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createContext, Script, runInContext } from 'node:vm';

async function adapter() {
  const source = await readFile(new URL('../agent/native_design.js', import.meta.url), 'utf8');
  const nil = { isNull: () => true };
  const calls = [];
  const context = createContext({
    spec: { steps: [] },
    ptr: () => nil,
    Process: {
      arch: 'ia32',
      getModuleByName: dll => ({ getExportByName: symbol => [dll, symbol] }),
    },
    NativeFunction: function ([dll, symbol], result, args, abi) {
      return () => {
        calls.push([dll, symbol.split('@')[0], result, args.length, abi]);
        return nil;
      };
    },
  });

  // Stop before event dispatch. The initialized bindings stay in this VM.
  const script = new Script(source, { filename: 'native_design.js' });
  assert.throws(() => script.runInContext(context), { message: 'Editor is not ready' });
  return {context, calls};
}

test('native trend cycle checks the active popup before changing a setting', async () => {
  const {context, calls} = await adapter();
  assert.throws(() => runInContext("setCycle('标签通讯_301.Speed', 1)", context),
                { message: 'No trend cycle popup' });
  assert.deepEqual(calls, [
    ['QtCore4.dll', '?instance', 'pointer', 0, 'mscdecl'],
    ['QtGui4.dll', '?activePopupWidget', 'pointer', 0, 'mscdecl'],
  ]);
});

test('page operations check the actual screen before a read, draw or edit', async () => {
  const {context} = await adapter();
  runInContext(`
    spec.page = {number: 2, name: '画面_2'};
    var actual = {screenId: '2', objectName: '画面_2'};
    scope = () => ({root: {equals: () => true}, ws: [], project: 'Test'});
    screenViews = () => [{scene: actual}];
    cls = () => 'ScreenScene';
    get = (obj, key) => obj[key];
  `, context);
  const run = code => runInContext(code, context);
  assert.equal(run("getScene().scene.screenId"), '2');
  for (const wrong of [
    "{screenId:'1',objectName:'画面_2'}", "{screenId:'2',objectName:'画面_1'}", "{}",
  ]) {
    run('actual = ' + wrong);
    for (const op of ["snapshot()", "draw('文本', [1,2,3,4])", "editCurrent()"]) {
      assert.throws(() => run(op), {message:'Active screen does not match target page'});
      assert.equal(run('changed'), false);
    }
  }
  run("actual = {screenId:'2', objectName:'画面_2'}; delete spec.page");
  assert.throws(() => run("snapshot()"), {message:'Missing target page'});
  run("screenViews = () => [{scene:actual},{scene:actual}]");
  assert.throws(() => run("editCurrent()"), /active view: 2 matches/);
  assert.equal(run("changed"), false);
});
