import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { base, workspaceSession } from './workspace.mjs'

const browser = await chromium.launch()
const errors = []
const response = (...events) => ({
  status: 200, contentType: 'application/x-ndjson',
  body: [...events, { type: 'done' }].map(event => JSON.stringify(event)).join('\n') + '\n',
})
const source = {
  n: 1, title: 'Public judgment index', url: 'https://example.org/index', domain: 'example.org',
  snippet: 'An index of decisions is listed on the registry page.', published: '2025-01-07',
}
const sources = { type: 'sources', sources: [source], searched_at: '2026-01-18T08:23:00Z', partial: true }
const summary = { type: 'summary', status: 'ready',
  findings: [{ point: 'The registry lists an index.', source: 1, quote: 'index of decisions' }] }

try {
  const law = await workspaceSession(browser, errors, 'karthik.subramanian', 1320)
  const client = await workspaceSession(browser, errors, 'ravi.kumar', 360)
  const page = law.page
  await client.post('/research/web', { query: 'court index' }, 403)
  await law.post('/research/web', { query: 'court index', history: [] }, 422)
  const requests = []
  // Intercept every public search so CI never sends a query to outside services.
  await page.route('**/api/research/web', async route => {
    const body = route.request().postDataJSON()
    requests.push(body)
    if (body.query === 'no results') return route.fulfill(response({ ...sources, sources: [], partial: false }))
    if (body.query === 'no model') return route.fulfill(response(sources, { ...summary, status: 'unavailable', findings: [] }))
    if (body.query === 'offline') return route.fulfill({ status: 503, json: { error: { message: 'Search unavailable' } } })
    return route.fulfill(response(sources, summary))
  })
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.goto(base + '/lawyer/research')
  const secret = 'Private workspace question'
  await page.locator('form textarea').fill(secret)
  const tab = name => page.getByRole('tab', { name, exact: true }).click()
  await tab('Web search')
  const input = page.getByLabel('Web search terms')
  const send = page.getByRole('button', { name: 'Search web', exact: true })
  assert.equal(await input.inputValue(), '')
  await page.getByRole('button', { name: 'Neutral citation search' }).click()
  assert.equal(requests.length, 0)
  await page.getByLabel('Search sites').selectOption('any')
  await page.getByLabel('Time range').selectOption('year')
  await page.getByLabel('Summary language').selectOption('en')
  await input.fill('court index')
  await send.click()
  await page.getByText(summary.findings[0].point, { exact: false }).waitFor()
  assert.deepEqual(requests, [{ query: 'court index', site: 'any', time_range: 'year', language: 'en' }])
  const link = page.getByRole('link', { name: source.title })
  assert.equal(await link.getAttribute('href'), source.url)
  assert.equal(await link.getAttribute('target'), '_blank')
  assert.match(await link.getAttribute('rel'), /noreferrer/)
  await page.getByRole('button', { name: 'Show source 1' }).click()
  assert.equal(await page.locator('article mark').innerText(), 'index of decisions')
  await page.getByRole('button', { name: 'Copy with sources' }).click()
  await page.getByText('Summary and sources copied').waitFor()
  const copied = await page.evaluate(() => navigator.clipboard.readText())
  assert(copied.includes('[1]') && copied.includes(source.url) && !copied.includes(secret))
  for (const width of [1320, 360]) {
    await page.setViewportSize({ width, height: 840 })
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  }
  await page.getByRole('button', { name: /Filters ·/ }).click()
  await page.getByLabel('Time range').selectOption('day')
  await page.getByRole('button', { name: 'Hide filters' }).click()
  assert(await page.getByLabel('Time range').isHidden())
  for (const [q, status] of [['no model', 'AI summary is unavailable'], ['no results', 'No matching sources'], ['offline', 'Search unavailable']]) {
    await input.fill(q)
    await send.click()
    await page.getByText(status, { exact: false }).waitFor()
    assert.equal(await link.count(), q === 'no model' ? 1 : 0)
  }
  await page.getByRole('button', { name: 'Clear search' }).click()
  assert.equal(await input.inputValue(), '')
  await tab('Workspace')
  assert.equal(await page.locator('form textarea').inputValue(), secret)
  assert.deepEqual(errors, [])
  console.log('PASS · web research isolation, controls, citations, clipboard, fallback states and mobile layout')
} finally { await browser.close() }
