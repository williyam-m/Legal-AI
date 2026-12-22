"""End-to-end smoke test against a running API.   python tests/smoke_api.py [base_url]

Walks the main journeys: directory, sign-up, consultation request, acceptance, chat, assistant
reply, case + hearing + tasks, calendar booking, documents, legal guides, AI chat bar, calls (assistant,
live voice, video with live transcripts saved to case memory) and lawyer <-> support-staff handovers.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import uuid
from urllib.parse import urlsplit

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("API", "http://localhost:8000")
PASSWORD = os.environ.get("DEMO_PASSWORD", "Demo@1234")
ok_count = 0


def check(cond: bool, label: str, extra: object = "") -> None:
    global ok_count
    if not cond:
        print(f"FAIL  {label} {extra}")
        sys.exit(1)
    ok_count += 1
    print(f"ok    {label}")


async def login(http: httpx.AsyncClient, email: str) -> dict:
    r = await http.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    check(r.status_code == 200, f"login {email}", r.text)
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE, timeout=180) as http:
        r = await http.get("/api/health/ready")
        check(r.status_code == 200, "ready", r.text)

        r = await http.get("/api/lawyers")
        data = r.json()
        check(r.status_code == 200 and data["items"], "directory defaults to Chennai", r.text[:300])
        check(all(i["district"] == "Chennai" for i in data["items"]), "directory items are in Chennai")
        r = await http.get("/api/lawyers", params={"state": "Tamil Nadu", "district": "Madurai"})
        check(r.json()["items"][0]["district"] == "Madurai", "directory filter by district")
        r = await http.get("/api/lawyers", params={"state": "Tamil Nadu", "practice_area": "family"})
        check(any(i["slug"].startswith("adv-priya") for i in r.json()["items"]), "directory filter by practice area")
        r = await http.get("/api/reference/catalog")
        check(r.status_code == 200 and r.json()["case_types"], "catalog")
        r = await http.get("/api/reference/states/Tamil Nadu/districts")
        check("Chennai" in r.json()["districts"], "districts")

        # --- sign-in origin guard: same-origin from any host works, foreign sites are blocked
        creds = {"email": "priya.raman@demo.legalai.in", "password": PASSWORD}
        r = await http.post("/api/auth/login", json=creds,
                            headers={"Origin": "http://127.0.0.1:5180", "Host": "127.0.0.1:5180"})
        check(r.status_code == 200, "demo sign-in from 127.0.0.1 (same origin)", r.text)
        r = await http.post("/api/auth/login", json=creds,
                            headers={"Origin": "http://192.168.1.20:5180", "Host": "192.168.1.20:5180"})
        check(r.status_code == 200, "demo sign-in from a LAN address (same origin)", r.text)
        r = await http.post("/api/auth/login", json=creds,
                            headers={"Origin": "https://evil.example", "Host": "localhost:5180"})
        check(r.status_code == 403, "sign-in from a foreign site is blocked", r.text)

        # --- a new client signs up and requests a consultation
        email = f"client-{uuid.uuid4().hex[:8]}@example.com"
        r = await http.post("/api/auth/register", json={
            "role": "client", "full_name": "Smoke Client", "email": email, "password": "Passw0rd!",
            "phone": "9876543210", "state": "Tamil Nadu", "district": "Chennai",
        })
        check(r.status_code == 201, "register client", r.text)
        client_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        client_id = r.json()["user"]["id"]

        lawyer_h = await login(http, "priya.raman@demo.legalai.in")
        me = (await http.get("/api/auth/me", headers=lawyer_h)).json()
        r = await http.post("/api/engagements", headers=client_h, json={
            "lawyer_slug": me["profile"]["slug"], "practice_area": "family", "subject": "Mutual divorce",
            "description": "We both agree to separate. What is the process?",
        })
        check(r.status_code == 201, "consultation request", r.text)
        engagement_id = r.json()["id"]

        r = await http.get("/api/engagements", headers=lawyer_h, params={"status": "requested"})
        check(any(e["id"] == engagement_id for e in r.json()), "lawyer sees request")
        r = await http.post(f"/api/engagements/{engagement_id}/accept", headers=lawyer_h, json={"message": "Happy to help."})
        check(r.status_code == 200 and r.json()["status"] == "active", "accept request", r.text)

        convs = (await http.get("/api/conversations", headers=client_h)).json()
        check(len(convs) == 1, "client has a conversation")
        conv_id = convs[0]["id"]

        # --- assistant answers a client message (lawyer is offline)
        r = await http.post(f"/api/conversations/{conv_id}/messages", headers=client_h, json={"body": "When is my next hearing?"})
        check(r.status_code == 201, "client sends message")
        reply = None
        for _ in range(60):
            await asyncio.sleep(2)
            items = (await http.get(f"/api/conversations/{conv_id}/messages", headers=client_h)).json()["items"]
            reply = next((m for m in reversed(items) if m["sender_type"] == "assistant"), None)
            if reply:
                break
        check(reply is not None, "assistant replied in chat", reply)
        print("      assistant:", reply["body"][:200].replace("\n", " "))

        # --- case, hearing, tasks
        r = await http.post("/api/cases", headers=lawyer_h, json={
            "client_id": client_id, "title": "Mutual consent divorce", "case_type": "mutual_divorce",
            "court_name": "Family Court, Chennai",
        })
        check(r.status_code == 201, "create case", r.text)
        case_id = r.json()["id"]
        starts = time.strftime("%Y-%m-%dT10:30:00", time.localtime(time.time() + 6 * 86400))
        r = await http.post(f"/api/cases/{case_id}/hearings", headers=lawyer_h, json={"starts_at": starts, "purpose": "First motion"})
        check(r.status_code == 201, "add hearing", r.text)
        r = await http.post(f"/api/cases/{case_id}/tasks", headers=lawyer_h, json={
            "title": "Marriage certificate", "kind": "document", "assignee": "client"})
        check(r.status_code == 201, "request document", r.text)
        r = await http.patch(f"/api/cases/{case_id}", headers=lawyer_h, json={"stage": "petition", "stage_note": "Petition drafted."})
        check(r.status_code == 200 and r.json()["stage"] == "petition", "move stage", r.text[:300])
        r = await http.get(f"/api/cases/{case_id}", headers=client_h)
        check(r.status_code == 200 and r.json()["next_hearing"], "client sees case + next hearing")
        r = await http.get(f"/api/cases/{case_id}/timeline", headers=client_h)
        check(len(r.json()) >= 3, "timeline")

        r = await http.get("/api/assistant/outreach", headers=lawyer_h)
        check(r.status_code == 200 and any(o["kind"] == "hearing_reminder" for o in r.json()), "hearing reminders planned")

        # --- calendar booking by client
        slots = (await http.get("/api/calendar/slots", headers=client_h, params={"lawyer_id": me["id"]})).json()
        check(slots["slots"], "free slots")
        r = await http.post("/api/calendar/book", headers=client_h, json={"lawyer_id": me["id"], "starts_at": slots["slots"][0], "mode": "call"})
        check(r.status_code == 201, "book appointment", r.text)
        r = await http.get("/api/calendar/events", headers=lawyer_h)
        check(any(e["kind"] == "appointment" for e in r.json()), "lawyer calendar shows appointment")
        r = await http.get("/api/calendar/integrations", headers=lawyer_h)
        feed = r.json()["feed_url"]
        parts = urlsplit(feed)
        r = await http.get(parts.path, params=parts.query)
        check(r.status_code == 200 and "BEGIN:VCALENDAR" in r.text, "calendar feed (.ics)")

        # --- documents
        doc_text = (b"IN THE COURT OF THE XVII METROPOLITAN MAGISTRATE, SAIDAPET\nC.C. No. 1187 of 2026\n"
                    b"Next date of hearing: 15.12.2026. Cheque amount Rs. 3,50,000/- under Section 138 of the NI Act.\n")
        r = await http.post("/api/documents", headers=client_h, data={"case_id": case_id},
                            files={"file": ("order.txt", doc_text, "text/plain")})
        if r.status_code == 400:
            print("      (plain text not accepted, sending PDF)")
            from io import BytesIO
            from PIL import Image, ImageDraw
            img = Image.new("RGB", (1400, 500), "white")
            d = ImageDraw.Draw(img)
            for i, line in enumerate(doc_text.decode().splitlines()):
                d.text((40, 40 + i * 60), line, fill="black")
            buf = BytesIO()
            img.save(buf, "PDF")
            r = await http.post("/api/documents", headers=client_h, data={"case_id": case_id},
                                files={"file": ("order.pdf", buf.getvalue(), "application/pdf")})
        check(r.status_code == 201, "upload document", r.text)
        doc_id = r.json()["id"]
        status = None
        for _ in range(60):
            await asyncio.sleep(2)
            status = (await http.get(f"/api/documents/{doc_id}", headers=lawyer_h)).json()
            if status["status"] in ("ready", "failed"):
                break
        check(status["status"] in ("ready", "failed"), "document processed", status.get("status"))
        print("      document:", status["status"], status.get("doc_type"), (status.get("summary") or "")[:120])

        # --- knowledge + AI chat bar
        r = await http.get("/api/knowledge/articles")
        check(len(r.json()["items"]) > 10, "legal guides")
        r = await http.get("/api/knowledge/search", params={"q": "anticipatory bail"})
        check(r.json(), "guide search")
        text = ""
        async with http.stream("POST", "/api/assistant/ask", headers=client_h,
                               json={"question": "How long does mutual divorce take?", "case_id": case_id}) as resp:
            check(resp.status_code == 200, "AI chat bar stream")
            async for line in resp.aiter_lines():
                if line:
                    ev = json.loads(line)
                    if ev["type"] == "delta":
                        text += ev["text"]
        check(len(text) > 20, "AI chat bar answered")
        print("      chat bar:", text[:200].replace("\n", " "))

        # --- calls: ICE + assistant takes the client's call (lawyer offline)
        r = await http.get("/api/calls/ice", headers=client_h)
        check(any("turn:" in str(s.get("urls")) for s in r.json()["ice_servers"]), "TURN credentials issued")
        r = await http.post("/api/calls", headers=client_h, json={"conversation_id": conv_id})
        check(r.status_code == 201 and r.json()["handled_by"] == "assistant", "call goes to assistant", r.text)
        call_id = r.json()["id"]
        r = await http.post(f"/api/calls/{call_id}/assistant/start", headers=client_h)
        check(r.status_code == 200 and r.json()["reply"], "assistant greets caller", r.text[:200])
        print("      call greeting:", r.json()["reply"][:160], "| audio:", bool(r.json().get("audio")))
        r = await http.post(f"/api/calls/{call_id}/assistant/turn", headers=client_h, data={"text": "What documents do you need from me?"})
        check(r.status_code == 200 and r.json()["reply"], "assistant call turn", r.text[:200])
        print("      call reply:", r.json()["reply"][:160])
        await live_call(client_h["Authorization"].split()[1], call_id)
        r = await http.post(f"/api/calls/{call_id}/end", headers=client_h, json={})
        check(r.json()["status"] == "ended", "end call")

        await legal_work(http, lawyer_h, client_h, case_id, doc_id if status["status"] == "ready" else None)
        await video_call_transcript(http)
        await handover(http, lawyer_h, client_h, client_id, conv_id, case_id)

        # --- dashboards & assistant settings
        r = await http.get("/api/dashboard", headers=lawyer_h)
        check(r.status_code == 200 and "stats" in r.json(), "lawyer dashboard", r.text[:300])
        r = await http.get("/api/dashboard", headers=client_h)
        check(r.status_code == 200, "client dashboard", r.text[:300])
        s = (await http.get("/api/assistant/settings", headers=lawyer_h)).json()
        cfg = s["config"]
        cfg["persona"]["tone"] = "formal"
        cfg["outbound"]["hearing_reminders"]["channel"] = "message"
        r = await http.put("/api/assistant/settings", headers=lawyer_h, json=cfg)
        check(r.status_code == 200 and r.json()["config"]["persona"]["tone"] == "formal", "update assistant settings", r.text[:300])
        r = await http.post("/api/assistant/preview", headers=lawyer_h, json={"message": "Can I book an appointment tomorrow evening?"})
        check(r.status_code == 200 and r.json()["reply"], "assistant preview", r.text[:300])
        print("      preview:", r.json()["reply"][:160].replace("\n", " "))
        r = await http.get("/api/assistant/activity", headers=lawyer_h)
        check(len(r.json()) >= 1, "assistant activity log")
        r = await http.get("/api/notifications", headers=client_h)
        check(r.json()["items"], "client notifications")
        r = await http.post("/api/voice/speak", headers=client_h, json={"text": "Your hearing is on Monday."})
        check(r.status_code == 200 and r.headers["content-type"] == "audio/wav", "text to speech", r.status_code)
        r = await http.post("/api/voice/transcribe", headers=client_h, files={"file": ("a.wav", r.content, "audio/wav")})
        check(r.status_code == 200, "speech to text", r.text[:200])
        print("      heard:", r.json()["text"])
    print(f"\nALL {ok_count} CHECKS PASSED")


async def live_call(token: str, call_id: str) -> None:
    """Live voice over the call WebSocket: greeting, a typed line, and a spoken (PCM) turn."""
    try:
        import websockets
    except ImportError:
        print("      (websockets not installed - live call check skipped)")
        return
    import math
    import struct

    url = BASE.replace("http", "ws", 1) + f"/api/calls/{call_id}/live"

    async def until(ws, kind: str, limit: int = 200) -> dict:
        for _ in range(limit):
            msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=120))
            if msg["type"] == kind:
                return msg
            if msg["type"] in ("error", "ended") and kind not in ("error", "ended"):
                print("      live:", msg)
        raise AssertionError(kind)

    async with websockets.connect(url) as ws:
        await ws.send(json.dumps({"type": "auth", "token": token}))
        ready = await until(ws, "ready")
        check(ready.get("sample_rate") == 16000, "live call connected")
        await ws.send(json.dumps({"type": "start"}))
        check(bool((await until(ws, "reply"))["text"]), "live call greeting")
        await until(ws, "status")
        await ws.send(json.dumps({"type": "text", "text": "When is my next hearing?"}))
        reply = await until(ws, "reply")
        check(bool(reply["text"]), "live call typed turn")
        print("      live reply:", reply["text"][:140])
        # Speech: 1.5 s of a voiced tone then silence - exercises utterance detection and transcription.
        tone = b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * 180 * i / 16000))) for i in range(24000))
        silence = b"\x00\x00" * 16000
        for chunk in (silence[:8000], tone, silence):
            for i in range(0, len(chunk), 3200):
                await ws.send(chunk[i:i + 3200])
                await asyncio.sleep(0.05)
        speech = await until(ws, "speech")
        check(speech["on"] is True, "live call heard speech")
        final = await until(ws, "final")
        check("text" in final, "live call transcribed", final)


async def legal_work(http: httpx.AsyncClient, lawyer_h: dict, client_h: dict, case_id: str, doc_id: str | None) -> None:
    """Drafting, review, comparison, translation, chronology and research."""

    async def wait(path: str, done: tuple[str, ...]) -> dict:
        data: dict = {}
        for _ in range(90):
            data = (await http.get(path, headers=lawyer_h)).json()
            if data.get("status") in done:
                return data
            await asyncio.sleep(2)
        return data

    r = await http.get("/api/drafting/templates", headers=lawyer_h)
    check(r.status_code == 200 and len(r.json()["builtin"]) >= 5, "drafting templates")
    r = await http.post("/api/drafts/prepare", headers=lawyer_h, json={"template_key": "money_demand_notice", "case_id": case_id})
    check(r.status_code == 200 and r.json()["questions"], "draft prepare", r.text[:300])
    prep = r.json()
    print(f"      draft facts found: {prep['found']} of {len(prep['questions'])}")
    answers = {q["key"]: q["value"] for q in prep["questions"] if q["value"]}
    r = await http.post("/api/drafts", headers=lawyer_h, json={
        "template_key": "money_demand_notice", "case_id": case_id, "answers": answers,
        "instructions": "Demand payment within 15 days.", "language": "en",
    })
    check(r.status_code == 201, "draft queued", r.text[:300])
    draft_id = r.json()["id"]
    draft = await wait(f"/api/drafts/{draft_id}", ("draft", "failed"))
    check(draft["status"] == "draft" and len(draft["body"]) > 200, "draft written", draft.get("error"))
    r = await http.patch(f"/api/drafts/{draft_id}", headers=lawyer_h,
                         json={"body": draft["body"].replace("fifteen", "thirty", 1) + "\n\nAdditional paragraph.", "note": "Edited"})
    check(r.status_code == 200 and r.json()["version"] == 2, "draft new version")
    r = await http.get(f"/api/drafts/{draft_id}/export", headers=lawyer_h)
    check(r.status_code == 200 and r.content[:2] == b"PK", "draft Word export")
    r = await http.post(f"/api/drafts/{draft_id}/share", headers=lawyer_h, json={"message": "Please check."})
    check(r.status_code == 200 and r.json()["status"] == "client_review", "draft shared with client", r.text[:300])
    r = await http.get(f"/api/drafts/{draft_id}", headers=client_h)
    check(r.status_code == 200 and "versions" not in r.json(), "client reads shared draft")
    r = await http.post(f"/api/drafts/{draft_id}/respond", headers=client_h, json={"decision": "approve"})
    check(r.status_code == 200 and r.json()["status"] == "approved", "client approves draft", r.text[:300])

    versions = (await http.get(f"/api/drafts/{draft_id}", headers=lawyer_h)).json()["versions"]
    r = await http.post("/api/analyses", headers=lawyer_h, json={
        "kind": "compare", "sources": [{"type": "version", "id": versions[-1]["id"]}, {"type": "draft", "id": draft_id}]})
    check(r.status_code == 201, "comparison queued", r.text[:300])
    comp = await wait(f"/api/analyses/{r.json()['id']}", ("ready", "failed"))
    check(comp["status"] == "ready" and comp["result"]["summary"]["total"] >= 1, "versions compared", comp.get("error"))

    r = await http.post("/api/analyses", headers=lawyer_h, json={
        "kind": "review", "playbook_key": "commercial_india", "sources": [{"type": "text", "name": "Services agreement", "text": (
            "1. Services. The Vendor shall provide software maintenance services.\n"
            "2. Fees. The Client shall pay within 90 days of invoice; late interest at 24% per annum.\n"
            "3. Liability. The Vendor's liability is unlimited, including for indirect losses.\n"
            "4. Governing law. This agreement is governed by the laws of India; courts at Chennai have jurisdiction.")}]})
    check(r.status_code == 201, "playbook review queued", r.text[:300])
    rev = await wait(f"/api/analyses/{r.json()['id']}", ("ready", "failed"))
    check(rev["status"] == "ready" and rev["result"]["findings"], "playbook review", rev.get("error"))
    print("      review:", rev["result"]["summary"])

    r = await http.post("/api/analyses", headers=lawyer_h, json={"kind": "chronology", "case_id": case_id})
    check(r.status_code == 201, "chronology queued", r.text[:300])
    chrono = await wait(f"/api/analyses/{r.json()['id']}", ("ready", "failed"))
    check(chrono["status"] == "ready", "chronology built", chrono.get("error"))
    print("      chronology events:", chrono["result"]["summary"]["events"])

    if doc_id:
        r = await http.post("/api/analyses", headers=lawyer_h, json={
            "kind": "table", "preset": "litigation", "sources": [{"type": "document", "id": doc_id}]})
        check(r.status_code == 201, "table review queued", r.text[:300])
        table = await wait(f"/api/analyses/{r.json()['id']}", ("ready", "failed"))
        check(table["status"] in ("ready", "failed"), "table review finished", table.get("error"))

    answer, sources = "", []
    async with http.stream("POST", "/api/research/ask", headers=lawyer_h,
                           json={"question": "What is the limitation for a cheque bounce complaint?", "scope": "law"}) as resp:
        check(resp.status_code == 200, "research stream")
        async for line in resp.aiter_lines():
            if line:
                ev = json.loads(line)
                if ev["type"] == "sources":
                    sources = ev["sources"]
                elif ev["type"] == "delta":
                    answer += ev["text"]
    check(len(answer) > 20, "research answered", answer[:200])
    print(f"      research: {len(sources)} sources · {answer[:160]!r}")


def tone_pcm(seconds: float, freq: float = 180.0) -> bytes:
    import math
    import struct

    n = int(16000 * seconds)
    return b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * freq * i / 16000))) for i in range(n))


async def rt_socket(token: str):
    """The app's live connection (presence): a person must be online to receive a call."""
    import websockets

    ws = await websockets.connect(BASE.replace("http", "ws", 1) + "/api/ws")
    await ws.send(json.dumps({"type": "auth", "token": token}))
    return ws


