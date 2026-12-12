// The import resolves beside this script in the leased Node package, independent of the workspace.
import { open, readFile, writeFile } from 'node:fs/promises';
import { extname } from 'node:path';
import { createConverter } from '@matbee/libreoffice-converter';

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
	bytes = await source.readFile();
} finally {
	await source.close();
}
const filename = 'NotoSansSC-Regular.otf';
const data = await readFile(new URL(filename, import.meta.url));
const { default: wasmLoader } = await import('@matbee/libreoffice-converter/wasm/loader');
const converter = await createConverter({ wasmLoader, fonts: [{ filename, data }] });
try {
	const result = await converter.convert(bytes, { inputFormat: format, outputFormat: 'pdf' });
	if (Buffer.from(result.data.subarray(0, 5)).toString() !== '%PDF-') {
		throw new Error('Office conversion returned an invalid PDF');
	}
	await writeFile(output, result.data, { flag: 'wx' });
} finally {
	await converter.destroy();
}
// Exit the one-shot worker after closing all output files and WASM threads.
process.exit(0);
