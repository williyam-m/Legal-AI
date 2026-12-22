// Start a separate preview of the early-access production build. The RPC never leaves Playwright.
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
import { setTimeout as delay } from 'node:timers/promises'

const dir = await mkdtemp(join(tmpdir(), 'legalai-preview-'))
const port = Number(process.env.PREVIEW_PORT || 5193)
const origin = `http://127.0.0.1:${port}`
const vite = (...args) => spawn(process.execPath, ['node_modules/vite/bin/vite.js', ...args], {
  cwd: new URL('../frontend/', import.meta.url),
  env: { ...process.env, VITE_EARLY_ACCESS_MODE: 'true', VITE_SUPABASE_URL: 'https://test.invalid', VITE_SUPABASE_PUBLISHABLE_KEY: 'local-only' },
  stdio: ['ignore', 'ignore', 'inherit'],
})
let preview
let browser
try {
  const [code] = await once(vite('build', '--emptyOutDir', '--outDir', dir), 'exit')
  assert.equal(code, 0)
  preview = vite('preview', '--host', '127.0.0.1', '--strictPort', '--port', String(port), '--outDir', dir)
  for (let i = 0; i < 80; i++) {
    assert.equal(preview.exitCode, null, 'preview server stopped')
    if (await fetch(origin).then((r) => r.ok).catch(() => false)) break
    await delay(125)
  }
  browser = await chromium.launch()
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  const errors = []
  const requests = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/*', async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.origin === origin && !url.pathname.startsWith('/api/')) return route.continue()
    if (url.href === 'https://test.invalid/rest/v1/rpc/join_early_access') {
      requests.push(req.postDataJSON())
      return route.fulfill({ status: 204, headers: { 'access-control-allow-origin': origin } })
    }
    errors.push(url.pathname)
    return route.abort()
  })
  await page.goto(origin + '/lawyer/tasks')
  await page.waitForURL('**/early-access?role=lawyer')
  assert.equal(await page.getByRole('radio', { name: /Lawyer/ }).getAttribute('aria-checked'), 'true')
  await page.getByLabel('Name', { exact: true }).fill('Test advocate')
  await page.getByLabel('Email address').fill('TEST@example.org')
  await page.locator('form button[type=submit], form button:not([type])').click()
  await page.getByRole('status').getByText(/signed up/).waitFor()
  assert.deepEqual(requests, [{ p_name: 'Test advocate', p_email: 'test@example.org', p_user_type: 'lawyer' }])
  await page.goto(origin + '/client/guides')
  await page.getByPlaceholder('Search guides').fill('bail')
  await page.locator('.card-link').filter({ hasText: /bail/i }).first().click()
  await page.waitForURL('**/guides/*')
  await page.locator('.prose').waitFor()
  assert.deepEqual(errors, [])
  console.log('PASS · early-access build, role redirect, mocked sign-up and static guides')
} finally {
  await browser?.close()
  preview?.kill()
  await rm(dir, { recursive: true, force: true })
}