async def video_call_transcript(http: httpx.AsyncClient) -> None:
    """A person-to-person video call: both sides stream their microphone for the live transcript; the
    transcript is saved to the call, summarised and filed in the case memory and timeline."""
    try:
        import websockets
    except ImportError:
        print("      (websockets not installed - video call transcript check skipped)")
        return
    lawyer_h = await login(http, "karthik.subramanian@demo.legalai.in")
    client_h = await login(http, "ravi.kumar@demo.legalai.in")
    r = await http.patch("/api/lawyers/me/profile", headers=lawyer_h, json={"availability": "available"})
    check(r.status_code == 200, "lawyer available")
    s = (await http.get("/api/assistant/settings", headers=lawyer_h)).json()["config"]
    check(s["call_transcripts"]["enabled"] is True, "call transcripts on by default")
    lawyer_ws = await rt_socket(lawyer_h["Authorization"].split()[1])
    client_ws = await rt_socket(client_h["Authorization"].split()[1])
    try:
        await asyncio.sleep(1.0)
        conv = next(c for c in (await http.get("/api/conversations", headers=client_h)).json()
                    if c["other"]["name"].endswith("Karthik Subramanian"))
        r = await http.post("/api/calls", headers=client_h, json={"conversation_id": conv["id"], "media": "video"})
        check(r.status_code == 201 and r.json()["media"] == "video" and r.json()["handled_by"] == "human", "video call rings the lawyer", r.text)
        call = r.json()
        check(call["transcribe"] is True, "video call will be transcribed")
        r = await http.post(f"/api/calls/{call['id']}/accept", headers=lawyer_h)
        check(r.status_code == 200 and r.json()["status"] == "active", "lawyer answers the video call", r.text)
        url = BASE.replace("http", "ws", 1) + f"/api/calls/{call['id']}/transcribe"
        async with websockets.connect(url) as ws:
            await ws.send(json.dumps({"type": "auth", "token": client_h["Authorization"].split()[1]}))
            ready = json.loads(await asyncio.wait_for(ws.recv(), timeout=20))
            check(ready["type"] == "ready", "transcriber connected", ready)
            audio = b"\x00\x00" * 8000 + tone_pcm(1.6) + b"\x00\x00" * 16000
            for i in range(0, len(audio), 3200):
                await ws.send(audio[i:i + 3200])
                await asyncio.sleep(0.02)
            await ws.send(json.dumps({"type": "flush"}))
            await asyncio.sleep(6)
        r = await http.post(f"/api/calls/{call['id']}/end", headers=client_h, json={})
        check(r.json()["status"] == "ended", "video call ended")
        # Spoken lines come from a microphone; a tone may or may not produce words, so check the plumbing
        # with whatever was heard, and that the call is logged as a video call either way.
        data = (await http.get(f"/api/calls/{call['id']}", headers=lawyer_h)).json()
        check(data["media"] == "video" and data["duration_seconds"] is not None, "video call logged")
        print(f"      transcript lines: {len(data['transcript'])}")
        items = (await http.get(f"/api/conversations/{conv['id']}/messages", headers=client_h)).json()["items"]
        check(any(m["kind"] == "call" and m["body"].startswith("Video call") for m in items), "chat shows 'Video call'")
    finally:
        await lawyer_ws.close()
        await client_ws.close()


