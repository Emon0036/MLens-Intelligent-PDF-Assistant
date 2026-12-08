import { expect, test } from '@playwright/test'

test('uses the real FastAPI document and answer routes', async ({ page }) => {
  test.skip(process.env.MLENS_LIVE_API !== '1', 'Opt in with a running backend; this submits one real Gemini-backed question.')
  test.setTimeout(100000)

  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByText('Machine Learning Essentials', { exact: true }).first()).toBeVisible()
  const workspace = page.getByRole('complementary', { name: 'Workspace' })
  for (const count of ['48', '15', '18']) await expect(workspace.getByText(count, { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Browse the textbook' }).click()
  await expect(page.getByRole('img', { name: 'Original PDF page 1' })).toBeVisible()
  await page.getByRole('button', { name: 'Next PDF page' }).click()
  await expect(page.getByRole('img', { name: 'Original PDF page 2' })).toBeVisible()
  const pdfUrl = await page.getByRole('link', { name: 'Open in PDF' }).getAttribute('href')
  expect(pdfUrl).toMatch(/#page=2$/)
  const root = pdfUrl.split('/document/pdf')[0]
  const [pdf, figure, table] = await Promise.all([
    page.request.get(`${root}/document/pdf`),
    page.request.get(`${root}/document/figures/figure-7.1.1`),
    page.request.get(`${root}/document/tables/table-5.3.1`),
  ])
  expect(pdf.headers()['content-type']).toContain('application/pdf')
  expect(figure.headers()['content-type']).toContain('image/png')
  expect(await table.json()).toMatchObject({ label: 'Table 5.3.1', pdf_page: 25 })

  const reply = page.waitForResponse((response) => response.url().endsWith('/ask') && response.request().method() === 'POST', { timeout: 76000 })
  await page.getByRole('textbox', { name: 'Question' }).fill('According to the textbook, what is data leakage?')
  await page.getByRole('button', { name: 'Send question' }).click()
  const response = await reply
  const status = response.status()
  console.log(`Live FastAPI /ask: HTTP ${status}`)
  if (status === 200) {
    const result = await response.json()
    await expect(page.getByRole('button', { name: 'Copy answer' })).toBeVisible()
    if (result.sources.length) {
      await expect(page.getByRole('heading', { name: 'CITED IN THIS ANSWER' })).toBeVisible()
    } else {
      await expect(page.getByRole('heading', { name: 'No textbook sources' })).toBeVisible()
    }
  } else {
    expect([429, 502, 503, 504]).toContain(status)
    await expect(page.getByRole('alert')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeVisible()
  }
  expect(errors).toEqual([])
})
