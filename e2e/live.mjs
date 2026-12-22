// Two real browsers: live chat, a peer-to-peer voice call, a video call with screen sharing and live
// transcript, and an assistant-answered call.
import { chromium } from 'playwright'

const BASE = process.env.BASE || 'http://localhost:5181'
const problems = []
const relayOnly = process.env.RELAY_ONLY === '1'
const ok = (m) => console.log('ok   ', m)
const fail = (m) => { problems.push(m); console.log('FAIL ', m) }

// SPOKEN=/path/question.wav makes the fake microphone say that recording (16 kHz WAV, leading silence
// so the greeting finishes first), to test live speech on the assistant call end to end.
const micArgs = process.env.SPOKEN ? [`--use-file-for-fake-audio-capture=${process.env.SPOKEN}`] : []
const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--auto-select-desktop-capture-source=Entire screen', '--autoplay-policy=no-user-gesture-required', ...micArgs] })
async function session(email) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 820 }, permissions: ['microphone', 'camera'] })
  const page = await ctx.newPage()
  // Keep a small failure trace without recording SDP, ICE addresses, media or client content.
  await page.addInitScript((forceRelay) => {
    window.callStates = []
    const NativePeer = window.RTCPeerConnection
    window.RTCPeerConnection = class extends NativePeer {
      constructor(config) {
        super(forceRelay ? { ...config, iceTransportPolicy: 'relay' } : config)
        if (forceRelay) window.currentPeer = this
        const trace = []
        window.callStates.push(trace)
        for (const [event, prop] of [['iceconnectionstatechange', 'iceConnectionState'], ['signalingstatechange', 'signalingState'], ['connectionstatechange', 'connectionState']]) {
          this.addEventListener(event, () => trace.push(prop + '=' + this[prop]))
        }
        this.addEventListener('icecandidate', (event) => { if (event.candidate) trace.push('local=' + event.candidate.type) })
      }
      async addIceCandidate(candidate) {
        const trace = window.callStates.at(-1)
        try {
          await super.addIceCandidate(candidate)
          trace.push('received candidate')
        } catch (err) { trace.push(err.name); throw err }
      }
    }
  }, relayOnly)
  page.on('pageerror', (e) => fail(`[${email}] pageerror ${e.message}`))
  page.on('console', (m) => { if (m.type() === 'error') console.log(`[${email}] console: ${m.text().slice(0, 300)}`) })
  await page.goto(`${BASE}/signin`)
  await page.fill('input[type=email]', email)
  await page.fill('input[type=password]', 'Demo@1234')
  await page.click('button:has-text("Sign in")')
  await page.waitForURL(/\/(lawyer|client)/)
  return page
}

async function verifyRelay(page, media) {
  if (!relayOnly) return
  const relayed = await page.evaluate(async () => {
    const report = await window.currentPeer.getStats()
    const transport = [...report.values()].find((v) => v.type === 'transport' && v.selectedCandidatePairId)
    const pair = report.get(transport?.selectedCandidatePairId)
    return report.get(pair?.localCandidateId)?.candidateType === 'relay'
  })
  if (!relayed) throw new Error(media + ' did not use a TURN relay')
  ok(media + ' used the TURN relay')
}

