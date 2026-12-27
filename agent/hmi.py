"""Dispatch local InoTouchPad commands to the bundled Python modules."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


COMMANDS = {
    'industrial': ('industrial.py', [], 'Alarm, history and recipe records / 报警、历史与配方记录'),
    'simulator': ('simulator.py', [], 'Inspect and operate the session simulator / 检查与操作本会话模拟器'),
    'inspect': ('reader.py', [], 'Inventory a project and runtime resources / 盘点工程与运行资源'),
    'runtime': ('reader.py', [], 'Alias for inspect / inspect 的别名'),
    'project': ('project.py', [], 'Read or edit a compatible SQLite copy / 读写兼容的 SQLite 副本'),
    'design': ('design.py', [], 'Submit a native design job / 提交原厂编辑器组态请求'),
    'editor': ('native_editor.py', [], 'Manage editor sessions and requests / 管理编辑器会话与回执'),
    'compile': ('native_editor.py', ['submit', '--request-action', 'compile'],
                'Queue a native build and return its ID / 提交原厂编译并返回请求编号'),
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description='InoTouchPad MCP · Local tools / 本地工具',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='\n'.join(f'  {name:11} {item[2]}' for name, item in COMMANDS.items()) +
               '\n\nUsage / 用法   hmi.py <command> --help\n'
               'Check the original request ID before retrying. / 重试前先查原请求状态。')
    parser.add_argument('command', choices=list(COMMANDS), metavar='command')
    if not argv or argv[0] not in COMMANDS:
        parser.parse_args(argv)
        return 0
    module, prefix, _ = COMMANDS[argv[0]]
    path = Path(__file__).with_name(module)
    return subprocess.run([sys.executable, '-X', 'utf8', str(path), *prefix, *argv[1:]]).returncode


if __name__ == '__main__':
    raise SystemExit(main())
