// Transient refresh errors should not destroy a valid session. Tabs share one rotating cookie.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'

const base = process.env.BASE || 'http://localhost:5181'
const browser = await chromium.launch()
try {
  const ctx = await browser.newContext()
  const page = await ctx.newPage()
  await page.goto(base + '/signin')
  await page.fill('input[type=email]', 'ravi.kumar@demo.legalai.in')
  await page.fill('input[type=password]', process.env.DEMO_PASSWORD || 'Demo@1234')
  await page.click('button:has-text("Sign in")')
  await page.waitForURL('**/client')
  await page.route('**/api/auth/refresh', (route) => route.fulfill({
    status: 429, json: { error: { code: 'rate_limited', message: 'Please wait and retry.' } },
  }), { times: 1 })
  await page.goto(base + '/client/tasks')
  await page.getByText('Please wait and retry.').waitFor()
  assert.equal(await page.evaluate(() => localStorage.getItem('legalai.session')), '1')
  await page.getByRole('button', { name: 'Try again' }).click()
  await page.locator('.task-counts').waitFor()
  const other = await ctx.newPage()
  const statuses = []
  ctx.on('response', (r) => { if (r.url().endsWith('/api/auth/refresh')) statuses.push(r.status()) })
  await Promise.all([page.reload(), other.goto(base + '/client/tasks')])
  await Promise.all([page, other].map((tab) => tab.locator('.task-counts').waitFor()))
  assert.deepEqual(statuses, [200, 200])
  await ctx.clearCookies()
  await page.reload()
  await page.waitForURL('**/signin?next=*')
  assert.equal(await page.evaluate(() => localStorage.getItem('legalai.session')), null)
  console.log('PASS · session recovery, simultaneous tabs and expired cookie')
} finally {
  await browser.close()
}
