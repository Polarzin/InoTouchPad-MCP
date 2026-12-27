import { execFile } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';

const directory = path.dirname(fileURLToPath(import.meta.url));
const runtimePath = path.join(directory, 'runtime.local.json');
const bundledCli = path.join(directory, 'agent', 'hmi.py');
const commands = new Set(['--help', 'inspect', 'runtime', 'project', 'industrial', 'editor', 'design', 'compile', 'simulator']);
const run = promisify(execFile);

async function loadRuntime() {
  let python = process.env.HMI_PYTHON;
  if (!python) {
    let config = {};
    try {
      config = JSON.parse((await readFile(runtimePath, 'utf8')).replace(/^\uFEFF/, ''));
    } catch (error) {
      if (error.code !== 'ENOENT') throw new Error(`Cannot read ${runtimePath}: ${error.message}`);
    }
    python ||= config?.python;
  }
  if (typeof python !== 'string' || !python.trim()) {
    throw new Error('Set python in runtime.local.json, or set HMI_PYTHON.');
  }
  return { python, cli: bundledCli };
}

function toolResult(exitCode, stdout, stderr) {
  return {
    isError: exitCode !== 0,
    content: [{ type: 'text', text: JSON.stringify({ exitCode, stdout, stderr }) }],
  };
}

async function callHmi({ argv }) {
  if (!commands.has(argv[0])) return toolResult(2, '', 'Use --help to list the HMI CLI commands.');
  try {
    const { python, cli } = await loadRuntime();
    const { stdout, stderr } = await run(python, ['-B', '-X', 'utf8', cli, ...argv], {
      cwd: directory, encoding: 'utf8', windowsHide: true,
    });
    return toolResult(0, stdout, stderr);
  } catch (error) {
    return toolResult(Number.isInteger(error.code) ? error.code : 1, error.stdout ?? '', error.stderr || error.message);
  }
}

function flags(values) {
  return Object.entries(values).flatMap(([key, value]) => value === undefined
    ? [] : [`--${key.replaceAll('_', '-')}`, String(value)]);
}

// Structured tools use the same CLI as hmi_cli; native outcomes remain verbatim.
async function callStructured(argv) {
  const raw = await callHmi({ argv });
  const envelope = JSON.parse(raw.content[0].text);
  let result;
  try { result = JSON.parse(envelope.stdout); }
  catch { result = { output: envelope.stdout }; }
  const body = { ...result, exitCode: envelope.exitCode };
  if (envelope.stderr) body.stderr = envelope.stderr;
  return { isError: raw.isError || body.state === 'failed',
    content: [{ type: 'text', text: JSON.stringify(body) }], structuredContent: body };
}

const server = new McpServer({ name: 'inotouchpad-hmi', version: '0.1.0' });
server.tool('hmi_cli', 'Run an InoTouchPad HMI CLI command with separate arguments. Use --help for syntax. Native editor and simulator commands return IPC receipts.', {
  argv: z.array(z.string()).min(1).describe('HMI CLI arguments such as ["project", "summary", "--input", "<decoded.db>"]'),
}, callHmi);

const ipcField = z.string().min(1).describe('Absolute IPC directory for this HMI session.');
const waitField = z.number().int().min(0).max(60).default(30)
  .describe('Seconds to wait in this call. A timeout preserves the original request for later query.');
const readOnly = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };
server.tool('hmi_environment', 'Check Python, Frida and the installed native editor without opening a session.', {
  install_dir: z.string().optional(), frida_path: z.string().optional(),
}, readOnly, args => callStructured(['editor', 'check', ...flags(args)]));

server.tool('hmi_session_start', 'Start or attach to a native editor session and wait for its helper to become ready.', {
  workspace: z.string().min(1), ipc_dir: ipcField,
  install_dir: z.string().optional(), frida_path: z.string().optional(),
  pid: z.number().int().positive().optional().describe('Attach to an existing editor; close will preserve it.'),
  timeout: z.number().int().min(1).max(60).default(30),
}, args => callStructured(['editor', 'start-service', ...flags(args)]));

server.tool('hmi_request', 'Get or wait for an existing native request. Never resubmits the operation.', {
  action: z.enum(['get', 'wait']), ipc_dir: ipcField, request_id: z.string().min(1), timeout: waitField,
}, readOnly, ({ action, ...args }) => callStructured(['editor', `request-${action}`, ...flags(args)]));

server.tool('hmi_session_close', 'Close owned simulators and helper, then the owned editor; preserve an attached editor. Busy or unsaved state is returned explicitly.', {
  ipc_dir: ipcField, timeout: z.number().int().min(1).max(60).default(30),
}, args => callStructured(['editor', 'close', ...flags(args)]));

server.tool('hmi_project_build', 'Build a new editable SQLite database from a compatible SQLite template and JSON spec. Does not output a .hmiproj file.', {
  input: z.string().min(1), output: z.string().min(1), spec: z.string().min(1), report: z.string().min(1).optional().describe('Use a new report path distinct from the output database.'),
}, args => callStructured(['project', 'build', ...flags(args)]));

server.tool('hmi_design', 'Submit one validated native editor job to the session-owned InoTouchPad editor. Use an absolute path to a JSON specification. A pending receipt must be followed with hmi_request using the same request_id.', {
  ipc_dir: ipcField, spec: z.string().min(1).describe('Path of a native design spec. A template database is not needed.'),
  timeout: z.number().int().min(5).max(300).default(180),
  wait_seconds: waitField,
}, async ({ wait_seconds, ...args }) => {
  const submitted = await callStructured(['design', ...flags(args)]);
  const ticket = submitted.structuredContent;
  if (submitted.isError || !ticket.request_id) return submitted;
  return callStructured(['editor', 'request-wait', ...flags({ ipc_dir: args.ipc_dir,
    request_id: ticket.request_id, timeout: wait_seconds })]);
});

server.tool('hmi_compile', 'Submit one native compile and wait for its result. If the wait expires, query the returned request_id.', {
  ipc_dir: ipcField, project: z.string().min(1),
  compile_target: z.enum(['panel', 'win32']).default('panel')
    .describe('Use win32 for Windows online simulation; panel builds the device drivers.'),
  timeout: z.number().int().min(1).max(300).default(120).describe('Native compile operation deadline.'),
  wait_seconds: waitField,
}, async ({ wait_seconds, ...args }) => {
  const submitted = await callStructured(['compile', ...flags(args)]);
  const ticket = submitted.structuredContent;
  if (submitted.isError || !ticket.request_id) return submitted;
  return callStructured(['editor', 'request-wait', ...flags({ ipc_dir: args.ipc_dir,
    request_id: ticket.request_id, timeout: wait_seconds })]);
});

const [mode, ...argv] = process.argv.slice(2);
if (mode === 'call' && argv.length === 0) {
  process.stderr.write('Usage: node server.mjs call <command> [arguments]\n');
  process.exitCode = 2;
} else if (mode === 'list' || mode === 'call') {
  const client = new Client({ name: 'hmi-cli-client', version: '1.0.0' });
  const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
  await server.connect(serverTransport);
  try {
    await client.connect(clientTransport);
    if (mode === 'list') {
      console.log(JSON.stringify((await client.listTools()).tools, null, 2));
    } else {
      const result = await client.callTool({ name: 'hmi_cli', arguments: { argv } }, undefined, { timeout: 150_000 });
      const { exitCode, stdout, stderr } = JSON.parse(result.content[0].text);
      process.stdout.write(stdout);
      process.stderr.write(stderr);
      process.exitCode = exitCode;
    }
  } finally {
    await server.close();
  }
} else {
  await server.connect(new StdioServerTransport());
}
