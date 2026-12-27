"""Relocated service defaults must not depend on a surrounding business repo."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parents[1]))
import native_editor


def test_explicit_workspace_owns_default_ipc(tmp_path):
    workspace = tmp_path / 'isolated'
    with patch.object(sys, 'argv', ['native_editor.py', 'start-service', '--workspace', str(workspace)]), \
            patch.object(native_editor, 'start_service', return_value={}) as start:
        native_editor.main()
    args = start.call_args.args[0]
    assert args.workspace == workspace
    assert args.ipc_dir == workspace / 'editor_service/ipc'
    assert args.frida_path is None


def test_default_workspace_follows_invoking_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with patch.object(sys, 'argv', ['native_editor.py', 'start-service']), \
            patch.object(native_editor, 'start_service', return_value={}) as start:
        native_editor.main()
    args = start.call_args.args[0]
    assert args.workspace == tmp_path / 'var/hmi_agent'
    assert args.ipc_dir.is_relative_to(tmp_path)
