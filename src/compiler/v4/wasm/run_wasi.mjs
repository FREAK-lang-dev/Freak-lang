// Run a FREAK wasm32-unknown-wasip1 module under Node's WASI preview 1.
//   node --no-warnings run_wasi.mjs [--dir PATH[::GUEST]]... [--env NAME=VALUE]... program.wasm [args...]
// --dir preopens a host directory, visible to the module as GUEST (default
// PATH itself, so `--dir .` serves relative paths); --env adds one variable.
// Without them the module sees no files and an empty environment.
// The module's exit status becomes this process's. A trap (abort, an
// unreachable, an out-of-bounds access) exits with 134, the status a native
// SIGABRT gives through a shell; set FREAK_WASI_TRACE=1 to print the trap.
import { readFile } from 'node:fs/promises';
import { WASI } from 'node:wasi';
import { argv, env, exit, stderr } from 'node:process';

const usage = () => {
  stderr.write('usage: run_wasi.mjs [--dir PATH[::GUEST]]... [--env NAME=VALUE]... program.wasm [args...]\n');
  exit(2);
};
const rest = argv.slice(2);
// No prototype, so a name like __proto__ is an ordinary entry.
const preopens = Object.create(null);
const moduleEnv = Object.create(null);
while (rest.length && rest[0].startsWith('--')) {
  const flag = rest.shift();
  const value = rest.shift();
  if (value === undefined) usage();
  if (flag === '--dir') {
    const split = value.indexOf('::');
    const host = split < 0 ? value : value.slice(0, split);
    preopens[split < 0 ? value : value.slice(split + 2)] = host;
  } else if (flag === '--env') {
    const split = value.indexOf('=');
    if (split <= 0) usage();
    moduleEnv[value.slice(0, split)] = value.slice(split + 1);
  } else {
    usage();
  }
}
const [path, ...args] = rest;
if (!path) usage();
const wasi = new WASI({ version: 'preview1', args: [path, ...args], env: moduleEnv, preopens, returnOnExit: true });
const module = await WebAssembly.compile(await readFile(path));
const instance = await WebAssembly.instantiate(module, wasi.getImportObject());
let code;
try {
  code = wasi.start(instance);
} catch (error) {
  if (env.FREAK_WASI_TRACE) stderr.write(`wasm trap: ${error.message}\n`);
  code = 134;
}
exit(code);
