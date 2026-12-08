import { expect, test } from '@playwright/test'

const figure = { section: '7.1 Decision Trees', page: 33, type: 'figure', label: 'Figure 7.1.1' }
const table = { section: '5.3 Measuring Classification Performance', page: 25, type: 'table', label: 'Table 5.3.1' }
const document = {
  title: 'Machine Learning Essentials', pdf_page_count: 48,
  figures_ready: true, tables_ready: true,
  figures: [{ id: 'figure-7.1.1' }], tables: [{ id: 'table-5.3.1' }],
}
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMB/efrVZcAAAAASUVORK5CYII=', 'base64')
const tablePreview = {
  caption: 'Table 5.3.1. The binary confusion matrix.',
  header_rows: [['', '', 'Predicted', null], ['', '', 'Positive', 'Negative']],
  row_header_columns: [0, 1],
  merged_cells: [
    { row: 0, column: 2, row_span: 1, column_span: 2 },
    { row: 2, column: 0, row_span: 2, column_span: 1 },
  ],
  rows: [
    { cells: ['Actual', 'Positive', 'True positive (TP)', 'False negative (FN)'] },
    { cells: [null, 'Negative', 'False positive (FP)', 'True negative (TN)'] },
  ],
}

async function mockDocument(page) {
  await page.route('**/health', (route) => route.fulfill({ json: { status: 'ok', ready: true } }))
  await page.route('**/document', (route) => route.fulfill({ json: document }))
  await page.route('**/document/pages/*', (route) => route.fulfill({ contentType: 'image/png', body: png }))
  await page.route('**/document/figures/*', (route) => route.fulfill({ contentType: 'image/png', body: png }))
  await page.route('**/document/tables/table-5.3.1', (route) => route.fulfill({ json: tablePreview }))
}

async function ask(page, question) {
  const input = page.getByRole('textbox', { name: 'Question' })
  await input.fill(question)
  await input.press('Enter')
}

test('submits only the question, displays Markdown and KaTeX, and copies the raw answer', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => { if (message.type() === 'error') errors.push(message.text()) })
  await mockDocument(page)
  const answer = [
    '### From the textbook',
    'A **bold result**, inline $x^2$ and another \\(y^2\\).',
    'Compare $200 with $300.',
    '\\[\\frac{1}{2}\\]',
    '| Model | Score |\n| --- | --- |\n| A | 0.5 |',
    '<script>window.unsafeAnswer = true</script>',
    '[Unsafe link](javascript:alert%281%29) ![Ignored image](https://invalid.example/pixel.png)',
  ].join('\n\n')
  let release
  const wait = new Promise((resolve) => { release = resolve })
  const payloads = []
  await page.route('**/ask', async (route) => {
    payloads.push(route.request().postDataJSON())
    await wait
    await route.fulfill({ json: { answer, sources: [table] } })
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Ask the textbook.' })).toBeVisible()
  await expect(page.getByRole('complementary', { name: 'Workspace' }).getByText('48', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: /explore a definition/i }).click()
  const input = page.getByRole('textbox', { name: 'Question' })
  await expect(input).toBeFocused()
  await input.press('End')
  await input.press('Shift+Enter')
  await input.pressSequentially('Give an example.')
  const question = 'What is data leakage, and why is it a problem?\nGive an example.'
  await expect(input).toHaveValue(question)
  expect(payloads).toEqual([])
  await input.press('Enter')
  try {
    await expect(page.getByText('Finding evidence in the textbook…')).toBeVisible()
    expect(payloads).toEqual([{ question }])
    await expect(page.getByRole('button', { name: 'Send question' })).toBeDisabled()
  } finally {
    release()
  }
  await expect(page.getByRole('heading', { name: 'From the textbook' })).toBeVisible()
  await expect(page.locator('.answer-markdown strong')).toHaveText('bold result')
  await expect(page.locator('.answer-markdown .katex')).toHaveCount(3)
  await expect(page.getByText('Compare $200 with $300.')).toBeVisible()
  await expect(page.locator('.katex-display')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Table in answer' }).getByRole('cell', { name: '0.5' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Unsafe link' })).toHaveCount(0)
  await expect(page.locator('.answer-markdown img, .answer-markdown script')).toHaveCount(0)
  expect(await page.evaluate(() => window.unsafeAnswer)).toBeUndefined()
  await page.getByRole('button', { name: 'Copy answer' }).click()
  await expect(page.getByText('Copied', { exact: true })).toBeVisible()
  const clipboard = await page.evaluate(() => navigator.clipboard.readText())
  expect(clipboard.replaceAll('\r\n', '\n')).toBe(answer)
  expect(errors).toEqual([])
})

