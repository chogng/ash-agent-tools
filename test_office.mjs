import assert from 'node:assert/strict';
import childProcess from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

const timeout = { error: Object.assign(new Error('worker timed out'), { code: 'ETIMEDOUT' }) };
const pdf = { status: 0, stdout: Buffer.from('%PDF-1.7') };

async function simulate(t, responses) {
	const dir = await mkdtemp(join(tmpdir(), 'ash-office-'));
	const input = join(dir, 'input.pptx');
	const output = join(dir, 'result.pdf');
	await writeFile(input, 'test document');
	const original = process.argv;
	process.argv = [process.execPath, 'office.mjs', input, output];
	const calls = [];
	const mock = t.mock.method(childProcess, 'spawnSync', (command, args, options) => {
		assert.equal(command, process.execPath);
		assert.equal(args.at(-1), 'pptx');
		assert.equal(options.input.toString(), 'test document');
		calls.push(options.timeout);
		return responses.shift();
	});
	syncBuiltinESMExports();
	t.after(async () => {
		mock.mock.restore();
		syncBuiltinESMExports();
		process.argv = original;
		await rm(dir, { recursive: true });
	});
	return { calls, output, run: () => import('./office.mjs?case=' + encodeURIComponent(t.name)) };
}

test('retries a stuck conversion before writing the PDF', async t => {
	const { calls, output, run } = await simulate(t, [timeout, pdf]);
	await run();
	assert.deepEqual(calls, [30000, 100000]);
	assert.deepEqual(await readFile(output), pdf.stdout);
});

test('two timeouts leave no PDF', async t => {
	const { calls, output, run } = await simulate(t, [timeout, timeout]);
	await assert.rejects(run(), { code: 'ETIMEDOUT' });
	assert.equal(calls.length, 2);
	await assert.rejects(readFile(output), { code: 'ENOENT' });
});

test('invalid PDF data fails without retrying', async t => {
	const { calls, output, run } = await simulate(t, [{ status: 0, stdout: Buffer.from('broken') }]);
	await assert.rejects(run(), /valid PDF/);
	assert.equal(calls.length, 1);
	await assert.rejects(readFile(output), { code: 'ENOENT' });
});

test('preserves a pre-existing output', async t => {
	const { output, run } = await simulate(t, [pdf]);
	await writeFile(output, 'original');
	await assert.rejects(run(), { code: 'EEXIST' });
	assert.equal(await readFile(output, 'utf8'), 'original');
});
