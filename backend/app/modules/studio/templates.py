"""Built-in reference content for drafting and review: Indian templates, review playbooks and table presets.

Template bodies use light markdown (``# Title``, ``**bold**``, numbered paragraphs) and two kinds of slots:

* ``{{field}}``     - a fact. Filled from the matter (``source``), the lawyer's answers or a default;
                      anything still unknown is left as a visible blank ``[● label]``.
* ``{{ai.part}}``   - a passage written by the assistant from the matter facts and the lawyer's
                      instructions (``ai`` gives the brief for each part).
"""
from __future__ import annotations

from typing import Any


def _f(key: str, label: str, *, source: str | None = None, kind: str = "text", hint: str = "",
       default: str = "", required: bool = True) -> dict[str, Any]:
    return {"key": key, "label": label, "source": source, "kind": kind, "hint": hint, "default": default,
            "required": required}


_SIGN_OFF = "\n\n{{lawyer_name}}\nAdvocate for {{client_name}}\n{{lawyer_office}}\n"
_LAWYER_FIELDS = [
    _f("lawyer_name", "Advocate's name", source="lawyer.name"),
    _f("lawyer_office", "Advocate's office address", source="lawyer.office", kind="longtext"),
]

TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "engagement_letter",
        "title": "Engagement letter",
        "category": "agreement",
        "description": "Confirm scope, fees, client responsibilities and communication arrangements.",
        "fields": [
            _f("today", "Date", source="today", kind="date"),
            _f("client_name", "Client", source="client.name"),
            _f("matter", "Matter", source="case.title"),
            _f("services", "Scope and exclusions", kind="longtext"),
            _f("fees", "Fees, expenses and payment terms", kind="longtext"),
            _f("client_actions", "Client responsibilities and next steps", kind="longtext"),
            _f("contact", "Communication and termination terms", kind="longtext"),
            *_LAWYER_FIELDS,
        ],
        "ai": {},
        "body": """# Engagement letter

{{today}}

Dear {{client_name}},

**Matter** — {{matter}}

**Work covered and exclusions**

{{services}}

**Fees and expenses**

{{fees}}

**Your responsibilities and next steps**

{{client_actions}}

**Communication and ending the engagement**

{{contact}}

{{lawyer_name}}

{{lawyer_office}}""",
    },
    {
        "key": "cheque_bounce_notice",
        "title": "Legal notice - cheque dishonour (Section 138 NI Act)",
        "category": "notice",
        "description": "Statutory demand notice to the drawer of a dishonoured cheque, to be sent within 30 days "
                       "of the bank's return memo.",
        "fields": [
            _f("today", "Date of notice", source="today", kind="date"),
            _f("client_name", "Your client (payee)", source="client.name"),
            _f("client_address", "Client's address", source="client.location", kind="longtext"),
            _f("recipient_name", "Drawer of the cheque", source="case.opposing_party"),
            _f("recipient_address", "Drawer's address", kind="longtext"),
            _f("cheque_number", "Cheque number"),
            _f("cheque_date", "Cheque date", kind="date"),
            _f("amount", "Cheque amount", source="doc.amount", kind="amount"),
            _f("bank_name", "Drawee bank and branch"),
            _f("client_bank", "Client's bank (where presented)"),
            _f("return_date", "Date of the return memo", kind="date"),
            _f("return_reason", "Reason for return", default="Funds Insufficient"),
            _f("intimation_date", "Date the client learnt of the dishonour", kind="date"),
            *_LAWYER_FIELDS,
        ],
        "ai": {
            "facts": "One paragraph (2-4 sentences) stating how the debt or liability arose: the transaction or "
                     "loan between the client and the drawer, when and why the cheque was given.",
        },
        "body": """# LEGAL NOTICE
**Under Section 138 read with Section 142 of the Negotiable Instruments Act, 1881**

**By Registered Post A.D. / Speed Post / Email**

Date: {{today}}

To,
{{recipient_name}}
{{recipient_address}}

**Sub: Legal notice for dishonour of Cheque No. {{cheque_number}} dated {{cheque_date}} for {{amount}}**

Under instructions from and on behalf of my client, {{client_name}}, residing at {{client_address}} (hereinafter "my client"), I hereby serve upon you the following legal notice:

1. {{ai.facts}}
2. In discharge of the said legally enforceable debt and liability, you issued Cheque No. {{cheque_number}} dated {{cheque_date}} for a sum of {{amount}}, drawn on {{bank_name}}, in favour of my client.
3. My client presented the said cheque within its period of validity through {{client_bank}}. The cheque was returned unpaid by your banker by return memo dated {{return_date}} with the remark "{{return_reason}}". My client received intimation of the dishonour on {{intimation_date}}.
4. The dishonour of the said cheque for the above reason constitutes an offence punishable under Section 138 of the Negotiable Instruments Act, 1881.
5. I therefore call upon you to pay the said sum of {{amount}} to my client within 15 (fifteen) days of receipt of this notice.
6. Take notice that if you fail to make the payment within the said period, my client shall be constrained to initiate criminal proceedings against you under Section 138 read with Section 142 of the Negotiable Instruments Act, 1881 before the competent court, and such civil proceedings for recovery as may be advised, entirely at your risk as to costs and consequences.
7. A copy of this notice is retained in my office for further action.""" + _SIGN_OFF,
    },
    {
        "key": "money_demand_notice",
        "title": "Legal notice - demand for payment of dues",
        "category": "notice",
        "description": "Demand notice for money owed (unpaid invoices, loans, refunds) before filing a recovery suit.",
        "fields": [
            _f("today", "Date of notice", source="today", kind="date"),
            _f("client_name", "Your client", source="client.name"),
            _f("client_address", "Client's address", source="client.location", kind="longtext"),
            _f("recipient_name", "Person who owes the money", source="case.opposing_party"),
            _f("recipient_address", "Their address", kind="longtext"),
            _f("amount", "Amount due", source="doc.amount", kind="amount"),
            _f("interest_rate", "Interest claimed", default="18% per annum", hint="e.g. 18% per annum, or as agreed"),
            _f("due_since", "Interest from (date)", kind="date"),
            _f("notice_days", "Days given to pay", default="15 (fifteen)"),
            _f("notice_cost", "Cost of this notice", default="Rs. 5,000/-", kind="amount", required=False),
            *_LAWYER_FIELDS,
        ],
        "ai": {
            "facts": "One paragraph (3-5 sentences) setting out how the amount became due: the agreement, goods, "
                     "services or loan, the invoices or acknowledgements, and the client's demands so far.",
        },
        "body": """# LEGAL NOTICE
**Demand for payment of outstanding dues**

**By Registered Post A.D. / Speed Post / Email**

Date: {{today}}

To,
{{recipient_name}}
{{recipient_address}}

**Sub: Demand for payment of {{amount}} due to my client, {{client_name}}**

Under instructions from and on behalf of my client, {{client_name}}, residing at {{client_address}} (hereinafter "my client"), I hereby serve upon you the following notice:

1. {{ai.facts}}
2. As on the date of this notice, a sum of {{amount}} remains due and payable by you to my client, together with interest at {{interest_rate}} from {{due_since}} until the date of payment.
3. Despite repeated requests and reminders by my client, you have failed and neglected to pay the said amount, in breach of your obligations, causing my client loss and hardship.
4. I therefore call upon you to pay my client the sum of {{amount}}, together with interest as stated above, within {{notice_days}} days of receipt of this notice.
5. Take notice that if you fail to pay within the said period, my client shall be constrained to initiate appropriate proceedings for recovery, including a summary suit under Order XXXVII of the Code of Civil Procedure, 1908 where applicable, entirely at your risk as to costs and consequences.
6. You are also liable to pay {{notice_cost}} towards the cost of this notice.""" + _SIGN_OFF,
    },
    {
        "key": "reply_notice",
        "title": "Reply to a legal notice",
        "category": "notice",
        "description": "Para-wise reply denying the claims in a notice received by your client.",
        "fields": [
            _f("today", "Date of reply", source="today", kind="date"),
            _f("client_name", "Your client", source="client.name"),
            _f("client_address", "Client's address", source="client.location", kind="longtext"),
            _f("notice_sender", "Person who sent the notice", source="case.opposing_party"),
            _f("notice_advocate", "Their advocate (name and address)", source="case.opposing_counsel", kind="longtext"),
            _f("notice_date", "Date of their notice", kind="date"),
            *_LAWYER_FIELDS,
        ],
        "ai": {
            "reply": "The client's reply on the merits, as 2-5 short paragraphs separated by blank lines: respond to the "
                     "main allegations in the notice using the client's version of events from the instructions and "
                     "facts. Firm, formal and without admissions.",
        },
        "body": """# REPLY TO LEGAL NOTICE

**By Registered Post A.D. / Speed Post / Email**

Date: {{today}}

To,
{{notice_advocate}}
(Advocate for {{notice_sender}})

**Sub: Reply to your legal notice dated {{notice_date}} issued on behalf of {{notice_sender}}**

Under instructions from and on behalf of my client, {{client_name}}, residing at {{client_address}}, I reply to your notice as follows:

1. At the outset, my client denies each and every allegation, statement and claim in your notice, save those specifically admitted here. Nothing in your notice shall be deemed admitted for want of specific denial.
2. {{ai.reply}}
3. In view of the above, the demands raised in your notice are untenable in law and on facts, and my client is not liable to pay any amount or to comply with any demand made in it.
4. Your client is called upon to withdraw the said notice forthwith. Should your client initiate any proceedings, my client shall defend them entirely at your client's risk as to costs and consequences, and reserves the right to take appropriate action against your client.
5. A copy of this reply is retained in my office for further action.""" + _SIGN_OFF,
    },
    {
        "key": "rental_agreement",
        "title": "Residential rental agreement (11 months)",
        "category": "agreement",
        "description": "Leave-and-licence style residential tenancy for 11 months with deposit, lock-in and notice.",
        "fields": [
            _f("place", "Place of execution", source="client.city"),
            _f("agreement_date", "Date of agreement", source="today", kind="date"),
            _f("landlord_name", "Landlord"),
            _f("landlord_address", "Landlord's address", kind="longtext"),
            _f("tenant_name", "Tenant"),
            _f("tenant_address", "Tenant's permanent address", kind="longtext"),
            _f("premises_address", "Address of the premises", kind="longtext"),
            _f("start_date", "Tenancy starts on", kind="date"),
            _f("monthly_rent", "Monthly rent", kind="amount"),
            _f("rent_due_day", "Rent due by (day of month)", default="5th"),
            _f("security_deposit", "Security deposit", kind="amount"),
            _f("lock_in", "Lock-in period", default="3 (three) months"),
            _f("notice_period", "Notice period", default="1 (one) month's"),
            _f("stamp_duty_by", "Stamp duty borne by", default="equally by the Landlord and the Tenant"),
            _f("fittings", "Fittings and fixtures handed over", kind="longtext",
               default="As per the inventory signed by both parties at handover.", required=False),
        ],
        "ai": {},
        "body": """# RENTAL AGREEMENT

This Rental Agreement is made and executed at {{place}} on {{agreement_date}} between:

**{{landlord_name}}**, residing at {{landlord_address}} (the "Landlord", which expression shall include their heirs, legal representatives and assigns) of the ONE PART;

AND

**{{tenant_name}}**, residing at {{tenant_address}} (the "Tenant", which expression shall include their heirs, legal representatives and assigns) of the OTHER PART.

WHEREAS the Landlord is the absolute owner of the premises at {{premises_address}} (the "Premises") and has agreed to let the Premises to the Tenant on the terms below.

NOW THIS AGREEMENT WITNESSES AS FOLLOWS:

1. **Term.** The tenancy is for 11 (eleven) months from {{start_date}}, and may be renewed by mutual written consent on terms the parties agree.
2. **Rent.** The Tenant shall pay a monthly rent of {{monthly_rent}} on or before the {{rent_due_day}} day of each English calendar month, by bank transfer to the Landlord's account or as the Landlord directs in writing.
3. **Security deposit.** The Tenant has paid an interest-free, refundable security deposit of {{security_deposit}}. It shall be refunded when vacant possession is handed over, after deducting any unpaid rent, charges and the cost of repairing damage beyond normal wear and tear.
4. **Maintenance and utilities.** The Tenant shall pay electricity, water, gas and society maintenance charges for the period of occupation as per actual bills. Structural repairs are the Landlord's responsibility; minor day-to-day repairs shall be borne by the Tenant.
5. **Use.** The Premises shall be used only for residence by the Tenant and their family. The Tenant shall not sub-let, assign or part with possession of the Premises or any part of it.
6. **Alterations.** The Tenant shall make no structural additions or alterations without the Landlord's prior written consent.
7. **Inspection.** The Landlord or their representative may inspect the Premises at reasonable times on at least 24 hours' notice.
8. **Lock-in and notice.** Neither party may terminate this Agreement during the first {{lock_in}} (the "lock-in period"), except for breach. After the lock-in period, either party may terminate this Agreement by giving {{notice_period}} written notice to the other.
9. **Handover.** On expiry or termination, the Tenant shall hand over vacant and peaceful possession of the Premises in the condition received, subject to normal wear and tear, with all keys and the fittings listed in the Schedule.
10. **Police verification.** The Tenant shall provide identity documents for tenant verification as required by local authorities.
11. **Stamp duty and registration.** Stamp duty and registration charges, if any, shall be borne {{stamp_duty_by}}.
12. **Jurisdiction.** Courts at {{place}} shall have jurisdiction over any dispute arising out of this Agreement.

**SCHEDULE - FITTINGS AND FIXTURES**

{{fittings}}

IN WITNESS WHEREOF the parties have signed this Agreement on the date first written above.

LANDLORD: ____________________ ({{landlord_name}})

TENANT: ____________________ ({{tenant_name}})

WITNESSES:
1. ____________________
2. ____________________
""",
    },
    {
        "key": "mutual_nda",
        "title": "Mutual non-disclosure agreement",
        "category": "agreement",
        "description": "Two-way confidentiality agreement for business discussions, with DPDP Act and arbitration.",
        "fields": [
            _f("effective_date", "Effective date", source="today", kind="date"),
            _f("party_a", "First party", source="client.name"),
            _f("party_a_details", "First party details (constitution, address)", kind="longtext"),
            _f("party_b", "Second party", source="case.opposing_party"),
            _f("party_b_details", "Second party details (constitution, address)", kind="longtext"),
            _f("purpose", "Purpose of sharing information", hint="e.g. evaluating a possible supply arrangement"),
            _f("term", "Term of the agreement", default="2 (two) years"),
            _f("survival", "Confidentiality survives for", default="3 (three) years"),
            _f("seat", "Seat of arbitration / courts", source="client.city"),
        ],
        "ai": {},
        "body": """# MUTUAL NON-DISCLOSURE AGREEMENT

This Mutual Non-Disclosure Agreement (the "Agreement") is entered into on {{effective_date}} (the "Effective Date") between:

**{{party_a}}**, {{party_a_details}} ("Party A"); and
**{{party_b}}**, {{party_b_details}} ("Party B"),
(each a "Party" and together the "Parties").

The Parties wish to exchange confidential information for the purpose of {{purpose}} (the "Purpose").

1. **Confidential Information.** "Confidential Information" means all non-public information disclosed by a Party (the "Discloser") to the other (the "Recipient"), whether oral, written or electronic, that is marked or identified as confidential or would reasonably be understood to be confidential, including business plans, financial information, customer data, technical data, know-how and trade secrets.
2. **Exclusions.** Confidential Information does not include information that (a) is or becomes public without breach of this Agreement; (b) was lawfully known to the Recipient before disclosure; (c) is lawfully received from a third party without a duty of confidentiality; or (d) is independently developed by the Recipient without use of the Confidential Information.
3. **Obligations.** The Recipient shall (a) use the Confidential Information only for the Purpose; (b) disclose it only to its employees, officers and professional advisers who need to know it for the Purpose and are bound by confidentiality obligations no less protective than this Agreement; and (c) protect it with at least the care it uses for its own confidential information, and no less than reasonable care.
4. **Compelled disclosure.** If the Recipient is required by law, regulation or an order of a court or authority to disclose Confidential Information, it shall, where permitted, give the Discloser prompt written notice and disclose only what is legally required.
5. **Personal data.** Where Confidential Information includes personal data, the Recipient shall process it only for the Purpose and in compliance with the Digital Personal Data Protection Act, 2023 and other applicable law.
6. **Return or destruction.** On written request or on termination, the Recipient shall promptly return or destroy all Confidential Information and confirm this in writing, save copies it must retain by law.
7. **Term.** This Agreement remains in force for {{term}} from the Effective Date. The confidentiality obligations survive for {{survival}} after its expiry or termination.
8. **No licence.** Nothing in this Agreement grants any licence or right in the Confidential Information except as expressly stated.
9. **Remedies.** A breach of this Agreement may cause irreparable harm for which damages may not be an adequate remedy, and the Discloser may seek injunctive relief in addition to any other remedy available in law.
10. **Governing law and disputes.** This Agreement is governed by the laws of India. Any dispute shall be referred to arbitration by a sole arbitrator under the Arbitration and Conciliation Act, 1996, with the seat and venue at {{seat}}. Subject to this, the courts at {{seat}} shall have exclusive jurisdiction.
11. **General.** This Agreement is the entire agreement on its subject, may be amended only in writing signed by both Parties, and may be signed in counterparts, including electronically.

Signed for and on behalf of **{{party_a}}**
Name: ____________  Designation: ____________  Date: ____________

Signed for and on behalf of **{{party_b}}**
Name: ____________  Designation: ____________  Date: ____________
""",
    },
    {
        "key": "services_agreement",
        "title": "Services agreement",
        "category": "agreement",
        "description": "Agreement for professional or business services: scope, fees, IP, liability cap and termination.",
        "fields": [
            _f("effective_date", "Effective date", source="today", kind="date"),
            _f("client_party", "Client (receiving the services)", source="client.name"),
            _f("client_party_details", "Client details (constitution, address)", kind="longtext"),
            _f("provider", "Service provider", source="case.opposing_party"),
            _f("provider_details", "Service provider details (constitution, address)", kind="longtext"),
            _f("term", "Term", default="12 (twelve) months"),
            _f("fees", "Fees", hint="e.g. Rs. 2,00,000/- per month, or as per Schedule 1", kind="amount"),
            _f("invoice_schedule", "Invoicing", default="monthly in arrears"),
            _f("payment_days", "Payment within (days)", default="30 (thirty)"),
            _f("liability_cap_months", "Liability cap (months of fees)", default="12 (twelve)"),
            _f("termination_notice", "Notice to terminate for convenience", default="30 (thirty) days'"),
            _f("seat", "Seat of arbitration", source="client.city"),
        ],
        "ai": {
            "scope": "A clear description of the services and deliverables, as 1-3 sentences or a short list "
                     "written inline (a), (b), (c), from the instructions and facts.",
        },
        "body": """# SERVICES AGREEMENT

This Services Agreement (the "Agreement") is made on {{effective_date}} between **{{client_party}}**, {{client_party_details}} (the "Client"), and **{{provider}}**, {{provider_details}} (the "Service Provider").

1. **Services.** The Service Provider shall provide the following services (the "Services"): {{ai.scope}}
2. **Term.** This Agreement commences on {{effective_date}} and continues for {{term}}, unless terminated earlier under Clause 8.
3. **Fees and payment.** The Client shall pay the Service Provider {{fees}}. The Service Provider shall invoice {{invoice_schedule}}, and the Client shall pay each undisputed invoice within {{payment_days}} days of receipt. GST shall be payable in addition, against a valid tax invoice.
4. **Standard of performance.** The Service Provider shall perform the Services with due skill, care and diligence, in accordance with good industry practice and applicable law.
5. **Intellectual property.** Deliverables created specifically for the Client shall vest in the Client on payment. The Service Provider keeps its pre-existing materials and grants the Client a non-exclusive, perpetual licence to use them as part of the deliverables.
6. **Confidentiality and data protection.** Each party shall keep the other's confidential information confidential and use it only for this Agreement. Personal data shall be processed in compliance with the Digital Personal Data Protection Act, 2023.
7. **Limitation of liability.** Neither party is liable for indirect or consequential losses. Each party's aggregate liability under this Agreement shall not exceed the fees paid or payable in the {{liability_cap_months}} months preceding the claim, except for breach of confidentiality, fraud, or liability that cannot be limited by law.
8. **Termination.** Either party may terminate this Agreement (a) for convenience on {{termination_notice}} written notice; or (b) immediately by written notice if the other party commits a material breach not remedied within 15 (fifteen) days of notice. The Client shall pay for Services performed up to the date of termination.
9. **Independent contractor.** The Service Provider is an independent contractor. Nothing in this Agreement creates employment, partnership or agency.
10. **Force majeure.** Neither party is liable for delay or failure caused by events beyond its reasonable control, provided it notifies the other promptly and takes reasonable steps to mitigate.
11. **Governing law and disputes.** This Agreement is governed by the laws of India. Disputes shall be resolved by arbitration by a sole arbitrator under the Arbitration and Conciliation Act, 1996, seated at {{seat}}, conducted in English.
12. **General.** This Agreement is the entire agreement between the parties on its subject and may be amended only in writing signed by both parties.

For the Client: ____________________ (Name / Designation / Date)

For the Service Provider: ____________________ (Name / Designation / Date)
""",
    },
    {
        "key": "bail_application",
        "title": "Regular bail application (BNSS)",
        "category": "petition",
        "description": "Bail petition under Section 480 (Magistrate) or 483 (Sessions Court / High Court) BNSS.",
        "fields": [
            _f("court_name", "Court", source="case.court"),
            _f("year", "Year", source="year"),
            _f("fir_number", "FIR / Crime number", source="doc.fir"),
            _f("police_station", "Police station", source="doc.police_station"),
            _f("accused_name", "Accused (petitioner)", source="client.name"),
            _f("accused_address", "Accused's permanent address", source="client.location", kind="longtext"),
            _f("sections", "Offences alleged", source="case.sections"),
            _f("bail_section", "Bail provision", default="480", hint="480 (Magistrate) or 483 (Sessions Court / High Court)"),
            _f("arrest_date", "Date of arrest", kind="date"),
            _f("previous_applications", "Earlier bail applications", default="none", required=False),
            _f("place", "Place", source="client.city"),
            _f("today", "Date", source="today", kind="date"),
            _f("lawyer_name", "Advocate's name", source="lawyer.name"),
        ],
        "ai": {
            "facts": "One paragraph (3-5 sentences) summarising the prosecution case as alleged in the FIR, in neutral "
                     "terms, without admitting anything.",
            "grounds": "The grounds for bail as short lettered points (a), (b), (c) written inline or on separate "
                       "lines: e.g. false implication, nature of evidence, period in custody, investigation stage, "
                       "parity, no criminal antecedents. Use only grounds supported by the facts and instructions.",
        },
        "body": """# IN THE COURT OF {{court_name}}

**Bail Application No. ______ of {{year}}**
(Arising out of FIR / Crime No. {{fir_number}} of {{police_station}} Police Station)

{{accused_name}} ............ Petitioner / Accused

Versus

State, represented by the Station House Officer, {{police_station}} Police Station ............ Respondent

**PETITION FOR REGULAR BAIL UNDER SECTION {{bail_section}} OF THE BHARATIYA NAGARIK SURAKSHA SANHITA, 2023**

The Petitioner most respectfully submits:

1. The Petitioner is arrayed as an accused in FIR / Crime No. {{fir_number}} registered by {{police_station}} Police Station for alleged offences under {{sections}}. The Petitioner was arrested on {{arrest_date}} and remains in judicial custody.
2. {{ai.facts}}
3. **Grounds.** The Petitioner seeks bail on the following among other grounds:
{{ai.grounds}}
4. The Petitioner is a permanent resident of {{accused_address}} with deep roots in society. There is no likelihood of the Petitioner absconding or fleeing from justice.
5. The Petitioner undertakes to abide by any conditions this Hon'ble Court may impose, to cooperate with the investigation and trial, and not to tamper with evidence or influence any witness.
6. Earlier bail applications in respect of this crime: {{previous_applications}}.

**PRAYER**

It is therefore prayed that this Hon'ble Court may be pleased to enlarge the Petitioner on bail in FIR / Crime No. {{fir_number}} of {{police_station}} Police Station on such terms and conditions as this Hon'ble Court deems fit, and pass such other orders as may be just and proper.

Place: {{place}}
Date: {{today}}

{{lawyer_name}}
Counsel for the Petitioner
""",
    },
    {
        "key": "consumer_complaint",
        "title": "Consumer complaint (District Commission)",
        "category": "petition",
        "description": "Complaint under Section 35 of the Consumer Protection Act, 2019 for deficiency in service or "
                       "defective goods.",
        "fields": [
            _f("district", "District Commission at", source="client.district"),
            _f("year", "Year", source="year"),
            _f("client_name", "Complainant", source="client.name"),
            _f("client_address", "Complainant's address", source="client.location", kind="longtext"),
            _f("opposite_party", "Opposite party", source="case.opposing_party"),
            _f("opposite_party_address", "Opposite party's address", kind="longtext"),
            _f("transaction", "What was bought / availed", hint="e.g. purchased a refrigerator, booked a flat, availed insurance"),
            _f("amount", "Consideration paid", source="doc.amount", kind="amount"),
            _f("transaction_date", "Date of purchase / booking", kind="date"),
            _f("cause_dates", "Later dates of complaint / refusal", hint="e.g. 3 March 2026, when the refund was refused"),
            _f("jurisdiction_basis", "Basis of territorial jurisdiction",
               default="the Complainant resides and personally works within its limits"),
            _f("relief", "Main relief sought", hint="e.g. refund Rs. 85,000/- with interest at 9% per annum"),
            _f("compensation", "Compensation claimed", kind="amount"),
            _f("place", "Place", source="client.city"),
            _f("today", "Date", source="today", kind="date"),
            _f("lawyer_name", "Advocate's name", source="lawyer.name"),
        ],
        "ai": {
            "facts": "The facts of the complaint as 2-4 short paragraphs separated by blank lines: the purchase or "
                     "service, what went wrong, the complaints made and the opposite party's response.",
            "deficiency": "2-3 sentences explaining why these facts amount to deficiency in service, a defect in goods "
                          "or an unfair trade practice under the Consumer Protection Act, 2019.",
        },
        "body": """# BEFORE THE DISTRICT CONSUMER DISPUTES REDRESSAL COMMISSION, {{district}}

**Consumer Complaint No. ______ of {{year}}**

{{client_name}}, {{client_address}} ............ Complainant

Versus

{{opposite_party}}, {{opposite_party_address}} ............ Opposite Party

**COMPLAINT UNDER SECTION 35 OF THE CONSUMER PROTECTION ACT, 2019**

1. The Complainant is a "consumer" within the meaning of Section 2(7) of the Consumer Protection Act, 2019, having {{transaction}} from the Opposite Party for a consideration of {{amount}} on {{transaction_date}}.
2. {{ai.facts}}
3. **Deficiency in service / unfair trade practice.** {{ai.deficiency}}
4. **Cause of action.** The cause of action arose on {{transaction_date}} and subsequently on {{cause_dates}}. This complaint is filed within the period of two years prescribed by Section 69 of the Act.
5. **Jurisdiction.** This Hon'ble Commission has territorial jurisdiction under Section 34(2) of the Act as {{jurisdiction_basis}}, and pecuniary jurisdiction as the consideration paid is within the limit prescribed for District Commissions.
6. The Complainant has paid the prescribed fee.

**PRAYER**

The Complainant prays that this Hon'ble Commission may be pleased to direct the Opposite Party to:
(a) {{relief}};
(b) pay compensation of {{compensation}} for the mental agony, harassment and loss caused;
(c) pay the costs of this complaint; and
(d) grant such other relief as this Hon'ble Commission deems fit.

Place: {{place}}
Date: {{today}}

COMPLAINANT

{{lawyer_name}}
Advocate for the Complainant

**VERIFICATION**

I, {{client_name}}, the Complainant above named, verify that the contents of paragraphs 1 to 6 are true and correct to my knowledge and belief and that nothing material has been concealed. Verified at {{place}} on {{today}}.

COMPLAINANT
""",
    },
    {
        "key": "affidavit",
        "title": "General affidavit",
        "category": "affidavit",
        "description": "Sworn statement of facts with verification, for filing or for submission to an authority.",
        "fields": [
            _f("deponent_name", "Deponent", source="client.name"),
            _f("relation", "Son / daughter / spouse of", hint="e.g. S/o. Raman"),
            _f("age", "Age"),
            _f("deponent_address", "Deponent's address", source="client.location", kind="longtext"),
            _f("purpose", "Purpose of the affidavit", hint="e.g. to be produced before the Sub-Registrar"),
            _f("place", "Place", source="client.city"),
            _f("today", "Date", source="today", kind="date"),
        ],
        "ai": {
            "statements": "The statements of fact the deponent affirms, as short numbered-free sentences on separate "
                          "lines, written in the first person ('I state that ...'), only from the instructions.",
        },
        "body": """# AFFIDAVIT

I, {{deponent_name}}, {{relation}}, aged about {{age}} years, residing at {{deponent_address}}, do hereby solemnly affirm and state as follows:

1. I am the deponent herein, well acquainted with the facts stated below and competent to swear this affidavit, which is made {{purpose}}.
2. {{ai.statements}}
3. The statements made above are true to my knowledge and belief, and nothing material has been concealed.

Solemnly affirmed at {{place}} on {{today}}.

DEPONENT

**VERIFICATION**

Verified at {{place}} on {{today}} that the contents of this affidavit are true and correct to my knowledge and belief and that no part of it is false.

DEPONENT
""",
    },
]
TEMPLATE_BY_KEY = {t["key"]: t for t in TEMPLATES}

