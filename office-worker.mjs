// The converter resolves beside this script in the leased Node package.
import { readFile } from 'node:fs/promises';
import { buffer } from 'node:stream/consumers';
import { createConverter } from '@matbee/libreoffice-converter';

const bytes = await buffer(process.stdin);
const filename = 'NotoSansSC-Regular.otf';
const data = await readFile(new URL(filename, import.meta.url));
const { default: wasmLoader } = await import('@matbee/libreoffice-converter/wasm/loader');
const converter = await createConverter({ wasmLoader, fonts: [{ filename, data }] });
try {
	const result = await converter.convert(bytes, { inputFormat: process.argv[2], outputFormat: 'pdf' });
	await new Promise((resolve, reject) => {
		process.stdout.write(result.data, error => error ? reject(error) : resolve());
	});
} finally {
	await converter.destroy();
}
// Close the one-shot worker and its WASM threads after flushing the PDF.
process.exit(0);