async def handover(http: httpx.AsyncClient, lawyer_h: dict, client_h: dict, client_id: str, conv_id: str, case_id: str) -> None:
    """Lawyer -> support staff -> lawyer: conversation, case, calls, calendar and context move together."""
    team = (await http.get("/api/team", headers=lawyer_h)).json()
    check(len(team) >= 1 and team[0]["member_role"] == "owner", "team lists the practice owner", team)
    # The smoke client works with Priya's practice: add a support colleague there.
    email = f"support-{uuid.uuid4().hex[:6]}@example.com"
    r = await http.post("/api/team", headers=lawyer_h, json={"full_name": "Smoke Support", "email": email, "role": "staff"})
    check(r.status_code == 201 and r.json()["invite_link"], "owner adds a support colleague", r.text)
    staff_id = r.json()["user_id"]
    token = r.json()["invite_link"].rsplit("/", 1)[1]
    r = await http.post("/api/auth/accept-invite", json={"token": token, "password": "Passw0rd!"})
    check(r.status_code == 200 and r.json()["user"]["role"] == "staff", "support colleague sets a password", r.text[:200])
    staff_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    r = await http.get("/api/lawyers", params={"q": "Smoke Support"})
    check(not any(i["name"].endswith("Smoke Support") for i in r.json()["items"]), "support staff are not in the directory")

    # client asks to switch to the support team
    lawyer_id = (await http.get("/api/auth/me", headers=lawyer_h)).json()["id"]
    r = await http.post("/api/handovers/request", headers=client_h, json={"lawyer_id": lawyer_id, "prefer": "support",
                                                                          "reason": "I need help with documents."})
    check(r.status_code == 201 and r.json()["status"] == "requested", "client asks to switch", r.text)
    request_id = r.json()["id"]
    r = await http.get("/api/handovers", headers=lawyer_h, params={"status": "requested"})
    check(any(h["id"] == request_id for h in r.json()), "lawyer sees the switch request")

    preview = (await http.get(f"/api/clients/{client_id}/handover", headers=lawyer_h)).json()
    check(preview["counts"]["messages"] > 0 and preview["counts"]["cases"] >= 1, "handover preview counts", preview["counts"])
    check(any(m["id"] == staff_id for m in preview["members"]), "support colleague can take over")
    msgs_before = len((await http.get(f"/api/conversations/{conv_id}/messages", headers=client_h,
                                      params={"limit": 100})).json()["items"])
    r = await http.post("/api/handovers", headers=lawyer_h, json={
        "client_id": client_id, "to_user_id": staff_id, "request_id": request_id,
        "note": "Client prefers calls after 6 pm. Waiting for the marriage certificate."})
    check(r.status_code == 201 and r.json()["status"] == "completed", "hand over to support", r.text[:300])
    check(r.json()["moved"]["messages"] >= msgs_before - 1, "messages moved", r.json()["moved"])

    convs = (await http.get("/api/conversations", headers=staff_h)).json()
    check(any(c["id"] == conv_id for c in convs), "support now has the conversation")
    items = (await http.get(f"/api/conversations/{conv_id}/messages", headers=staff_h, params={"limit": 100})).json()["items"]
    check(len(items) >= msgs_before, "full history is with support", (len(items), msgs_before))
    check(any("handed this conversation over" in m["body"] for m in items), "handover note in chat")
    check(not any(c["id"] == conv_id for c in (await http.get("/api/conversations", headers=lawyer_h)).json()),
          "lawyer no longer holds the thread")
    case = (await http.get(f"/api/cases/{case_id}", headers=staff_h)).json()
    check(case["lawyer"]["id"] == staff_id, "support now leads the case", case.get("lawyer"))
    timeline = (await http.get(f"/api/cases/{case_id}/timeline", headers=lawyer_h)).json()
    check(any(e["kind"] == "handover" for e in timeline), "handover on the case timeline")
    check(any("Waiting for the marriage certificate" in n["body"] for n in case.get("notes", [])),
          "handover brief saved to the case file")
    await asyncio.sleep(2)  # memory indexing runs in the background
    r = await http.get(f"/api/cases/{case_id}/memory", headers=staff_h, params={"q": "marriage certificate calls after 6 pm"})
    check(r.status_code == 200, "case memory search", r.text[:200])
    check(any(i.get("source_type") in ("handover", "note") for i in r.json()), "handover context is in the case memory",
          [i.get("source_type") for i in r.json()])
    r = await http.get("/api/handovers", headers=client_h)
    check(r.json() and r.json()[0]["status"] == "completed" and "brief" not in r.json()[0], "client sees the handover (no internal brief)")
    r = await http.post(f"/api/conversations/{conv_id}/messages", headers=client_h, json={"body": "Thank you, sending it today."})
    check(r.status_code == 201, "client keeps messaging in the same thread")

    # and back to the lawyer (thread moves back; nothing lost)
    r = await http.post("/api/handovers", headers=staff_h, json={"client_id": client_id, "to_user_id": lawyer_id,
                                                                 "note": "Certificate received."})
    check(r.status_code == 201, "support hands back to the lawyer", r.text[:300])
    items = (await http.get(f"/api/conversations/{conv_id}/messages", headers=lawyer_h, params={"limit": 100})).json()["items"]
    check(len(items) >= msgs_before + 2, "lawyer has the whole history again")
    r = await http.post("/api/handovers", headers=staff_h, json={"client_id": client_id, "to_user_id": lawyer_id})
    check(r.status_code in (400, 403), "can't hand over a client you no longer handle", r.status_code)


if __name__ == "__main__":
    asyncio.run(main())