TEMPLATE_CATEGORIES = {
    "notice": "Notices",
    "agreement": "Agreements",
    "petition": "Petitions & applications",
    "affidavit": "Affidavits",
    "opinion": "Opinions & letters",
    "custom": "Your templates",
}

# Documents that can be drafted from instructions alone (no template).
FREEFORM_KINDS = {
    "legal_notice": "Legal notice",
    "agreement": "Agreement",
    "petition": "Petition / application",
    "written_statement": "Written statement / counter",
    "opinion": "Legal opinion",
    "letter": "Letter / email",
    "other": "Other document",
}


# ---------------------------------------------------------------- review playbooks
def _r(rule_id: str, topic: str, position: str, keywords: list[str], *, risk: str = "medium",
       required: bool = True, preferred: str = "") -> dict[str, Any]:
    return {"id": rule_id, "topic": topic, "position": position, "keywords": keywords, "risk": risk,
            "required": required, "preferred": preferred}


PLAYBOOKS: list[dict[str, Any]] = [
    {
        "key": "commercial_india",
        "name": "Commercial agreements (India)",
        "doc_kind": "agreement",
        "description": "Standard positions for service, supply and vendor agreements governed by Indian law.",
        "rules": [
            _r("liability_cap", "Limitation of liability",
               "Aggregate liability of each party is capped (ideally at 12 months' fees). No exposure to indirect or "
               "consequential losses.", ["liability", "liable", "aggregate", "cap", "consequential"], risk="high",
               preferred="Each party's aggregate liability under this Agreement shall not exceed the fees paid or "
                         "payable in the 12 (twelve) months preceding the claim. Neither party shall be liable for "
                         "indirect or consequential losses."),
            _r("indemnity", "Indemnity",
               "Indemnities are mutual, limited to third-party claims arising from breach, negligence or IP "
               "infringement, and subject to the liability cap.", ["indemnif", "hold harmless", "losses", "claims"],
               risk="high"),
            _r("payment_terms", "Payment terms",
               "Payment within 30 days of a valid invoice; late interest not above 18% per annum; disputed amounts "
               "can be withheld in good faith.", ["payment", "invoice", "pay", "interest", "fees"], risk="medium"),
            _r("price_change", "Price changes",
               "No unilateral price increase; price changes only by written amendment or a fixed annual escalation.",
               ["price", "prices", "revise", "escalat", "increase"], risk="high", required=False),
            _r("termination", "Termination",
               "Both parties may terminate for convenience on at least 30 days' notice, and for material breach not "
               "cured within 15-30 days.", ["terminat", "notice", "breach", "expiry"], risk="high"),
            _r("auto_renewal", "Renewal",
               "No automatic renewal unless either party can opt out on reasonable notice before renewal.",
               ["renew", "renewal", "extend", "extension"], risk="medium", required=False),
            _r("governing_law", "Governing law and jurisdiction",
               "Governed by the laws of India, with courts in the client's city.", ["governed", "governing law",
               "laws of", "jurisdiction", "courts"], risk="medium",
               preferred="This Agreement shall be governed by the laws of India, and the courts at [●] shall have "
                         "exclusive jurisdiction."),
            _r("dispute_resolution", "Dispute resolution",
               "Arbitration under the Arbitration and Conciliation Act, 1996 by a sole arbitrator, seated in India.",
               ["arbitra", "dispute", "mediation", "conciliation", "seat"], risk="medium"),
            _r("confidentiality", "Confidentiality",
               "Mutual confidentiality obligations that survive termination for at least 2 years.",
               ["confidential", "non-disclosure", "disclose"], risk="medium"),
            _r("data_protection", "Data protection",
               "Personal data handled in compliance with the Digital Personal Data Protection Act, 2023, with breach "
               "notification and deletion on termination.", ["personal data", "data protection", "privacy", "DPDP",
               "data"], risk="medium"),
            _r("ip_ownership", "Intellectual property",
               "Deliverables created for the client vest in the client on payment; supplier's pre-existing IP is "
               "licensed.", ["intellectual property", "ownership", "copyright", "deliverables", "licence", "license"],
               risk="medium", required=False),
            _r("non_compete", "Restraint of trade",
               "No post-termination non-compete on our client (generally void under Section 27 of the Indian "
               "Contract Act, 1872); non-solicitation limited to 12 months.", ["non-compete", "compete",
               "non-solicit", "solicit", "restrain"], risk="medium", required=False),
        ],
    },
    {
        "key": "lease_india",
        "name": "Residential lease (India)",
        "doc_kind": "lease",
        "description": "Tenant-side positions for residential rental and leave-and-licence agreements.",
        "rules": [
            _r("deposit", "Security deposit",
               "Refundable deposit of not more than two months' rent (in line with the Model Tenancy Act, 2021), "
               "refunded at handover with only itemised deductions.", ["deposit", "advance", "refund"], risk="high"),
            _r("rent", "Rent and escalation",
               "Fixed monthly rent; escalation, if any, not more than 5-10% on renewal.", ["rent", "escalat",
               "increase", "revision"], risk="medium"),
            _r("lock_in", "Lock-in period",
               "Lock-in, if any, not longer than 3 months for an 11-month term.", ["lock-in", "lock in",
               "minimum period"], risk="medium", required=False),
            _r("notice", "Notice to vacate",
               "Either party may terminate on one month's notice after any lock-in.", ["notice", "terminat",
               "vacate"], risk="high"),
            _r("repairs", "Repairs and maintenance",
               "Structural and major repairs are the landlord's responsibility; tenant bears minor repairs only.",
               ["repair", "maintenance", "upkeep"], risk="medium"),
            _r("entry", "Landlord's entry",
               "Landlord may enter only at reasonable times with at least 24 hours' notice.", ["inspect", "entry",
               "enter", "access"], risk="low", required=False),
            _r("stamp_duty", "Stamp duty and registration",
               "Stamp duty and registration costs shared equally, and the agreement duly stamped.", ["stamp",
               "registration", "register"], risk="low"),
        ],
    },
    {
        "key": "nda_india",
        "name": "Non-disclosure agreements",
        "doc_kind": "nda",
        "description": "Positions for mutual and one-way NDAs.",
        "rules": [
            _r("mutuality", "Mutuality",
               "Obligations apply equally to both parties.", ["mutual", "each party", "both parties", "recipient",
               "discloser"], risk="medium"),
            _r("definition", "Definition of confidential information",
               "Covers marked or reasonably confidential information, not 'all information' of any kind.",
               ["confidential information", "means"], risk="medium"),
            _r("exclusions", "Standard exclusions",
               "Excludes public, already known, independently developed and third-party information.",
               ["public", "independently developed", "already known", "exclusion", "does not include"], risk="high"),
            _r("term", "Term and survival",
               "Confidentiality survives 2-5 years after termination (longer only for trade secrets).", ["term",
               "survive", "years", "period"], risk="medium"),
            _r("return", "Return or destruction",
               "Information returned or destroyed on request, with a retention exception for legal requirements.",
               ["return", "destroy", "destruction"], risk="low", required=False),
            _r("remedies", "Remedies",
               "Injunctive relief available; no penalty or liquidated damages clause.", ["injunct", "remed",
               "damages", "penalty"], risk="medium"),
            _r("law", "Governing law",
               "Indian law with arbitration or courts in India.", ["governed", "laws of", "jurisdiction",
               "arbitra"], risk="medium"),
        ],
    },
]
PLAYBOOK_BY_KEY = {p["key"]: p for p in PLAYBOOKS}


# ---------------------------------------------------------------- table review presets
TABLE_PRESETS: list[dict[str, Any]] = [
    {
        "key": "commercial",
        "label": "Commercial agreements",
        "columns": ["Parties", "Effective date", "Term and renewal", "Fees and payment terms", "Liability cap",
                    "Termination", "Governing law", "Dispute resolution"],
    },
    {
        "key": "lease",
        "label": "Leases",
        "columns": ["Landlord", "Tenant", "Premises", "Monthly rent", "Security deposit", "Lock-in period",
                    "Notice period", "Rent escalation"],
    },
    {
        "key": "litigation",
        "label": "Case record",
        "columns": ["Document type", "Date", "Parties", "Key facts or allegations", "Amounts", "Next date",
                    "Relief sought or ordered"],
    },
]
