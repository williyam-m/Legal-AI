// Integration checks for a local, disposable seeded stack.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const base = process.env.BASE || 'http://localhost:5181'
assert(['localhost', '127.0.0.1'].includes(new URL(base).hostname))
const password = process.env.DEMO_PASSWORD || 'Demo@1234'
const browser = await chromium.launch()
const errors = []
const token = Date.now()
const button = (page, name) => page.getByRole('button', { name, exact: true })
const shots = process.env.SHOTS
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))

async function session(email, width) {
  const page = await browser.newPage({ viewport: { width, height: 900 } })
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

async function ready(who, path, status) {
  for (let i = 0; i < 80; i++) {
    const result = await who.api(path)
    if (result.status === status) return result
    assert.notEqual(result.status, 'failed', result.error)
    await delay(500)
  }
  throw Error('Processing timed out for ' + path)
}

async function fits(page, name) {
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth+1), name+' overflow')
  if (shots) await page.screenshot({ animations: 'disabled', path: shots + '/' + name + '.png' })
}

try {
  const law = await session('karthik.subramanian', 1320)
  const client = await session('ravi.kumar', 375)
  const cid = (await law.api('/cases')).find(c => c.title.includes('Suresh Traders')).id
  const page = law.page
  await client.post('/cases/board', {}, 403)
  await page.goto(base + '/lawyer/cases')
  await page.getByRole('tab', { name: 'Stage board' }).click()
  await page.getByLabel('Search board').fill('Suresh Traders')
  const card = page.locator('.board-lane article').filter({ hasText: 'Suresh Traders' })
  await button(card, 'Follow up').waitFor()
  await fits(page, 'board')
  await page.setViewportSize({ width: 360, height: 800 })
  await fits(page, 'mobile-board')
  await page.setViewportSize({ width: 1320, height: 900 })
  await button(card, 'Next stage').click()
  await button(page, 'Update & notify client').waitFor()
  await page.keyboard.press('Escape')
  await button(card, 'Follow up').click()
  await page.getByLabel('Task title').waitFor()
  await page.keyboard.press('Escape')
  await page.goto(base + '/lawyer/review')
  await page.getByRole('tab', { name: 'Consistency' }).click()
  await button(page, 'Paste text').click()
  for (const name of ['First', 'Second']) {
    await page.getByPlaceholder('Name (e.g. Counterparty draft)').fill(name)
    await page.getByPlaceholder('Paste the text here').fill('1. "Period" means the ' + name + ' year.\n2. Period follows clause 9.')
    await button(page, 'Use this text').click()
  }
  await button(page, 'Check consistency').click()
  await page.getByRole('heading', { name: 'Different definition wording · Period' }).waitFor()
  await fits(page, 'consistency')
  const citation = `Test source ${token}`
  const pub = { kind: 'judgment', citation, title: 'Fictional test material', as_of: '2025-01-12',
    jurisdiction: 'Test', body: 'This record is for checking the exact phrase in the test.', source_url: 'https://example.org/test' }
  const batch = await law.post('/authorities/import', { sources: [pub] }, 201)
  assert.equal(batch.ids.length, 1)
  await client.api('/authorities', {}, 403)
  await page.goto(base + '/lawyer/authorities')
  await page.getByLabel('Search library').fill(citation)
  await page.locator('.record-entry').filter({ hasText: citation }).click()
  await page.getByText(pub.body).waitFor()
  await page.keyboard.press('Escape')
  await page.getByRole('tab', { name: 'Citation check' }).click()
  await button(page, 'Paste text').click()
  await page.getByPlaceholder('Paste the text here').fill(`[[${citation}]] "the exact phrase"`)
  await button(page, 'Use this text').click()
  await button(page, 'Check citations').click()
  await page.getByText('Exact wording', { exact: true }).waitFor()
  await fits(page, 'citations')
  const [download] = await Promise.all([page.waitForEvent('download'), button(page, 'Recheck & export Word').click()])
  assert.equal(download.suggestedFilename(), 'citation-review.docx')
  await page.getByRole('tab', { name: 'Compare', exact: true }).click()
  await page.getByLabel('Issue or keywords').fill('exact phrase')
  await page.getByLabel('Jurisdictions').fill('Test\nSample')
  await button(page, 'Compare sources').click()
  await page.getByText('No matching publication in the practice library.').waitFor()
  await page.getByRole('tab', { name: 'Saved topics' }).click()
  const query = 'fictional topic ' + token
  await page.getByLabel('Topic keywords').fill(query)
  await button(page, 'Follow topic').click()
  await button(page.locator('.row').filter({ has: button(page, query) }).last(), 'Unfollow').click()
  await button(page, query).waitFor({ state: 'hidden' })
  await law.api('/authorities/' + batch.ids[0], { method: 'DELETE' }, 204)

  const pdfPage = await browser.newPage()
  await pdfPage.setContent('<p>Respond by 18 January 2032. Payment was received. This exhibit is for a review test only.</p>')
  const file = { name: `Exhibit-${token}.pdf`, mimeType: 'application/pdf', buffer: await pdfPage.pdf() }
  await pdfPage.close()
  const doc = await law.api('/documents', { method: 'POST', multipart: { file, case_id: cid, visibility: 'internal' } }, 201)
  await ready(law, '/documents/' + doc.id, 'ready')
  await client.post(`/cases/${cid}/evidence`, { documents: [doc.id] }, 403)
  await page.goto(base + '/lawyer/cases/' + cid + '?tab=evidence')
  await page.getByRole('checkbox', { name: new RegExp(file.name) }).check()
  await button(page, 'Review evidence').click()
  await button(page, 'Review deadline').click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Responsible member').selectOption(law.user.id)
  await dialog.getByLabel('Due time').fill('14:00')
  await button(dialog, 'Add task').click()
  await dialog.waitFor({ state: 'hidden' })
  const mine = await law.post('/tasks/search', { q: file.name, assignee: 'mine' })
  assert.equal(mine.items[0].owner_id, law.user.id)
  assert.equal(mine.items[0].document_id, doc.id)
  await page.getByRole('tab', { name: 'Paper book' }).click()
  await page.getByRole('checkbox', { name: new RegExp(file.name) }).check()
  await page.getByPlaceholder(/Page 2/).fill('Page 2 “Payment was received”')
  await button(page, 'Build index & check').click()
  await page.getByText('Exact wording on page', { exact: true }).waitFor()
  await fits(page, 'paper-book')
  const [book] = await Promise.all([page.waitForEvent('download'), button(page, 'Download paper book').click()])
  assert.equal(book.suggestedFilename(), 'paper-book.pdf')
  await page.setViewportSize({ width: 360, height: 800 })
  await fits(page, 'mobile-paper-book')
  await page.getByRole('tab', { name: 'Hearing plan' }).click()
  const proof = '/cases/' + cid + '/proof'
  await client.api(proof, {}, 403)
  await button(page, 'Add issue').click()
  const issue = 'Receipt of payment ' + token
  await dialog.getByLabel('Fact or issue to establish').fill(issue)
  await dialog.getByLabel('Witness', { exact: true }).fill('Recipient')
  await dialog.getByLabel('Witness questions').fill('Which account received the transfer?')
  await dialog.getByLabel('Case file').selectOption(doc.id)
  await dialog.getByLabel('Find words in file').fill('Payment')
  await button(dialog, 'Find passages').click()
  await button(dialog, 'Supports issue').click()
  await button(dialog, 'Save issue').click()
  await dialog.waitFor({ state: 'hidden' })
  const note = page.locator('article').filter({ hasText: issue })
  await note.getByText('Witness · Recipient').waitFor()
  await note.scrollIntoViewIfNeeded()
  await fits(page, 'mobile-plan')
  const [plan] = await Promise.all([page.waitForEvent('download'), button(page, 'Full plan').click()])
  assert.equal(plan.suggestedFilename(), 'hearing-plan.docx')
  await button(note, 'Remove').click()
  await button(dialog, 'Confirm').click()
  await note.waitFor({ state: 'hidden' })
  await law.api('/tasks/' + mine.items[0].id, { method: 'DELETE' }, 204)
  await law.api('/documents/' + doc.id, { method: 'DELETE' }, 204)

  const title = 'Review invoice ' + token
  const request = await law.post('/cases/' + cid + '/tasks', { kind: 'document', assignee: 'client', title, expected_type: 'invoice' }, 201)
  const invoice = await client.api('/documents', { method: 'POST', multipart: { task_id: request.id, case_id: cid,
    file: { name: 'invoice.txt', mimeType: 'text/plain', buffer: Buffer.from('Invoice No 1050 for delivery of paper. Total INR 12.') } } }, 201)
  await ready(law, '/documents/' + invoice.id, 'ready')
  await page.goto(base + '/lawyer/tasks')
  await page.getByLabel('Search tasks').fill(title)
  await button(page.locator('li').filter({ hasText: title }), 'Review file').click()
  await fits(page, 'mobile-review')
  await button(dialog, 'Accept file').click()
  await dialog.waitFor({ state: 'hidden' })
  assert.equal((await law.post('/tasks/search', { q: title, view: 'done' })).items[0].document_id, invoice.id)

  const draft = await law.post('/drafts', {
    case_id: cid, template_key: 'engagement_letter', answers: {
      lawyer_office: 'Office', lawyer_name: 'Test lawyer', matter: 'Sample engagement', client_name: 'Client',
      services: 'Prepare a test document', fees: 'No fees', client_actions: 'Review the document', contact: 'In the application',
    },
  }, 201)
  const path = '/drafts/' + draft.id
  const done = await ready(law, path, 'draft')
  assert.equal(done.open_blanks, 0)
  await law.post(path + '/share', { version: done.version, request_signature: true })
  await client.post(path + '/respond', { version: done.version, decision: 'approve' }, 400)
  await client.page.goto(base + '/client' + path)
  await button(client.page, 'Sign version').click()
  await client.page.getByLabel('Full name on your account').fill(client.user.full_name)
  await client.page.getByLabel('Account password').fill(password)
  await client.page.getByRole('checkbox', { name: /intent|intend/ }).check()
  await fits(client.page, 'mobile-sign')
  await button(client.page, 'Confirm signature').click()
  await button(client.page, 'Signed copy').waitFor()
  const signed = await law.api(path)
  assert(signed.signature_id)
  await law.api(path, { method: 'PATCH', data: { body: 'Private revised draft.' } })
  await client.api(path, {}, 404)
  const copy = await client.api(`/signatures/${signed.signature_id}/export`)
  assert.equal(copy.subarray(0, 2).toString(), 'PK')
  const original = await client.api('/signatures/' + signed.signature_id + '/export?original=true')
  assert.equal(original.body, done.body)
  assert.equal(original.version, done.version)

  await law.api(path, { method: 'DELETE' }, 204)
  const archived = await client.api('/signatures/' + signed.signature_id + '/export?original=true')
  assert.equal(archived.draft_id, draft.id)
  assert.equal(archived.body, done.body)

  const court = '/cases/' + cid + '/court-records'
  const previous = (await law.api('/cases/' + cid)).cnr_number
  const cnr = 'TEST123456789012'
  await law.api('/cases/' + cid, { method: 'PATCH', data: { cnr_number: cnr } })
  try {
    await client.api(court, {}, 403)
    await page.goto(base + '/lawyer/cases/' + cid + '?tab=hearings')
    await button(page, 'Import records').click()
    const order = { reference: 'ORDER-' + token, issued: '2025-01-01', source_url: 'https://example.org/record',
      summary: 'Review updated directions', next_hearing: '2030-05-15' }
    await dialog.locator('input[type=file]').setInputFiles({ name: 'orders.json', mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify({ cnr, records: [order, order] })) })
    const record = page.locator('article').filter({ hasText: order.reference })
    await button(record, 'Review hearing').click()
    await dialog.getByLabel('Time (IST)').fill('11:00')
    await fits(page, 'mobile-court')
    await page.keyboard.press('Escape')
    await button(record, 'Record privately').click()
    await record.getByText(/Recorded ·/).waitFor()
    assert.equal((await law.api(court)).items.filter(r => r.reference === order.reference).length, 1)
  } finally {
    await law.api('/cases/' + cid, { method: 'PATCH', data: { cnr_number: previous } })
  }

  const fees = '/cases/' + cid + '/billing'
  await client.post(fees + '/entries', {}, 403)
  await page.goto(base + '/lawyer/cases/' + cid + '?tab=billing')
  await button(page, 'Add work').click()
  const narrative = 'Review of exhibits ' + token
  await dialog.getByLabel('Description').fill(narrative)
  await dialog.getByLabel('Minutes').fill('30')
  await dialog.getByLabel(/Hourly rate/).fill('2000.50')
  await button(dialog, 'Save entry').click()
  await page.getByRole('checkbox', { name: new RegExp(narrative) }).check()
  assert.equal((await client.api(fees)).entries, undefined)
  await button(page, 'Review invoice').click()
  const bill = 'F-' + token
  await dialog.getByLabel('Invoice number').fill(bill)
  await dialog.getByLabel('Due date').fill(new Date(Date.now() + 7 * 86400000).toISOString().slice(0, 10))
  await fits(page, 'mobile-invoice-preview')
  await button(dialog, 'Issue to client').click()
  await dialog.waitFor({ state: 'hidden' })
  const row = page.locator('.fee-row').filter({ hasText: bill })
  await button(row, 'View invoice').click()
  await button(dialog, 'Record payment').click()
  const payment = page.getByRole('dialog', { name: 'Record payment' })
  await payment.getByLabel('Received (₹)').fill('250')
  await payment.getByLabel('Receipt reference').fill('RECEIPT-' + token)
  await button(payment, 'Record payment').click()
  await payment.waitFor({ state: 'hidden' })
  const issued = (await client.api(fees)).invoices.find(i => i.number === bill)
  assert.equal(issued.outstanding, 75025)
  await client.page.goto(base + '/client/cases/' + cid + '?tab=billing')
  await button(client.page.locator('.fee-row').filter({ hasText: bill }), 'View invoice').click()
  await client.page.getByText('RECEIPT-' + token, { exact: true }).waitFor()
  await fits(client.page, 'mobile-invoice')
  const [statement] = await Promise.all([client.page.waitForEvent('download'), button(client.page, 'Download Word').click()])
  assert.equal(statement.suggestedFilename(), 'invoice.docx')
  assert.deepEqual(errors, [])
  console.log('PASS · board, agreements, library, topics, comparisons, citation review, evidence, deadline ownership, paper book, hearing plan, file review, signing, private revisions, invoices and receipts')
} finally {
  await browser.close()
}
