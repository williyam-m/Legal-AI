// Use a new case in a disposable seed. The practice and client have different device time zones.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'
import { base, workspaceSession } from './workspace.mjs'

const browser = await chromium.launch()
const errors = []
const day = n => new Date(Date.now() + n * 86400000).toISOString().slice(0, 10)
const instant = (n, time = '11:30') => day(n) + 'T' + time + ':00+05:30'
const button = (root, name) => root.getByRole('button', { name, exact: true })
async function fits(page, name) {
  assert(await page.evaluate(() => [document.documentElement, ...document.querySelectorAll('.modal,.hearing-row,.deadline-list')]
    .every(el => el.scrollWidth <= el.clientWidth + 1)), name + ' overflow')
  if (process.env.SHOTS) await page.screenshot({ path: process.env.SHOTS + '/' + name + '.png', animations: 'disabled' })
}

try {
  const law = await workspaceSession(browser, errors, 'karthik.subramanian', 1340, 'America/Los_Angeles')
  const client = await workspaceSession(browser, errors, 'ravi.kumar', 360, 'Asia/Tokyo')
  const page = law.page
  const dialog = page.getByRole('dialog')
  const matter = await law.post('/cases', { client_id: client.user.id, case_type: 'cheque_138',
    title: 'Hearing preparation ' + Date.now(), court_name: 'Chennai' }, 201)
  const path = '/cases/' + matter.id
  const hearing = await law.post(path + '/hearings', { purpose: 'Evidence', starts_at: instant(5), court_hall: '3' }, 201)
  const other = await law.post(path + '/hearings', { purpose: 'Arguments', starts_at: instant(12) }, 201)
  const task = (title, hearing_id, assignee = 'lawyer') => law.post(path + '/tasks',
    { title, assignee, due_at: instant(4), hearing_id }, 201)
  await task('Private notes', hearing.id)
  await task('Independent filing', null)
  await task('Later papers', other.id, 'client')
  await client.api(path + '/task-hearings', {}, 403)
  await client.api('/hearings/' + hearing.id, { method: 'PATCH', data: { starts_at: instant(8) } }, 403)
  await page.goto(base + '/lawyer' + path + '?tab=hearings')
  const row = page.locator('.hearing-entry').filter({ hasText: 'Evidence' })
  await button(row, 'Add task').click()
  await dialog.getByRole('tab', { name: 'Client' }).click()
  assert.equal(await dialog.getByLabel(/Prepare for/).inputValue(), hearing.id)
  await dialog.getByLabel(/What do you need/).fill('Confirm address')
  await dialog.getByRole('combobox', { name: 'Type', exact: true }).selectOption('other')
  await button(dialog, 'Set 24 hours before').click()
  await button(dialog, 'Send request').click()
  await button(row, '2 linked tasks').click()
  await row.getByText('Confirm address', { exact: true }).waitFor()
  await fits(page, 'hearing-list')
  await client.page.goto(base + '/client' + path)
  await button(client.page, 'Prepare me for the next hearing').click()
  const answer = client.page.locator('.inline-ai .ai-msg.bot')
  await answer.getByText(/Confirm address/).waitFor()
  assert.doesNotMatch(await answer.innerText(), /Private notes|Later papers|Independent filing/)
  await answer.getByRole('link', { name: 'Case hearings' }).click()
  const mobile = client.page.locator('.hearing-entry').filter({ hasText: 'Evidence' })
  await button(mobile, '1 linked task').click()
  await fits(client.page, 'mobile-hearing-list')
  await row.getByRole('button', { name: /^Update Evidence/ }).click()
  await dialog.getByLabel('Date', { exact: true }).fill(day(8))
  await button(dialog, 'Review preparation').click()
  const change = dialog.getByRole('checkbox', { name: /Confirm address/ })
  assert.equal(await dialog.getByRole('checkbox', { checked: true }).count(), 0)
  assert.doesNotMatch(await dialog.innerText(), /Independent filing|Later papers/)
  await change.check()
  const dueDate = dialog.getByLabel('Date', { exact: true })
  assert.equal(await dueDate.inputValue(), day(7))
  await dueDate.fill(day(9))
  assert(await button(dialog, 'Save hearing and 1 deadline').isDisabled())
  await dueDate.fill(day(7))
  await dialog.getByLabel('Time (IST)').fill('14:15')
  await fits(page, 'deadline-review')
  await page.setViewportSize({ width: 360, height: 800 })
  await fits(page, 'mobile-deadline-review')
  await button(dialog, 'Save hearing and 1 deadline').click()
  await dialog.waitFor({ state: 'hidden' })
  await mobile.getByText(/2:15 PM IST/).waitFor()
  assert.doesNotMatch(await client.page.locator('body').innerText(), /Private notes/)
  const after = await law.api(path)
  for (const t of after.tasks) {
    assert.equal(Date.parse(t.due_at), Date.parse(t.title === 'Confirm address' ? instant(7, '14:15') : instant(4)))
  }
  await row.getByRole('button', { name: /^Update Evidence/ }).click()
  await dialog.getByRole('tab', { name: 'Adjourned' }).click()
  await dialog.getByLabel('Date', { exact: true }).fill(day(10))
  assert(await button(dialog, 'Review preparation').isDisabled())
  await dialog.getByLabel('Time (IST)').fill('12:30')
  await dialog.getByLabel('Listed for').fill('Cross-examination')
  await button(dialog, 'Review preparation').click()
  await button(dialog, 'Save hearing').click()
  await dialog.waitFor({ state: 'hidden' })
  const follow = page.locator('.hearing-entry').filter({ hasText: 'Cross-examination' })
  await button(follow, '2 linked tasks').waitFor()
  await button(page, 'Toggle dark mode').click()
  await fits(page, 'mobile-adjournment')
  const final = await client.api(path)
  assert.equal(final.tasks.find(t => t.title === 'Confirm address').hearing_id, final.next_hearing.id)
  assert.equal(Date.parse(final.next_hearing.starts_at), Date.parse(instant(10, '12:30')))

  // Another session updates the listing while the practice is recording the outcome.
  await follow.getByRole('button', { name: /^Update Cross-examination/ }).click()
  await dialog.getByRole('tab', { name: 'Heard' }).click()
  const notes = dialog.getByLabel(/Notes on what happened/)
  await notes.fill('Draft to retain after a conflict')
  await button(dialog, 'Review preparation').click()
  const editor = await workspaceSession(browser, errors, 'karthik.subramanian', 1200, 'Asia/Kolkata')
  await editor.api('/hearings/' + final.next_hearing.id, {
    method: 'PATCH', data: { expected_revision: final.next_hearing.revision, court_hall: '19' },
  })
  await button(dialog, 'Save hearing').click()
  await dialog.getByRole('alert').filter({ hasText: 'No changes saved' }).waitFor()
  assert.equal(await notes.inputValue(), 'Draft to retain after a conflict')
  assert(await button(dialog, 'Review preparation').isDisabled())
  await button(dialog, 'Cancel').click()
  await follow.getByText(/Hall 19/).waitFor()
  const latest = (await law.api(path)).next_hearing
  assert.equal(latest.id, final.next_hearing.id)
  assert.equal(latest.status, 'scheduled')
  assert(!latest.outcome_notes)

  // Keep the task list open while a second session moves, then cancels, the selected listing.
  const short = await law.post(path + '/hearings', { purpose: 'Mention', starts_at: instant(1, '08:15') }, 201)
  await page.goto(base + '/lawyer/tasks?view=hearings')
  const listing = page.locator('.prep-row').filter({ hasText: matter.title }).filter({ hasText: 'Mention' })
  await listing.getByRole('button', { name: /open task/ }).click()
  const selected = page.getByRole('button').filter({ hasText: matter.title })
  await selected.filter({ hasText: '8:15 AM IST' }).waitFor()
  const moved = await editor.api('/hearings/' + short.id, {
    method: 'PATCH', data: { expected_revision: short.revision, starts_at: instant(1, '09:45') },
  })
  await selected.filter({ hasText: '9:45 AM IST' }).waitFor()
  await editor.api('/hearings/' + short.id, {
    method: 'PATCH', data: { expected_revision: moved.revision, status: 'cancelled' },
  })
  await button(page, 'Review upcoming hearings').waitFor()
  assert(await button(page, 'Add task').isDisabled())
  assert.deepEqual(errors, [])
  console.log('PASS · hearing links, grounded answers, selective changes, live client deadlines, adjournment, conflicts and mobile layout')
} finally {
  await browser.close()
}
