import assert from 'node:assert/strict'

export const base = process.env.BASE || 'http://localhost:5181'
assert(['localhost', '127.0.0.1'].includes(new URL(base).hostname))
export const password = process.env.DEMO_PASSWORD || 'Demo@1234'

export async function workspaceSession(browser, errors, email, width, timezoneId) {
  const page = await browser.newPage({ viewport: { width, height: 900 }, timezoneId })
  page.setDefaultTimeout(18000)
  page.on('pageerror', e => errors.push(e.message))
  const res = await page.request.post(base + '/api/auth/login', { data: { email: email + '@demo.legalai.in', password } })
  assert.equal(res.status(), 200)
  const auth = await res.json()
  await page.addInitScript(() => localStorage.setItem('legalai.session', '1'))
  const api = async (path, options = {}, status = 200) => {
    const r = await page.request.fetch(base + '/api' + path, {
      ...options, headers: { Authorization: 'Bearer ' + auth.access_token },
    })
    assert.equal(r.status(), status, path + ' · ' + r.status())
    if (status >= 400 || status === 204) return
    return r.headers()['content-type'].includes('json') ? r.json() : r.body()
  }
  return { page, api, user: auth.user, post: (path, data, status) => api(path, { method: 'POST', data }, status) }
}