test('clicks evidence cards, inspects a figure, physical page, original PDF link and merged table', async ({ page }) => {
  await mockDocument(page)
  await page.route('**/ask', (route) => route.fulfill({ json: { answer: 'Compare the textbook sources.', sources: [figure, table] } }))
  await page.goto('/')
  await ask(page, 'Compare the figure and table.')
  await page.getByRole('button', { name: 'View Figure 7.1.1, PDF page 33' }).click()
  await expect(page.getByRole('img', { name: 'Figure 7.1.1 from the textbook' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Open in PDF' })).toHaveAttribute('href', /\/document\/pdf#page=33$/)
  await page.getByRole('button', { name: 'PDF page', exact: true }).click()
  await expect(page.getByRole('img', { name: 'Original PDF page 33' })).toBeVisible()
  const panel = page.getByRole('complementary', { name: 'Supporting evidence' })
  await panel.getByRole('button', { name: /Table 5\.3\.1/ }).click()
  const data = page.getByRole('region', { name: 'Structured table preview' })
  await expect(data.getByRole('columnheader', { name: 'Predicted' })).toHaveAttribute('colspan', '2')
  await expect(data.getByRole('rowheader', { name: 'Actual' })).toHaveAttribute('rowspan', '2')
  await expect(data.getByRole('cell', { name: 'True negative (TN)' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Open in PDF' })).toHaveAttribute('href', /#page=25$/)
  await page.getByRole('button', { name: 'Collapse evidence' }).click()
  await expect(page.getByRole('button', { name: 'Open evidence' })).toBeFocused()
  await page.getByRole('button', { name: 'Open evidence' }).click()
  await expect(panel).toBeVisible()
})

test('retries network, rate-limit and timeout errors without duplicating a question; distinguishes no sources', async ({ page }) => {
  await mockDocument(page)
  const seen = []
  await page.route('**/ask', (route) => {
    seen.push(route.request().postDataJSON())
    if (seen.length === 1) return route.abort('failed')
    if (seen.length === 2) return route.fulfill({ status: 429 })
    if (seen.length === 3) return route.fulfill({ status: 504 })
    return route.fulfill({ json: { answer: 'The textbook does not contain that information.', sources: [] } })
  })
  await page.goto('/')
  const question = 'What is the capital of Neptune?'
  await ask(page, question)
  for (const error of [/cannot reach/i, /too many requests/i, /too long/i]) {
    await expect(page.getByRole('alert')).toHaveText(error)
    await page.getByRole('button', { name: 'Retry', exact: true }).click()
  }
  await expect(page.getByText('The textbook does not contain that information.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'No textbook sources' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
  const turns = page.getByRole('log').getByRole('article')
  await expect(turns).toHaveCount(1)
  await expect(turns.first()).toContainText(question)
  expect(seen).toEqual(Array(4).fill({ question }))
})

test('keeps completed history on this device without sending earlier turns', async ({ page }) => {
  await mockDocument(page)
  const seen = []
  await page.route('**/ask', (route) => {
    seen.push(route.request().postDataJSON())
    return route.fulfill({ json: { answer: `Answer ${seen.length}`, sources: [] } })
  })
  await page.goto('/')
  await ask(page, 'First question')
  await expect(page.getByText('Answer 1', { exact: true })).toBeVisible()
  await ask(page, 'Independent follow-up')
  await expect(page.getByText('Answer 2', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'New conversation' }).click()
  await ask(page, 'Separate thread')
  await expect(page.getByText('Answer 3', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText('Answer 3', { exact: true })).toBeVisible()
  await page.getByRole('navigation', { name: 'HISTORY' }).getByRole('button', { name: 'First question' }).click()
  await expect(page.getByText('Answer 2', { exact: true })).toBeVisible()
  await expect(page.getByText('Answer 3', { exact: true })).toHaveCount(0)
  expect(seen).toEqual([{ question: 'First question' }, { question: 'Independent follow-up' }, { question: 'Separate thread' }])
})

test('shows backend unavailability without inventing counts and rejects malformed answers', async ({ page }) => {
  await page.route('**/health', (route) => route.abort('failed'))
  await page.route('**/document', (route) => route.abort('failed'))
  await page.route('**/ask', (route) => route.fulfill({ json: { answer: 'Not a valid reply', sources: [{ ...figure, page: 49 }] } }))
  await page.goto('/')
  const workspace = page.getByRole('complementary', { name: 'Workspace' })
  await expect(workspace.getByText('Backend offline')).toBeVisible()
  await expect(workspace.getByText('48', { exact: true })).toHaveCount(0)
  await ask(page, 'Can you load a figure?')
  await expect(page.getByRole('alert')).toContainText('invalid answer')
  await expect(page.getByText('Not a valid reply')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeVisible()
})

test('fits a narrow viewport and keeps wide content inside scrollable previews', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 720 })
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await mockDocument(page)
  const columns = Array.from({ length: 8 }, (_, index) => `Column ${index + 1}`)
  const markdown = `| ${columns.join(' | ')} |\n| ${columns.map(() => '---').join(' | ')} |\n| ${columns.map(() => 'Value').join(' | ')} |`
  await page.route('**/ask', (route) => route.fulfill({ json: { answer: markdown, sources: [table] } }))
  await page.goto('/')
  const openWorkspace = page.getByRole('button', { name: 'Open workspace' })
  await openWorkspace.click()
  await expect(page.getByRole('dialog', { name: 'Workspace' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(openWorkspace).toBeFocused()
  await ask(page, 'Show a wide table.')
  const scrollTable = page.getByRole('region', { name: 'Table in answer' })
  await expect(scrollTable).toBeVisible()
  expect(await scrollTable.evaluate((element) => element.scrollWidth > element.clientWidth)).toBe(true)
  await expect(page.getByRole('textbox', { name: 'Question' })).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375)
  await page.getByRole('button', { name: 'View Table 5.3.1, PDF page 25' }).click()
  const evidence = page.getByRole('dialog', { name: 'Supporting evidence' })
  await expect(evidence.getByRole('region', { name: 'Structured table preview' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(evidence).toBeHidden()
})
