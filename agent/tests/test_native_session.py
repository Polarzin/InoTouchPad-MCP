"""IPC completion and owned-session lifecycle, without starting vendor processes."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0,str(Path(__file__).parents[1]))
import native_editor as editor
import simulator
from test_simulator_read_deadline import FakeFrida


def idle(**changes):
    return {'events':[dict(event='progress',opening=False,compiling=False,modal='0x0',
                           modified=False,window_handle='0x123',**changes)],'native_operation':'not_requested'}


def test_atomic_json_waits_for_windows_reader_to_release_target(tmp_path, monkeypatch):
    path = tmp_path / 'status.json'
    path.write_text('{"state":"working"}', encoding='utf8')
    replace = Path.replace
    targets = []

    def briefly_locked(source, target):
        targets.append(target)
        if len(targets) == 1:
            assert json.loads(target.read_text(encoding='utf8')) == {'state': 'working'}
            error = PermissionError('Access is denied')
            error.winerror = 5
            raise error
        return replace(source, target)

    monkeypatch.setattr(Path, 'replace', briefly_locked)
    editor.atomic_json(path, {'state': 'ready'})

    assert targets == [path, path]
    assert json.loads(path.read_text(encoding='utf8')) == {'state': 'ready'}


def test_wait_timeout_keeps_request_and_can_read_its_later_completion(tmp_path):
    ticket=editor.submit_request(tmp_path,{'action':'compile'})
    timed=editor.wait_request(tmp_path,ticket['request_id'],0)
    assert timed['state']=='queued' and timed['wait_timed_out'] and not timed['terminal']
    payload={'action':'compile','native_operation':'finished','compile_result':{'finished':True,'errors':0,'warnings':2}}
    editor.atomic_json(Path(ticket['response']),payload)
    completed=editor.wait_request(tmp_path,ticket['request_id'],0)
    assert completed['state']=='succeeded' and completed['terminal']
    assert completed['result']==payload and completed['request_id']==ticket['request_id']
    assert len(list(tmp_path.glob('*.request.json')))==1


@pytest.mark.parametrize('payload,state',[
    ({'error':'missing object'},'failed'),
    ({'native_operation':'unknown','native_write':{'stage':'result'}},'unknown'),
    ({'native_operation':'finished','compile_result':{'finished':True,'errors':2}},'failed'),
    ({'events':[{'type':'error','description':'unsupported target'}]},'failed'),
])
def test_get_preserves_failed_unknown_and_compile_error_results(tmp_path,payload,state):
    editor.atomic_json(tmp_path/'abc.response.json',payload)
    result=editor.request_result(tmp_path,'abc')
    assert result['state']==state and result['terminal'] and result['result']==payload


@pytest.mark.parametrize(('summary_errors', 'expected_errors'), [(None, 2), (0, 2), (1, 1)])
def test_completed_compile_counts_native_errors_without_rewriting_receipt(tmp_path, summary_errors, expected_errors):
    compiled = {'target': 'win32', 'finished': True}
    if summary_errors is not None:
        compiled['errors'] = summary_errors
    events = [
        {'event': 'diagnostic', 'kind': 2, 'text': 'DataView 未定义'},
        {'event': 'diagnostic', 'kind': 2, 'text': '引用无效的参数'},
        {'event': 'diagnostic', 'kind': 3, 'text': '精益数字化系统未启用，跳过编译'},
        {'event': 'build_finish'},
    ]
    response = tmp_path / 'abc.response.json'
    editor.atomic_json(response, {'action': 'compile', 'native_operation': 'finished',
                                  'events': events, 'compile_result': compiled})
    before = response.read_bytes()

    result = editor.request_result(tmp_path, 'abc')

    assert result['state'] == 'failed' and result['terminal']
    assert result['result']['compile_result']['errors'] == expected_errors
    assert result['result']['compile_result']['diagnostic_error_count'] == 2
    assert response.read_bytes() == before


def test_accepted_request_without_its_service_is_unknown(tmp_path):
    editor.atomic_json(tmp_path/'abc.request.accepted',{'action':'simulator-click'})
    editor.atomic_json(tmp_path/'status.json',{'helper_identity':{'pid':123}})
    with patch.object(editor,'same_process',return_value=False):
        result=editor.request_result(tmp_path,'abc')
    assert result['state']=='unknown' and result['terminal']
    assert not list(tmp_path.glob('*.request.json'))
    with pytest.raises(ValueError,match='Invalid request ID'):
        editor.request_result(tmp_path,'../outside')


class Child:
    def __init__(self,exit_after_polls=0):
        self.terminated=False;self.polls=0;self.exit_after_polls=exit_after_polls
    def poll(self):
        if not self.terminated:return None
        self.polls+=1
        return 0 if self.polls>self.exit_after_polls else None
    def terminate(self):self.terminated=True


def test_stop_waits_for_exit_and_retains_unfinished_children():
    child=Child(exit_after_polls=2);owned={7:child}
    stopped=editor.stop_simulators(owned,1)
    assert stopped['stopped_owned_pids']==[7] and owned=={}
    remaining=Child(exit_after_polls=100);owned={8:remaining}
    result=editor.stop_simulators(owned,0)
    assert result['remaining_owned_pids']==[8] and owned=={8:remaining}
    assert result['native_operation']=='unknown'


@pytest.mark.parametrize('snapshot,state',[
    ({'opening':True},'busy'),({'compiling':True},'busy'),
    ({'modal':'0x55'},'modal'),({'modified':True},'unsaved'),
])
def test_close_preserves_busy_modal_or_unsaved_editor(tmp_path,snapshot,state):
    observed=idle();observed['events'][0].update(snapshot)
    args=SimpleNamespace(workspace=tmp_path,pid=42,owns_editor=True)
    with patch.object(editor,'execute',return_value=observed), \
         patch.object(editor,'stop_simulators') as stop,patch.object(editor,'post_window_close') as close:
        result=editor.close_owned_session(None,args,{},1)
    assert result['state']==state and not result.get('session_closed')
    stop.assert_not_called();close.assert_not_called()


def test_close_attached_editor_stops_children_and_retains_editor(tmp_path):
    args=SimpleNamespace(workspace=tmp_path,pid=42,owns_editor=False)
    child=Child();owned={7:child}
    with patch.object(editor,'execute',return_value=idle()),patch.object(editor,'post_window_close') as close:
        result=editor.close_owned_session(None,args,owned,1)
    assert result['session_closed'] and result['editor_retained'] and child.terminated
    assert result['stopped_owned_pids']==[7] and owned=={}
    close.assert_not_called()


def test_close_owned_editor_uses_native_close_and_confirms_exit(tmp_path):
    args=SimpleNamespace(workspace=tmp_path,pid=42,owns_editor=True)
    with patch.object(editor,'execute',return_value=idle()), \
         patch.object(editor,'process_identity',return_value={'pid':42}), \
         patch.object(editor,'same_process',return_value=False),patch.object(editor,'post_window_close') as close:
        result=editor.close_owned_session(None,args,{},1)
    close.assert_called_once_with('0x123',42)
    assert result['session_closed'] and result['editor_closed'] and not result['editor_retained']


def test_check_missing_installation_returns_diagnostic_data(tmp_path):
    with patch.dict(sys.modules,frida=None):result=editor.environment_check(tmp_path)
    assert not result['ready']
    assert result['checks']['python']['available']
    assert not result['checks']['frida']['available']
    assert result['checks']['editor']['reason']=='Editor is missing'
    assert set(result['checks']) == {'python', 'frida', 'editor'}


def test_direct_report_cannot_overwrite_project_before_attach(tmp_path, monkeypatch, capsys):
    source = tmp_path / "synthetic.hmiproj"
    source.write_bytes(b"fixture")
    monkeypatch.setattr(sys, "argv", ["native_editor.py", "inspect", "--pid", "1", "--report", str(source)])
    with pytest.raises(SystemExit) as error:
        editor.main()
    assert error.value.code == 2
    assert "Report must use a new path" in capsys.readouterr().err
    assert source.read_bytes() == b"fixture"


def test_check_without_install_dir_gives_actionable_message():
    result = editor.environment_check(None)
    assert not result['ready']
    assert 'HMI_INSTALL_DIR' in result['checks']['editor']['reason']


def test_write_timeout_is_unknown_without_replay():
    frida=FakeFrida(blocked='result',require_token=False)
    with patch.dict(sys.modules,frida=frida),patch.object(simulator,'WRITE_RESULT_BUDGET_S',.01):
        with pytest.raises(simulator.NativeWriteUncertain) as raised:
            simulator.execute(42,{'action':'simulator-click','object_name':'Start'})
    assert raised.value.native_operation=='unknown'
    assert raised.value.native_write['stage']=='result'
    assert frida.calls==['attach','create_script','load','detach']


def test_write_timeout_keeps_service_unknown_and_blocks_the_next_write(tmp_path):
    class Done(BaseException):pass
    args=SimpleNamespace(ipc_dir=tmp_path,workspace=tmp_path,pid=123)
    editor.atomic_json(tmp_path/'001.request.json',{'action':'simulator-click'})
    editor.atomic_json(tmp_path/'002.request.json',{'action':'simulator-click'})
    calls=[]
    def handler(session,args,request,event_path,simulators):
        calls.append(request['action'])
        raise simulator.NativeWriteUncertain({'stage':'result'},'deadline')
    handler.__globals__['REQUEST_ACTIONS']=editor.REQUEST_ACTIONS
    handler.__globals__['RECOVERY_ACTIONS']=editor.RECOVERY_ACTIONS
    original=editor.atomic_json
    def write(path,value):
        original(path,value)
        if path.name=='status.json' and (tmp_path/'002.response.json').exists():raise Done()
    with patch.object(editor,'current_handler',return_value=handler),patch.object(editor,'atomic_json',side_effect=write):
        with pytest.raises(Done):editor.serve(None,args)
    assert calls==['simulator-click']
    first=json.loads((tmp_path/'001.response.json').read_text())
    second=json.loads((tmp_path/'002.response.json').read_text())
    status=json.loads((tmp_path/'status.json').read_text())
    assert first['native_operation']=='unknown' and first['native_write']['stage']=='result'
    assert 'unknown completion' in second['error']
    assert status['state']=='needs_attention'


def test_process_identity_accepts_legacy_integer_and_preserves_full_filetime():
    actual={'pid':42,'executable':'C:/editor.exe','created':'134385514960612067'}
    with patch.object(editor,'process_identity',return_value=actual):
        assert editor.same_process(dict(actual,created=134385514960612067))
        assert editor.same_process(actual)
        assert not editor.same_process(dict(actual,created='134385514960612060'))


def test_editor_loss_is_unknown_even_while_helper_still_lives(tmp_path):
    editor.atomic_json(tmp_path/'abc.request.accepted',{'action':'cancel-modal'})
    editor.atomic_json(tmp_path/'status.json',{'helper_identity':{'pid':1},'editor_identity':{'pid':2}})
    with patch.object(editor,'same_process',side_effect=lambda identity:identity['pid']==1):
        result=editor.request_result(tmp_path,'abc')
    assert result['state']=='unknown' and result['editor_exited']


@pytest.mark.parametrize('action', ['session-close', 'save-close'])
def test_owned_close_waits_for_final_receipt_after_editor_exit(tmp_path, action):
    editor.atomic_json(tmp_path/'abc.request.accepted', {'action':action})
    editor.atomic_json(tmp_path/'status.json', {
        'state':'working', 'request':'abc', 'request_action':action, 'editor_owned':True,
        'editor_identity':{'pid':2}, 'helper_identity':{'pid':1}})
    with patch.object(editor, 'same_process', side_effect=lambda identity:identity['pid']==1):
        pending=editor.wait_request(tmp_path, 'abc', 0)
        assert pending['editor_exited'] and pending['state']=='running'
        assert pending['wait_timed_out'] and not pending['terminal']
        payload={'action':action, 'session_closed':True, 'editor_closed':True}
        if action=='save-close':
            payload.update(native_operation='unknown', save_observed=False)
        editor.atomic_json(tmp_path/'abc.response.json', payload)
        final=editor.wait_request(tmp_path, 'abc', 0)
    assert final['state']==('unknown' if action=='save-close' else 'succeeded')
    assert final['terminal'] and final['result']==payload
    assert not list(tmp_path.glob('*.request.json'))


@pytest.mark.parametrize('changes', [
    {'request':'another'}, {'editor_owned':False}, {'request_action':'compile'},
    {'helper_identity':{'pid':3}}, {'helper_identity':None}, {'state':'closed'},
])
def test_unexpected_exit_during_close_stays_unknown(tmp_path, changes):
    status={'state':'working', 'request':'abc', 'request_action':'session-close', 'editor_owned':True,
            'editor_identity':{'pid':2}, 'helper_identity':{'pid':1}, **changes}
    editor.atomic_json(tmp_path/'status.json', status)
    editor.atomic_json(tmp_path/'abc.request.accepted', {'action':status['request_action']})
    with patch.object(editor, 'same_process', side_effect=lambda identity:identity['pid']==1):
        result=editor.wait_request(tmp_path, 'abc', 0)
    assert result['terminal'] and result['state']=='unknown'


def test_response_published_while_checking_helper_exit_wins(tmp_path):
    editor.atomic_json(tmp_path/'status.json', {'helper_identity':{'pid':1}})
    editor.atomic_json(tmp_path/'abc.request.accepted', {'action':'session-close'})
    def exited(identity):
        editor.atomic_json(tmp_path/'abc.response.json', {'session_closed':True})
        return False
    with patch.object(editor, 'same_process', side_effect=exited):
        result=editor.wait_request(tmp_path, 'abc', 0)
    assert result['terminal'] and result['state']=='succeeded'


def test_close_after_editor_loss_releases_owned_children_without_native_call(tmp_path):
    editor.atomic_json(tmp_path/'launch-report.json',{'editor_identity':{'pid':42}})
    args=SimpleNamespace(workspace=tmp_path,ipc_dir=tmp_path,pid=42,owns_editor=True)
    child=Child();children={7:child}
    with patch.object(editor,'same_process',return_value=False),patch.object(editor,'execute') as execute:
        result=editor.close_owned_session(None,args,children,1)
    assert result['session_closed'] and result['editor_already_exited'] and child.terminated
    execute.assert_not_called()


def test_native_save_prompt_is_unsaved_even_when_qt_modified_is_false(tmp_path):
    observation=idle()
    observation['events'][0].update(modal='0x123',modalInfo={'class':'ItpMessageBox',
        'controls':[{'text':'是否要保存更改内容到当前工程？'}]})
    args=SimpleNamespace(workspace=tmp_path,pid=42,owns_editor=True)
    with patch.object(editor,'execute',return_value=observation),patch.object(editor,'stop_simulators') as stop:
        result=editor.close_owned_session(None,args,{},1)
    assert result['state']=='unsaved'
    stop.assert_not_called()


def test_save_close_cannot_close_an_attached_editor(tmp_path):
    args=SimpleNamespace(workspace=tmp_path,pid=42,owns_editor=False)
    with patch.object(editor,'execute') as execute,pytest.raises(ValueError,match='attached editor is retained'):
        editor.save_and_close(None,args,{},None,{},tmp_path/'project.hmiproj',1)
    execute.assert_not_called()


def test_original_request_remains_unknown_when_editor_exits_mid_action():
    class Session:
        def on(self,name,callback):self.detached=callback
        def off(self,name,callback):assert callback==self.detached
        def create_script(self,source):
            session=self
            class Script:
                def on(self,name,callback):self.callback=callback
                def load(self):
                    self.callback({'payload':{'event':'queued','method':'click','accepted':True}},None)
                    session.detached('process-terminated')
                def unload(self):raise RuntimeError('script is destroyed')
            return Script()
    result=editor.execute(Session(),'cancel-modal',Path('project.hmiproj'),1,expected_modal='0x123')
    assert result['wait_completed'] and result['native_operation']=='unknown'
    assert any(event.get('event')=='editor_exited' for event in result['events'])


def test_new_session_finishes_old_requests_without_replay_or_rewriting_results(tmp_path):
    class Idle(BaseException):pass
    args=SimpleNamespace(ipc_dir=tmp_path,workspace=tmp_path,pid=123,session_id='new-session')
    editor.atomic_json(tmp_path/'status.json',{'state':'closed','session_id':'old-session'})
    editor.atomic_json(tmp_path/'queued.request.json',{'action':'simulator-click'})
    editor.atomic_json(tmp_path/'accepted.request.accepted',{'action':'simulator-input'})
    editor.atomic_json(tmp_path/'done.request.json',{'action':'compile'})
    saved=b'{"native_operation":"finished", "action":"compile", "original":true}\n'
    (tmp_path/'done.response.json').write_bytes(saved)
    assert editor.request_result(tmp_path,'queued')['state']=='failed'
    with patch.object(editor,'execute',return_value=idle()), \
         patch.object(editor,'current_handler') as handler,patch.object(editor.time,'sleep',side_effect=Idle):
        with pytest.raises(Idle):editor.serve(None,args)
    handler.assert_not_called()
    assert not list(tmp_path.glob('*.request.json'))
    assert (tmp_path/'queued.request.cancelled').exists()
    assert (tmp_path/'done.request.cancelled').exists()
    queued=editor.request_result(tmp_path,'queued')
    accepted=editor.request_result(tmp_path,'accepted')
    assert queued['state']=='failed' and queued['result']['native_operation']=='not_started'
    assert accepted['state']=='unknown' and accepted['terminal']
    assert queued['result']['session_id']==accepted['result']['session_id']=='old-session'
    assert (tmp_path/'done.response.json').read_bytes()==saved
    assert editor.request_result(tmp_path,'done')['state']=='succeeded'


def test_same_session_reload_keeps_its_queued_work(tmp_path):
    class Done(BaseException):pass
    args=SimpleNamespace(ipc_dir=tmp_path,workspace=tmp_path,pid=123,session_id='same-session')
    editor.atomic_json(tmp_path/'status.json',{'state':'reloading','session_id':'same-session'})
    editor.atomic_json(tmp_path/'queued.request.json',{'action':'inspect'})
    calls=[]
    def handler(session,args,request,event_path,simulators):
        calls.append(request['action'])
        return {'action':request['action'],'native_operation':'not_requested'}
    handler.__globals__['REQUEST_ACTIONS']=editor.REQUEST_ACTIONS
    handler.__globals__['RECOVERY_ACTIONS']=editor.RECOVERY_ACTIONS
    original=editor.atomic_json
    def write(path,value):
        original(path,value)
        if path.name=='status.json' and (tmp_path/'queued.response.json').exists():raise Done()
    with patch.object(editor,'execute',return_value=idle()), \
         patch.object(editor,'current_handler',return_value=handler),patch.object(editor,'atomic_json',side_effect=write):
        with pytest.raises(Done):editor.serve(None,args)
    assert calls==['inspect']
    assert not (tmp_path/'queued.request.cancelled').exists()
    assert editor.request_result(tmp_path,'queued')['state']=='succeeded'


def test_compile_request_passes_target_to_native_executor(tmp_path):
    project=tmp_path/'demo.hmiproj';project.write_bytes(b'synthetic')
    args=SimpleNamespace(workspace=tmp_path)
    result={'action':'compile','native_operation':'finished','compile_target':'win32'}
    with patch.object(editor,'execute',side_effect=[idle(),result]) as execute:
        assert editor.handle_request(None,args,{'action':'compile','project':str(project),'compile_target':'win32'},None,{})==result
    assert execute.call_args.args[-1]=='win32'


def test_cli_compile_target_survives_ipc_submission(tmp_path):
    with patch.object(sys,'argv',['native_editor.py','submit','--request-action','compile',
                                  '--compile-target','win32','--ipc-dir',str(tmp_path)]), \
         patch.object(editor,'submit_request',return_value={}) as submit:
        editor.main()
    assert submit.call_args.args[1]['compile_target']=='win32'
