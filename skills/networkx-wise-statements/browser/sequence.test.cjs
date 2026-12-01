const assert = require('node:assert/strict');
const { test, before, after } = require('node:test');
const { chromium } = require('playwright');
const { clickMonthlyDownload } = require('./sequence.cjs');

const account = '<a href="/account" aria-label="Go to Your account page Networkx s.r.o.">Networkx</a>';
const schedule = '<button>Cancel monthly statement</button><h5>Statements from your schedule</h5>';
function row(month, id) {
  return '<li><span>' + month + '</span><button onclick="window.clicked=\'' + id +
    '\'">Download</button><button>View details</button></li>';
}

let browser;
before(async () => { browser = await chromium.launch({ channel: 'chrome' }); });
after(async () => { await browser.close(); });

test('clicks only the exact month row', async () => {
  const page = await browser.newPage();
  try {
    await page.setContent(account + schedule + '<ul>' +
      row('April 2025', 'older') + row('May 2026', 'newer') +
      row('April 2026', 'target') + '</ul>');
    await clickMonthlyDownload(page, 'April 2026');
    assert.equal(await page.evaluate(() => window.clicked), 'target');
  } finally { await page.close(); }
});

test('refuses duplicate month rows without clicking', async () => {
  const page = await browser.newPage();
  try {
    await page.setContent(account + schedule + '<ul>' +
      row('April 2026', 'first') + row('April 2026', 'second') + '</ul>');
    await assert.rejects(() => clickMonthlyDownload(page, 'April 2026'), /AMBIGUOUS_MONTH/);
    assert.equal(await page.evaluate(() => window.clicked), undefined);
  } finally { await page.close(); }
});

test('refuses an ambiguous business account', async () => {
  const page = await browser.newPage();
  try {
    await page.setContent(account + account + schedule + '<ul>' + row('April 2026', 'first') + '</ul>');
    await assert.rejects(() => clickMonthlyDownload(page, 'April 2026'), /AMBIGUOUS_SCHEDULE/);
    assert.equal(await page.evaluate(() => window.clicked), undefined);
  } finally { await page.close(); }
});
