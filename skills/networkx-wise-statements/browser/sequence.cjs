async function verifyMonthlySchedule(page) {
  const account = page.getByRole('link', {
    name: 'Go to Your account page Networkx s.r.o.', exact: true,
  });
  const heading = page.getByRole('heading', {
    name: 'Statements from your schedule', exact: true,
  });
  const monthly = page.getByRole('button', { name: 'Cancel monthly statement', exact: true });
  for (const marker of [account, heading, monthly]) {
    const visible = marker.filter({ visible: true });
    await visible.first().waitFor({ state: 'visible', timeout: 8000 });
    if (await visible.count() !== 1)
      throw new Error('AMBIGUOUS_SCHEDULE');
  }

}

async function clickMonthlyDownload(page, monthLabel) {
  await verifyMonthlySchedule(page);
  const label = page.getByText(monthLabel, { exact: true });
  const row = page.locator('li').filter({ has: label, visible: true });
  const button = row.getByRole('button', { name: 'Download', exact: true });
  if (await row.count() !== 1 || await button.count() !== 1 || !await button.isVisible())
    throw new Error('AMBIGUOUS_MONTH');
  await button.click({ timeout: 5000 });
}

module.exports = { clickMonthlyDownload, verifyMonthlySchedule };
