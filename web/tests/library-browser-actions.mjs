// Keep secondary controls explicit in browser workflows.
export async function openSaveOptions(scope) {
  const summaries = scope.locator('.content-card > details > summary').filter({ hasText: 'Save options' });
  await summaries.first().waitFor();
  for (const summary of await summaries.all()) {
    if (!await summary.evaluate(element => element.parentElement.open)) await summary.click();
  }
}
export async function openPiOptions(scope) {
  const summaries = scope.locator('.pi-delivery-box > summary');
  await summaries.first().waitFor();
  for (const summary of await summaries.all()) {
    if (!await summary.evaluate(element => element.parentElement.open)) await summary.click();
  }
}