try {
  const lawyer = await session('karthik.subramanian@demo.legalai.in')
  const client = await session('ravi.kumar@demo.legalai.in')
  // lawyer is online and available -> humans talk directly
  await lawyer.goto(`${BASE}/lawyer`); await lawyer.click('.segmented button:has-text("Available")')
  await lawyer.goto(`${BASE}/lawyer/messages`); await lawyer.waitForSelector('.thread-head')
  await client.goto(`${BASE}/client/messages`); await client.waitForSelector('.thread-head')
  await client.waitForSelector('.thread-head:has-text("Online")', { timeout: 15000 }).then(() => ok('presence: client sees lawyer online')).catch(() => fail('presence not shown'))

  const text = `Live test ${Date.now()}`
  await client.fill('.composer textarea', text); await client.keyboard.press('Enter')
  await lawyer.waitForSelector(`.bubble:has-text("${text}")`, { timeout: 10000 }).then(() => ok('lawyer received message live')).catch(() => fail('message not delivered live'))
  await client.waitForSelector('.bubble-meta:has-text("Seen")', { timeout: 10000 }).then(() => ok('read receipt')).catch(() => fail('no read receipt'))
  await lawyer.fill('.composer textarea', 'Got it, Ravi.'); await lawyer.keyboard.press('Enter')
  await client.waitForSelector('.bubble:has-text("Got it, Ravi.")', { timeout: 10000 }).then(() => ok('client received reply live')).catch(() => fail('reply not delivered'))

  // peer-to-peer call: client -> lawyer
  await client.click('button[aria-label="Call"]')
  await lawyer.waitForSelector('.incoming-card', { timeout: 15000 }).then(() => ok('incoming call shown')).catch(() => fail('no incoming call'))
  await lawyer.click('.incoming-card button:has-text("Answer")')
  const live = async (p) => p.waitForFunction(() => /\d+:\d\d/.test(document.querySelector('.call-overlay .state')?.textContent || ''), null, { timeout: 30000 })
  const callState = (p) => p.evaluate(() => JSON.stringify({
    status: document.querySelector('.call-overlay .state')?.textContent || 'no active call',
    states: window.callStates.at(-1),
  }))
  await Promise.all([live(client), live(lawyer)]).then(() => ok('peer-to-peer audio connected'))
    .catch(async () => fail(`call did not connect (lawyer: ${await callState(lawyer)} | client: ${await callState(client)})`))
  await verifyRelay(client, 'Audio')
  await client.waitForTimeout(3000)
  // The thread may also hold voice-note players, so look for the element carrying the call's stream.
  const stats = await lawyer.evaluate(() => [...document.querySelectorAll('audio')].some((a) => a.srcObject && a.srcObject.getAudioTracks().length))
  stats ? ok('remote audio track playing') : fail('no remote audio')
  await lawyer.click('button[aria-label="End call"]')
  await client.waitForFunction(() => !document.querySelector('.call-overlay'), null, { timeout: 15000 }).then(() => ok('hang-up reaches the other side')).catch(() => fail('call did not end for client'))

  // video call: lawyer -> client, with camera both ways, screen sharing and the live transcript
  await lawyer.click('button[aria-label="Video call"]')
  await client.waitForSelector('.incoming-card:has-text("video call")', { timeout: 15000 }).then(() => ok('incoming video call shown')).catch(() => fail('no incoming video call'))
  await client.click('.incoming-card button:has-text("Answer")')
  await Promise.all([live(client), live(lawyer)]).then(() => ok('video call connected')).catch(async () => {
    throw new Error(`Video call did not connect (lawyer: ${await callState(lawyer)} | client: ${await callState(client)})`)
  })
  await verifyRelay(lawyer, 'Video')
  const remoteVideo = (p) => p.waitForFunction(() => {
    const v = document.querySelector('.call-overlay video.from-peer')
    return v && v.srcObject && v.srcObject.getVideoTracks().some((t) => t.readyState === 'live') && v.videoWidth > 0
  }, null, { timeout: 20000 })
  await Promise.all([remoteVideo(client), remoteVideo(lawyer)]).then(() => ok('both sides see each other on camera')).catch(() => fail('remote video not shown'))
  await lawyer.waitForSelector('.call-rec:has-text("Transcribing")', { timeout: 15000 }).then(() => ok('transcript indicator shown')).catch(() => fail('transcription not running'))
  await lawyer.waitForSelector('.call-badges .call-rec:has-text("Encrypted")', { timeout: 10000 }).catch(() => {})
  const badges = await lawyer.evaluate(() => {
    const els = [...document.querySelectorAll('.call-overlay .call-badges .call-rec')]
    const boxes = els.map((e) => e.getBoundingClientRect())
    return { texts: els.map((e) => e.textContent.trim()), centers: boxes.map((b) => Math.round(b.top + b.height / 2)), lefts: boxes.map((b) => Math.round(b.left)) }
  })
  if (badges.texts.some((t) => /case file/i.test(t))) fail(`call badge still mentions the case file: ${badges.texts}`)
  else if (badges.texts.length === 2 && Math.abs(badges.centers[0] - badges.centers[1]) <= 1) ok(`call badges aligned on one line (${badges.texts.join(' | ')})`)
  else fail(`call badges misaligned ${JSON.stringify(badges)}`)
  await lawyer.screenshot({ path: process.env.SHOTS ? process.env.SHOTS + '/call-badges.png' : new URL('./shots/call-badges.png', import.meta.url).pathname })
  // Screen sharing (Chromium's fake capture picks a screen without a prompt)
  await lawyer.click('button[aria-label="Share screen"]')
  await client.waitForSelector('.call-overlay .state:has-text("sharing their screen")', { timeout: 15000 }).then(() => ok('client sees the shared screen')).catch(() => fail('screen share not received'))
  await lawyer.click('button[aria-label="Stop sharing"]')
  await client.waitForFunction(() => !/sharing their screen/.test(document.querySelector('.call-overlay .state')?.textContent || ''), null, { timeout: 15000 })
    .then(() => ok('screen share stopped, camera back')).catch(() => fail('screen share did not stop'))
  if (process.env.SPOKEN) {
    await lawyer.waitForSelector('.call-cc-line', { timeout: 60000 }).then(() => ok('live caption from the transcript')).catch(() => fail('no live caption'))
  }
  // Live transcript sits at the bottom, just above the controls, and can be dragged.
  await lawyer.evaluate(() => { // a sample line, so the dock has something to show without real speech
    const cc = document.querySelector('.call-cc'); if (!cc) return
    cc.classList.remove('empty')
    if (!cc.children.length) cc.insertAdjacentHTML('beforeend', '<div class="call-cc-line"><b>Test</b><span>sample caption</span></div>')
  })
  const dock = await lawyer.evaluate(() => {
    const cc = document.querySelector('.call-cc')?.getBoundingClientRect()
    const actions = document.querySelector('.call-overlay .call-actions')?.getBoundingClientRect()
    return cc && actions ? { ccBottom: cc.bottom, ccTop: cc.top, actionsTop: actions.top, vh: innerHeight, x: cc.x + cc.width / 2, y: cc.y + cc.height / 2 } : null
  })
  if (!dock) fail('transcript dock not rendered')
  else if (dock.ccBottom <= dock.actionsTop + 1 && dock.ccTop > dock.vh / 2) ok('transcript docked above the call controls')
  else fail(`transcript not at the bottom: ${JSON.stringify(dock)}`)
  if (dock) {
    await lawyer.mouse.move(dock.x, dock.y); await lawyer.mouse.down()
    await lawyer.mouse.move(dock.x - 120, dock.y - 200, { steps: 8 }); await lawyer.mouse.up()
    const moved = await lawyer.evaluate(() => document.querySelector('.call-cc')?.getBoundingClientRect().top)
    moved < dock.ccTop - 150 ? ok('transcript can be dragged') : fail(`transcript did not move (${dock.ccTop} -> ${moved})`)
  }
  // Minimise to a floating card and back; the call keeps running.
  await lawyer.click('button[aria-label="Minimise call"]')
  await lawyer.waitForSelector('.call-mini', { timeout: 5000 }).then(() => ok('call minimised to a floating card')).catch(() => fail('minimise did not work'))
  const miniOk = await lawyer.evaluate(() => !document.querySelector('.call-overlay') && !!document.querySelector('.call-mini video.from-peer'))
  miniOk ? ok('minimised card shows the other side\'s video') : fail('minimised card missing video')
  await lawyer.click('button[aria-label="Expand call"]')
  await lawyer.waitForSelector('.call-overlay video.from-peer', { timeout: 5000 }).then(() => ok('call expanded again')).catch(() => fail('expand did not restore the call'))
  // Document Picture-in-Picture (when the browser offers it): the call moves into a pop-out window.
  if (await lawyer.evaluate(() => 'documentPictureInPicture' in window)) {
    await lawyer.click('.call-corner button[aria-label="Pop out"]')
    const pip = await lawyer.waitForFunction(() => {
      const w = window.documentPictureInPicture?.window
      return w && w.document.querySelector('.call-mini.pip') && document.querySelector('.call-pill')
    }, null, { timeout: 8000 }).then(() => true).catch(() => false)
    if (pip) {
      ok('call popped out to picture-in-picture')
      await lawyer.click('.call-pill')
      await lawyer.waitForSelector('.call-overlay', { timeout: 5000 }).then(() => ok('back to the tab from picture-in-picture')).catch(() => fail('could not return from picture-in-picture'))
    } else console.log('skip  document picture-in-picture not available in this browser mode')
  } else console.log('skip  document picture-in-picture not supported here')
  await lawyer.click('button[aria-label="Turn camera off"]')
  await client.waitForFunction(() => !document.querySelector('.call-overlay video.from-peer'), null, { timeout: 15000 })
    .then(() => ok('camera off reaches the other side')).catch(() => fail('camera off not reflected'))
  await client.click('button[aria-label="End call"]')
  await lawyer.waitForFunction(() => !document.querySelector('.call-overlay'), null, { timeout: 15000 }).then(() => ok('video call ended for both')).catch(() => fail('video call did not end'))
  await lawyer.goto(`${BASE}/lawyer/calls`)
  await lawyer.waitForFunction(() => /video call/.test(document.querySelector('.page')?.textContent || ''), null, { timeout: 10000 })
    .then(() => ok('video call in the call log')).catch(() => fail('video call missing from the log'))
  await lawyer.goto(`${BASE}/lawyer/messages`); await lawyer.waitForSelector('.thread-head')

  // lawyer goes "In court" -> assistant takes the call
  await lawyer.goto(`${BASE}/lawyer`); await lawyer.click('.segmented button:has-text("In court")'); await lawyer.waitForTimeout(800)
  await client.reload(); await client.waitForSelector('.thread-head')
  let micFrames = 0
  client.on('websocket', ws => {
    if (new URL(ws.url()).pathname.endsWith('/live')) {
      ws.on('framesent', frame => { if (typeof frame.payload !== 'string') micFrames++ })
    }
  })
  await client.click('button[aria-label="Call"]')
  await client.waitForSelector('.call-overlay .who', { timeout: 15000 })
  // Captions are a single line that follows the speaker; collect everything it shows.
  await client.evaluate(() => {
    window.__captions = []
    setInterval(() => {
      const el = document.querySelector('.call-caption')
      if (!el) return
      const t = el.textContent.trim()
      const who = el.classList.contains('me') ? 'me' : el.classList.contains('bot') ? 'bot' : 'status'
      const last = window.__captions.at(-1)
      const h = el.querySelector('.call-caption-text')?.getBoundingClientRect().height || 0
      if (t && (!last || last.t !== t)) window.__captions.push({ who, t, h })
    }, 100)
  })
  const captions = () => client.evaluate(() => window.__captions)
  await client.waitForFunction(() => window.__captions.some((c) => c.who === 'bot'), null, { timeout: 90000 })
    .then(() => ok('assistant greeted the caller')).catch(() => fail('assistant did not greet'))
  console.log('      ', ((await captions()).filter((c) => c.who === 'bot').at(-1)?.t || '').slice(0, 140))
  const oneLine = await client.evaluate(() => document.querySelectorAll('.call-caption').length === 1 && !document.querySelector('.call-transcript'))
  oneLine ? ok('call shows a single live caption line') : fail('call shows more than one caption line')
  if (process.env.SPOKEN) { // the fake microphone asks a recorded question
    await client.waitForFunction(() => window.__captions.some((c) => c.who === 'me' && c.t.length > 3), null, { timeout: 90000 })
      .then(() => ok('spoken question captioned live')).catch(() => fail('spoken question not captioned'))
    const heard = (await captions()).filter((c) => c.who === 'me').at(-1)?.t || ''
    console.log('       heard:', heard.slice(0, 140))
    const before = (await captions()).length
    await client.waitForFunction((n) => window.__captions.slice(n).some((c) => c.who === 'bot'), before, { timeout: 120000 })
      .then(() => ok('assistant answered the spoken question')).catch(() => fail('no answer to the spoken question'))
  }
  await client.click('button[aria-label="Type instead"]')
  await client.waitForSelector('.call-overlay input', { timeout: 60000 })
  const pausedAt = micFrames
  const typedAt = (await captions()).length
  await client.fill('.call-overlay input', 'When is my next hearing?'); await client.keyboard.press('Enter')
  await client.waitForFunction((n) => window.__captions.slice(n).some((c) => c.who === 'bot' && /hearing/i.test(c.t)), typedAt, { timeout: 120000 })
    .then(() => ok('assistant answered on the call')).catch(() => fail('no assistant answer on call'))
  await client.waitForTimeout(1500)
  const all = await captions()
  console.log('      ', (all.filter((c) => c.who === 'bot').at(-1)?.t || '').slice(0, 160))
  const banned = all.find((c) => /your turn|just talk|listening|thinking|speaking/i.test(c.t))
  banned ? fail(`turn prompt shown: "${banned.t}"`) : ok('no turn prompts in the caption')
  const wrapped = all.find((c) => c.h > 48) // one line of caption text plus padding
  wrapped ? fail(`caption wrapped onto more lines (${Math.round(wrapped.h)}px): ${wrapped.t.slice(0, 60)}`) : ok('captions stay within one line')
  if (pausedAt > 0 && pausedAt === micFrames) ok('no microphone frames sent while typing')
  else fail(`unexpected microphone frame counts during typing (${pausedAt} to ${micFrames})`)
  await client.click('.call-overlay button[aria-label="Return to voice"]')
  await client.waitForTimeout(500)
  if (micFrames > pausedAt) ok('microphone resumes after returning to voice')
  else fail('no microphone frames after returning to voice')
  // Muting is shown by the mute button only: no notice or dark pill replaces the caption.
  await client.click('.call-overlay button[aria-label="Mute"]')
  await client.waitForTimeout(600)
  const mutedView = await client.evaluate(() => {
    const cap = document.querySelector('.call-caption')
    const pill = cap?.querySelector('.call-caption-text')
    return {
      text: cap?.textContent.trim() || '',
      cls: cap?.className || '',
      bg: pill ? getComputedStyle(pill).backgroundColor : '',
      unmute: !!document.querySelector('.call-overlay button[aria-label="Unmute"]'),
    }
  })
  if (!mutedView.unmute) fail('mute button did not switch to Unmute')
  else if (/muted/i.test(mutedView.text) || /\b(notice|status)\b/.test(mutedView.cls)) fail(`muting shows a caption notice: "${mutedView.text}" (${mutedView.cls})`)
  else ok('muting keeps the caption clean (no notice)')
  console.log('       muted caption:', JSON.stringify(mutedView))
  await client.click('.call-overlay button[aria-label="Unmute"]')
  await client.click('button[aria-label="End call"]')
  await lawyer.goto(`${BASE}/lawyer/calls`); await lawyer.waitForTimeout(1500)
  ;(await lawyer.textContent('.page')).includes('Answered by your assistant') ? ok('lawyer sees assistant-handled call') : fail('call log missing')
  await lawyer.goto(`${BASE}/lawyer`); await lawyer.click('.segmented button:has-text("Available")')
} catch (e) {
  fail(`FATAL ${e.message.split('\n')[0]}`)
} finally {
  await browser.close()
}
console.log(problems.length ? `\n${problems.length} PROBLEM(S)` : '\nALL LIVE CHECKS PASSED')
process.exitCode = problems.length ? 1 : 0
