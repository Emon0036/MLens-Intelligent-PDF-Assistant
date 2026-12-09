import { writeFile } from 'node:fs/promises'
import { expect, test } from '@playwright/test'

const prompts = [
  { id: 'Q1', question: 'Which algorithms are slow to scale to big data?', facts: [/k[-‑ ](?:nearest|NN)/i, /kernel SVM/i], label: 'Table A.1.1', pdf: 47, sources: [['A.1 Algorithm Selection Guide', 47, 'table', 'Table A.1.1']] },
  { id: 'Q2', question: 'Loan tree: income above 40k, debt ratio 0.5. Approve?', facts: [/reject/i], label: 'Figure 7.1.1', pdf: 33, sources: [['7.1 Decision Trees', 33, 'figure', 'Figure 7.1.1']] },
  { id: 'Q3', question: 'House-price model: 70 m², 5 years old. Price?', facts: [/Area contribution: 2\.1 × 70 = 147/i, /Age contribution: −1\.5 × 5 = -7\.5/i, /40 \+ \(147\) \+ \(-7\.5\)/, /Result: 179\.5 thousand dollars/i], pdf: 16, sources: [['3.2 Fitting by Least Squares', 15, 'formula', ''], ['3.2 Fitting by Least Squares', 16, 'formula', '']] },
  { id: 'Q4', question: 'Does ridge regression set weights to exactly zero?', facts: [/\bno\b|\bnot\b/i, /lasso/i], label: 'Table 3.5.1', pdf: 18, sources: [['3.5 Regularisation', 17, 'text', ''], ['3.5 Regularisation', 18, 'table', 'Table 3.5.1']] },
  { id: 'Q5', question: 'Who invented the Python programming language?', facts: [/textbook does not contain enough information/i] },
  { id: 'P1', question: 'In the appendix selection guide, name both methods marked slow in the big-data column.', facts: [/k[-‑ ](?:nearest|NN)/i, /kernel SVM/i], label: 'Table A.1.1', pdf: 47 },
  { id: 'P2', question: 'The applicant earns more than 40k and has a debt ratio of 0.35. What does the textbook loan tree decide?', facts: [/approv/i], label: 'Figure 7.1.1', pdf: 33 },
  { id: 'P3', question: 'Calculate the fitted house price for 90 square meters and an age of 20 years.', facts: [/Result: 199 thousand dollars/i], pdf: 16 },
]

test('verifies live answers and source previews through the production browser', async ({ page }, testInfo) => {
  test.skip(process.env.MLENS_LIVE_API !== '1', 'Opt in with a running backend and a configured text provider.')
  test.setTimeout(480000)
  const errors = []
  const results = []
  const pace = Number(process.env.MLENS_LIVE_PACE_SECONDS ?? 16) * 1000
  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
  page.on('pageerror', (error) => errors.push(error.message))
  page.on('console', (message) => {
    if (message.type() === 'error' && !/status of 429/.test(message.text())) errors.push(message.text())
  })
  await page.goto('/')
  const workspace = page.getByRole('complementary', { name: 'Workspace' })
  for (const count of ['48', '15', '18']) await expect(workspace.getByText(count, { exact: true })).toBeVisible()
  const textbox = page.getByRole('textbox', { name: 'Question' })
  const requested = process.env.MLENS_LIVE_CASES?.split(',')
  const selected = requested ? prompts.filter(({ id }) => requested.includes(id)) : prompts
  expect(selected.length).toBeGreaterThan(0)
  let lastStarted = 0

  async function request(action) {
    await pause(Math.max(0, lastStarted + pace - Date.now()))
    const reply = page.waitForResponse((r) => r.url().endsWith('/ask') && r.request().method() === 'POST', { timeout: 76000 })
    lastStarted = Date.now()
    await action()
    await expect(page.getByText('Finding evidence in the textbook…')).toBeVisible()
    const response = await reply
    return { response, ms: Date.now() - lastStarted }
  }

  try {
    for (const item of selected) {
      await textbox.fill(item.question)
      let attempt = await request(() => page.getByRole('button', { name: 'Send question' }).click())
      const statuses = [attempt.response.status()]
      if (statuses[0] === 429) {
        await expect(page.getByRole('alert').last()).toBeVisible()
        const header = await attempt.response.headerValue('retry-after')
        if (header && /^\d+$/.test(header) && Number(header) <= 60) {
          await pause(Math.max(Number(header), 1) * 1000)
          attempt = await request(() => page.getByRole('button', { name: 'Retry', exact: true }).last().click())
          statuses.push(attempt.response.status())
        }
      }
      const body = await attempt.response.json()
      const status = attempt.response.status()
      results.push({ id: item.id, question: item.question, http_status: status, attempts: statuses, latency_ms: attempt.ms, response: body })
      console.log(`${item.id}: HTTP ${status}`)
      expect.soft(status, item.id).toBe(200)
      if (status !== 200) continue
      expect.soft(Object.keys(body).sort(), item.id).toEqual(['answer', 'sources'])
      for (const fact of item.facts) expect.soft(body.answer, item.id).toMatch(fact)
      if (item.sources) {
        expect.soft(body.sources.map(({ section, page, type, label }) => [section, page, type, label]), item.id).toEqual(item.sources)
      }
      const newest = page.locator('.turn').last()
      await expect(newest.getByRole('button', { name: 'Copy answer' })).toBeVisible()
      if (!item.pdf) {
        expect(body.sources).toEqual([])
        await expect(newest.getByRole('button', { name: 'No textbook sources' })).toBeVisible()
        continue
      }
      expect.soft(body.sources, item.id).toEqual(expect.arrayContaining([
        expect.objectContaining({ page: item.pdf, ...(item.label ? { label: item.label } : {}) }),
      ]))
      if (item.id === 'Q1') {
        await newest.getByRole('button', { name: 'View Table A.1.1, PDF page 47' }).click()
        await expect(page.getByRole('region', { name: 'Structured table preview' })).toBeVisible()
      } else if (item.id === 'Q2') {
        await newest.getByRole('button', { name: 'View Figure 7.1.1, PDF page 33' }).click()
        await expect(page.getByRole('img', { name: 'Figure 7.1.1 from the textbook' })).toBeVisible()
        await page.getByRole('button', { name: 'PDF page', exact: true }).click()
        await expect(page.getByRole('img', { name: 'Original PDF page 33' })).toBeVisible()
        await expect(page.getByRole('link', { name: 'Open in PDF' })).toHaveAttribute('href', /#page=33$/)
      } else if (item.id === 'Q3') {
        await expect(newest.getByText(/Result: 179\.5 thousand dollars/)).toBeVisible()
        await expect(newest.getByText(/Area contribution/)).toBeVisible()
      }
    }
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(textbox).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    expect(errors).toEqual([])
  } finally {
    const result = JSON.stringify({ kind: 'live_browser', results, browser_errors: errors }, null, 2)
    await testInfo.attach('live-answers.json', { body: result, contentType: 'application/json' })
    if (process.env.MLENS_LIVE_REPORT) await writeFile(process.env.MLENS_LIVE_REPORT, `${result}\n`)
  }
})
