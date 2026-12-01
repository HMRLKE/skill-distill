const { mkdtemp, mkdir, readFile, rm, writeFile } = require('node:fs/promises');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { randomUUID } = require('node:crypto');
const { spawnSync } = require('node:child_process');
const { chromium } = require('playwright');
const { clickMonthlyDownload, verifyMonthlySchedule } = require('./sequence.cjs');

const fixtureUrl = 'https://wise-replay.invalid/monthly';

async function downloadFile(page, label, directory) {
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 50000 }),
    clickMonthlyDownload(page, label),
  ]);
  const filename = download.suggestedFilename();
  if (!/^statement_[A-Za-z0-9_(). -]+\.(zip|pdf)$/i.test(filename))
    throw new Error('UNEXPECTED_FILENAME');
  await download.saveAs(directory + '/' + filename);
  return filename;
}

async function setupReplay(page, entries) {
  const rows = entries.map(({ label }, index) =>
    '<li><span>' + label + '</span><button type="button" onclick="location.href=\'/file/' +
    index + '\'">Download</button><button type="button">View details</button></li>').join('');
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    const match = /^\/file\/(\d+)$/.exec(url.pathname);
    if (url.origin === new URL(fixtureUrl).origin && match) {
      const entry = entries[Number(match[1])];
      if (!entry) return route.abort();
      return route.fulfill({
        path: entry.file,
        headers: {
          'Content-Disposition': 'attachment; filename="' + entry.filename + '"',
          'Content-Type': 'application/octet-stream',
        },
      });
    }
    if (url.href !== fixtureUrl) return route.abort();
    return route.fulfill({
      contentType: 'text/html',
      body: '<html><body><a href="/account" aria-label="Go to Your account page Networkx s.r.o.">' +
        'Networkx s.r.o.</a><button type="button">Cancel monthly statement</button>' +
        '<h5>Statements from your schedule</h5><ul>' + rows + '</ul></body></html>',
    });
  });
  await page.goto(fixtureUrl);
}

async function replay(jobs, entries) {
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const page = await browser.newPage({ acceptDownloads: true });
    await setupReplay(page, entries);
    for (const job of jobs) {
      await mkdir(job.directory, { recursive: true, mode: 0o700 });
      await downloadFile(page, job.label, job.directory);
    }
  } finally {
    await browser.close();
  }
}

async function live(jobs, url, transport) {
  const temp = await mkdtemp(join(tmpdir(), 'networkx-wise-cli-'));
  const session = 'networkx-wise-' + randomUUID();
  const cli = join(__dirname, 'node_modules', '.bin', 'playwright-cli');
  const run = (args, timeout) => spawnSync(cli,
    ['--session=' + session, ...args], { cwd: temp, encoding: 'utf8', timeout });
  try {
    const attached = run(['attach', '--' + transport + '=chrome'], 90000);
    if (attached.status !== 0 || !/browser .*opened|browser .*connected|attached/i.test(attached.stdout))
      throw new Error('CHROME_ATTACH_REQUIRED');
    for (const job of jobs)
      await mkdir(job.directory, { recursive: true, mode: 0o700 });
    const code = [
      'async page => {',
      verifyMonthlySchedule.toString(),
      clickMonthlyDownload.toString(),
      downloadFile.toString(),
      'const owned = await page.context().newPage();',
      'let handoff = false;',
      'try {',
      'const target = ' + JSON.stringify(url) + ';',
      "await owned.goto(target, { waitUntil: 'domcontentloaded', timeout: 30000 });",
      'const location = new URL(owned.url());',
      'if (location.origin !== "https://wise.com" || location.origin + location.pathname !== target) {',
      '  handoff = location.origin === "https://wise.com";',
      '  throw new Error("WISE_SIGN_IN_OR_WRONG_PAGE");',
      '}',
      'const jobs = ' + JSON.stringify(jobs) + ';',
      'if (!jobs.length) await verifyMonthlySchedule(owned);',
      'for (const job of jobs) {',
      '  try { await downloadFile(owned, job.label, job.directory); } catch (error) {',
      '    if (await owned.locator("input[type=password]").first().isVisible()) {',
      '      handoff = true;',
      '      throw new Error("WISE_SIGN_IN_OR_WRONG_PAGE");',
      '    }',
      '    throw error;',
      '  }',
      '}',
      'return "WISE_ALL_DOWNLOADS_COMPLETE";',
      '} finally { if (!handoff) await owned.close(); }',
      '}',
    ].join('\n');
    const filename = join(temp, 'run-wise.js');
    await writeFile(filename, code, { mode: 0o600 });
    const result = run(['run-code', '--filename=' + filename], 60000 * (jobs.length + 1));
    if (result.status !== 0 || !/^"WISE_ALL_DOWNLOADS_COMPLETE"\r?$/m.test(result.stdout)) {
      const report = result.stdout + result.stderr;
      const code = /WISE_SIGN_IN_OR_WRONG_PAGE|AMBIGUOUS_SCHEDULE|AMBIGUOUS_MONTH|UNEXPECTED_FILENAME/.exec(report);
      throw new Error(code ? code[0] : 'WISE_DOWNLOAD_INCOMPLETE');
    }
  } finally {
    run(['detach'], 12000);
    await rm(temp, { recursive: true, force: true });
  }
}

async function main() {
  const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
  if (input.mode === 'replay') {
    await replay(input.jobs, input.entries);
  } else {
    await live(input.jobs, input.url, input.transport);
  }
  console.log('WISE_DOWNLOADS_OK');
}

if (require.main === module)
  main().catch(error => {
    const code = /^[A-Z_]+$/.test(error.message) ? error.message : 'PLAYWRIGHT_DOWNLOAD_ERROR';
    console.error(code);
    process.exitCode = 1;
  });

module.exports = { downloadFile, setupReplay };
