// Keep the original input in this process. The WASM worker never opens the
// destination, so a timeout cannot leave a partial PDF or repeat a user write.
import { spawnSync } from 'node:child_process';
import { open, writeFile } from 'node:fs/promises';
import { extname } from 'node:path';
import { fileURLToPath } from 'node:url';

const [input, output] = process.argv.slice(2);
const formats = new Set(['doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'odt', 'ods', 'odp', 'rtf']);
const format = extname(input).slice(1).toLowerCase();
if (!formats.has(format) || extname(output).toLowerCase() !== '.pdf') {
	throw new Error('Expected an Office document and a new PDF destination');
}
const source = await open(input, 'r');
let bytes;
try {
	const stat = await source.stat();
	if (!stat.isFile() || stat.size === 0 || stat.size > 64 * 1024 * 1024) {
		throw new Error('Expected a nonempty document up to 64 MiB');
	}
	bytes = Buffer.alloc(stat.size);
	let offset = 0;
	while (offset < bytes.length) {
		const { bytesRead } = await source.read(bytes, offset, bytes.length - offset);
		if (bytesRead === 0) break;
		offset += bytesRead;
	}
	if (offset !== stat.size || (await source.stat()).size !== stat.size) {
		throw new Error('Document changed during conversion');
	}
} finally {
	await source.close();
}

// Synchronous LibreOffice calls can block the JS event loop inside WebAssembly.
// Bound the worker from outside and only retry a timeout, once, in a fresh VM.
const worker = fileURLToPath(new URL('./office-worker.mjs', import.meta.url));
function convert(timeout, flags) {
	return spawnSync(process.execPath, [...flags, worker, format], {
		input: bytes,
		timeout,
		killSignal: 'SIGKILL',
		maxBuffer: 256 * 1024 * 1024,
		stdio: ['pipe', 'pipe', 'inherit'],
		windowsHide: true,
	});
}

let result = convert(30_000, ['--no-wasm-tier-up']);
if (result.error?.code === 'ETIMEDOUT') {
	console.error('Office conversion timed out. Retrying once with a new worker.');
	result = convert(100_000, []);
}
if (result.error) throw result.error;
if (result.status !== 0 || result.stdout.subarray(0, 5).toString() !== '%PDF-') {
	throw new Error('Office conversion failed to produce a valid PDF');
}
await writeFile(output, result.stdout, { flag: 'wx' });
