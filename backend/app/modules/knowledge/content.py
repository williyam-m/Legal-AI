"""Plain-language guides to Indian law and procedure (India-first, with Tamil Nadu specifics).

Each body uses level-2 headings; sections become retrieval chunks. Guides explain the law in
general terms - they are not legal advice for a particular case.
"""
from __future__ import annotations

CATEGORIES: dict[str, str] = {
    "courts": "Courts & procedure",
    "criminal": "Police & criminal law",
    "family": "Family",
    "property": "Property & housing",
    "money": "Money & business",
    "consumer": "Consumer & everyday",
    "work": "Work & employment",
    "rights": "Rights & remedies",
}

ARTICLES: list[dict] = [
    {
        "slug": "indian-court-system",
        "title": "How the Indian court system works",
        "category": "courts",
        "practice_areas": ["civil", "criminal", "constitutional"],
        "tags": ["supreme court", "high court", "district court", "magistrate", "tribunal", "hierarchy"],
        "summary": "From the Magistrate and Civil Judge up to the High Court and the Supreme Court - who hears what.",
        "body": """
## The three levels
India has a single, integrated judiciary. At the top is the **Supreme Court of India** in New Delhi. Each state (or group of states) has a **High Court** - there are 25 High Courts. Below them, every district has **District and Sessions Courts** and **subordinate courts**.

## Civil courts in a district
Civil disputes (money, property, contracts, injunctions) start in the court that has both territorial and pecuniary (value-based) jurisdiction. In most states the ladder is: Junior Civil Judge / Munsif -> Senior Civil Judge / Sub-Judge -> Principal District Judge. Metropolitan cities such as Chennai also have a **City Civil Court** and a **Small Causes Court** (tenancy and small claims). Commercial disputes of specified value go to **Commercial Courts**.

## Criminal courts in a district
Criminal cases are heard by **Judicial Magistrates** (most offences, bail in many cases, cheque bounce complaints) and the **Court of Session** (serious offences such as murder, rape and dacoity). Under the Bharatiya Nagarik Suraksha Sanhita (BNSS), the classes of criminal courts are Courts of Session, Judicial Magistrates of the first and second class, and Executive Magistrates.

## Specialised courts and tribunals
Many disputes go to specialised forums: Family Courts (divorce, maintenance, custody), Consumer Commissions, Motor Accident Claims Tribunals, Labour Courts, Debts Recovery Tribunals, the National Company Law Tribunal, Rent Controllers, RERA and tax tribunals. Special Courts hear POCSO, NDPS and SC/ST (Prevention of Atrocities) cases.

## Appeals
A party unhappy with a judgment can usually appeal to the next higher court within the limitation period. High Courts also hear writ petitions under Article 226, and the Supreme Court hears appeals, Special Leave Petitions under Article 136 and writs under Article 32.

## Lok Adalats
Lok Adalats settle cases by compromise. There is no court fee, a settlement becomes a binding award, and no appeal lies against it.
""",
    },
    {
        "slug": "check-case-status-ecourts",
        "title": "Checking your case status and the CNR number",
        "category": "courts",
        "practice_areas": ["civil", "criminal", "family"],
        "tags": ["cnr", "ecourts", "case status", "cause list", "next date"],
        "summary": "Every case in a district court gets a 16-character CNR number you can use to track it online.",
        "body": """
## What is a CNR number?
The Case Number Record (CNR) is a unique 16-character number given to every case in district and subordinate courts, for example TNCH010012342024. The first letters identify the state and the court establishment. It never changes, even if the case moves between courts in the same establishment.

## Where to check status
You can track a case on the eCourts Services website or the eCourts Services mobile app using the CNR number, the case number, a party name or an advocate name. You will see the next date of hearing, the stage of the case, and copies of orders once they are uploaded. High Courts and the Supreme Court have their own case status pages.

## Cause list
The cause list is the list of cases the court will take up on a day. It is usually published the previous evening. Each case has an item number - the order in which it may be called.

## Reading the "next date"
When a case is "posted to" or "adjourned to" a date, that is the next hearing. Adjournments are common; one hearing rarely finishes a case. Always confirm with your lawyer whether you must attend personally.
""",
    },
    {
        "slug": "court-hearing-day-guide",
        "title": "What to expect on a hearing day",
        "category": "courts",
        "practice_areas": ["civil", "criminal", "family"],
        "tags": ["hearing", "attend court", "adjournment", "evidence", "witness"],
        "summary": "A practical checklist for clients attending court: timing, documents, conduct and what usually happens.",
        "body": """
## Before the day
Confirm with your lawyer whether your presence is required, the court hall number and the item number on the cause list. Keep original documents, copies, and a government photo ID ready.

## On the day
Reach the court at least 30 minutes early. Courts usually begin around 10:30 AM. Dress neatly, keep your phone silent, and wait outside the court hall until your case is called. Stand when the judge enters and when you speak to the court. Answer only what is asked, calmly and truthfully.

## What usually happens
Many hearings are short: the court may record appearance, give time to file a reply, mark documents or fix the next date. In evidence hearings, witnesses are examined in chief and cross-examined. Final arguments happen near the end of the case.

## If you cannot attend
Tell your lawyer as early as possible. In criminal cases an accused on bail must normally appear on every date unless the court exempts personal appearance; missing a date without permission can lead to a warrant.

## After the hearing
Note the next date and anything you must do before it. Your lawyer can share the order once it is uploaded.
""",
    },
    {
        "slug": "new-criminal-laws-bns-bnss-bsa",
        "title": "The new criminal laws: BNS, BNSS and BSA",
        "category": "criminal",
        "practice_areas": ["criminal", "cyber"],
        "tags": ["bns", "bnss", "bsa", "ipc", "crpc", "evidence act", "1 july 2024"],
        "summary": "From 1 July 2024 three new laws replaced the IPC, CrPC and Evidence Act. Here is what changed.",
        "body": """
## Which laws changed?
From **1 July 2024**:
- the **Bharatiya Nyaya Sanhita, 2023 (BNS)** replaced the Indian Penal Code (offences and punishments);
- the **Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)** replaced the Code of Criminal Procedure (FIR, arrest, bail, trial);
- the **Bharatiya Sakshya Adhiniyam, 2023 (BSA)** replaced the Indian Evidence Act.

## Which law applies to my case?
Offences committed before 1 July 2024 are generally charged under the IPC. Proceedings that were already pending continue under the old procedure, while new proceedings follow the BNSS. Your lawyer will check which provisions apply.

## Common section changes
Murder is now BNS 103 (was IPC 302), cheating is BNS 318 (IPC 420), cruelty by husband or relatives is BNS 85 and 86 (IPC 498A), criminal intimidation is BNS 351 (IPC 506). The FIR provision is BNSS 173 (CrPC 154), anticipatory bail is BNSS 482 (CrPC 438), and quashing by the High Court is BNSS 528 (CrPC 482).

## Key changes for citizens
- **Zero FIR and e-FIR**: an FIR can be registered at any police station, and information can be given electronically (an e-FIR must be signed within 3 days).
- A **free copy of the FIR** must be given to the informant.
- **Videography** of search and seizure, and forensic investigation for offences punishable with 7 years or more.
- Victims must be informed of the progress of investigation within 90 days.
- Time limits: copies of documents to the accused within 14 days, and judgment within 30 days of arguments (extendable to 45 days).
- **Community service** is a new punishment for some minor offences.
- Hearings and trials may be held in electronic mode.
""",
    },
    {
        "slug": "how-to-file-fir",
        "title": "How to file an FIR (police complaint)",
        "category": "criminal",
        "practice_areas": ["criminal", "cyber"],
        "tags": ["fir", "zero fir", "e-fir", "police station", "cognizable", "complaint", "section 173"],
        "summary": "Your right to have an FIR registered, the Zero FIR, and what to do if the police refuse.",
        "body": """
## Cognizable and non-cognizable offences
For **cognizable** offences (serious offences like theft, assault, cheating, rape, murder) the police must register an FIR and can investigate without a court's permission. For **non-cognizable** offences the police record the information in a register and refer you to the Magistrate (BNSS 174).

## Filing the FIR (BNSS 173)
Go to the police station and give the information orally or in writing; it can also be given electronically (e-FIR, which you must sign within 3 days). The information is written down, read over to you, and you sign it. You are entitled to a **free copy** of the FIR. Note the FIR number and police station.

## Zero FIR
You can report a cognizable offence at **any** police station, regardless of where it happened. The station registers it and transfers it to the station with jurisdiction.

## Preliminary enquiry
For offences punishable with 3 years or more but less than 7 years, the police may conduct a preliminary enquiry (with a senior officer's permission) to see if there is a prima facie case, to be completed within 14 days.

## If the police refuse
1. Send the information in writing, by post or online, to the **Superintendent of Police** (BNSS 173(4)).
2. If that does not work, file an application before the **Judicial Magistrate** under BNSS 175(3), supported by an affidavit, asking the court to direct investigation.
3. Women can report offences against them to a woman officer, and can call **112** (emergency) or **181** (women helpline).

## What to keep
Write down dates, times, places and names, keep screenshots, bills, medical records and photos, and share copies with your lawyer.
""",
    },
    {
        "slug": "rights-on-arrest",
        "title": "Your rights if you or a family member is arrested",
        "category": "criminal",
        "practice_areas": ["criminal"],
        "tags": ["arrest", "custody", "24 hours", "lawyer", "police", "remand", "women", "section 35"],
        "summary": "Grounds of arrest, informing family, meeting a lawyer, and production before a Magistrate within 24 hours.",
        "body": """
## Arrest is not automatic
For offences punishable with up to 7 years, the police should first issue a **notice of appearance** (BNSS 35(3)) instead of arresting, unless arrest is truly necessary. The Supreme Court in Arnesh Kumar (2014) and Satender Kumar Antil (2022) directed that arrests in such cases must not be routine.

## Rights at the time of arrest
- To be told the **grounds of arrest** and, for bailable offences, the right to bail (BNSS 47).
- The police must **inform a relative or friend** you nominate, and the arrest details are displayed at the police station and district control room (BNSS 48).
- To **meet an advocate of your choice during interrogation**, though not necessarily throughout (BNSS 38).
- To a **medical examination** (BNSS 53).
- Police must wear clear identification and prepare an arrest memo signed by a witness (D.K. Basu guidelines).

## The 24-hour rule
An arrested person must be produced before the nearest Magistrate within **24 hours**, excluding travel time (BNSS 58). Detention beyond this needs a Magistrate's remand order.

## Women
A woman should ordinarily be arrested only by or in the presence of a woman officer, and not after sunset or before sunrise except in exceptional circumstances with a Magistrate's prior permission.

## Senior citizens and the infirm
For offences punishable with less than 3 years, a person who is infirm or above 60 years cannot be arrested without the permission of an officer of at least DSP rank (BNSS 35(7)).

## What family members should do
Note the police station and officer's name, contact a criminal lawyer immediately, keep ID and address proofs of the person ready (useful for bail), and do not sign blank papers. Free legal aid is available for persons in custody - call **15100**.
""",
    },
    {
        "slug": "bail-in-india",
        "title": "Bail: regular, anticipatory and default bail",
        "category": "criminal",
        "practice_areas": ["criminal"],
        "tags": ["bail", "anticipatory bail", "default bail", "bailable", "non-bailable", "surety", "bond"],
        "summary": "When bail is a right, how bail applications work, and the timelines for default bail.",
        "body": """
## Bailable and non-bailable offences
In a **bailable** offence, bail is a right - the police or court must release the person on furnishing a bail bond. In a **non-bailable** offence, bail is at the court's discretion. The court considers the nature of the accusation, the evidence, the chance of the accused fleeing or influencing witnesses, and criminal antecedents. The guiding principle is "bail is the rule, jail is the exception".

## Regular bail
After arrest, a bail application is filed before the Magistrate (BNSS 480) or the Sessions Court or High Court (BNSS 483). The Public Prosecutor may object. If bail is granted, the court fixes the bond amount, sureties and conditions such as reporting to the police station or not leaving the city.

## Anticipatory bail (BNSS 482)
If you fear arrest in a non-bailable offence, you can apply to the Sessions Court or High Court for anticipatory bail. The court may grant interim protection until the final hearing, and conditions usually include joining the investigation when called.

## Default (statutory) bail
If the police do not file the chargesheet within **90 days** (offences punishable with death, life imprisonment or 10 years or more) or **60 days** (other offences), the accused gets an indefeasible right to bail, provided they apply before the chargesheet is filed (BNSS 187(3)).

## Long detention as an undertrial (BNSS 479)
An undertrial who has spent half the maximum sentence in custody must be released on bail; a first-time offender, one-third. This does not apply to offences punishable with death or life imprisonment.

## Sureties and bonds
A surety is a person who guarantees that the accused will appear. Sureties usually need ID, address proof and proof of property or income. Your lawyer will tell you exactly what the court requires.
""",
    },
    {
        "slug": "criminal-trial-process",
        "title": "Stages of a criminal case, from FIR to judgment",
        "category": "criminal",
        "practice_areas": ["criminal"],
        "tags": ["chargesheet", "charges", "trial", "evidence", "cross-examination", "judgment", "acquittal"],
        "summary": "Investigation, chargesheet, framing of charges, evidence, arguments and judgment - explained simply.",
        "body": """
## Investigation
After the FIR, the police collect evidence, record statements (BNSS 180) and may arrest the accused. Statements before a Magistrate can be recorded under BNSS 183.

## Chargesheet (police report)
On completing investigation the police file a final report under BNSS 193 - either a chargesheet listing evidence and witnesses, or a closure report. The informant must be told the result.

## Cognizance and summons
The court examines the report, takes cognizance and summons the accused. The accused receives copies of the police report and documents within 14 days of appearance (BNSS 230).

## Charges or discharge
The judge hears both sides and either frames charges or discharges the accused if there is no sufficient ground. Charges are read out and the accused pleads guilty or claims trial.

## Evidence
Prosecution witnesses are examined and cross-examined by the defence. The court then questions the accused about the evidence against them (BNSS 351). The defence may examine its own witnesses.

## Arguments and judgment
After final arguments, the court pronounces judgment - acquittal or conviction. In Sessions trials, judgment should be given within 30 days of the end of arguments, extendable to 45 days. After a conviction, the court hears the accused on sentence.

## Appeals
An appeal against conviction is usually filed within 30 days in the Sessions Court or 60 days in the High Court. Victims can also appeal against acquittal.
""",
    },
    {
        "slug": "cheque-bounce-section-138",
        "title": "Cheque bounce cases under Section 138 of the NI Act",
        "category": "money",
        "practice_areas": ["cheque_bounce", "banking", "civil"],
        "tags": ["cheque bounce", "section 138", "ni act", "legal notice", "dishonour", "return memo", "143a"],
        "summary": "The strict timelines - 30 days for notice, 15 days to pay, one month to file - and what the court can order.",
        "body": """
## When is it an offence?
Under Section 138 of the Negotiable Instruments Act, 1881, issuing a cheque for a legally enforceable debt that bounces for insufficient funds (or exceeds the arrangement with the bank) is an offence, if the following steps are followed.

## The timeline that must be followed
1. **Present the cheque** within its validity - 3 months from the date on the cheque.
2. On dishonour, the bank gives a **return memo**.
3. Send a written **legal notice** demanding payment within **30 days** of receiving the return memo.
4. The drawer has **15 days** from receiving the notice to pay.
5. If unpaid, file the complaint before the Magistrate within **one month** after the 15 days end (Section 142). Delay can sometimes be condoned for sufficient cause.

## Where to file
In the court that has jurisdiction over the bank branch where the payee (the person who received the cheque) maintains the account in which the cheque was deposited.

## What the court can do
- Punishment: imprisonment up to **2 years**, or fine up to **twice the cheque amount**, or both.
- **Interim compensation** up to 20% of the cheque amount during trial (Section 143A).
- On appeal against conviction, the appellate court can order a deposit of at least 20% of the fine or compensation (Section 148).
- The offence is **compoundable** - the parties can settle at any stage.

## Documents to keep ready
The original cheque, the return memo, a copy of the legal notice with postal or courier proof, proof of delivery, and documents showing the debt (agreement, invoices, bank transfers, messages).
""",
    },
    {
        "slug": "divorce-in-india",
        "title": "Divorce in India: mutual consent and contested divorce",
        "category": "family",
        "practice_areas": ["family"],
        "tags": ["divorce", "mutual consent", "13b", "family court", "cooling off", "alimony", "special marriage act"],
        "summary": "Which law applies, how mutual consent divorce works, the six-month period, and grounds for contested divorce.",
        "body": """
## Which law applies
Divorce depends on the personal law of the parties or the law under which the marriage was registered: the **Hindu Marriage Act, 1955** (Hindus, Sikhs, Jains, Buddhists), the **Special Marriage Act, 1954** (inter-faith or civil marriages), the **Indian Divorce Act, 1869** (Christians), the **Parsi Marriage and Divorce Act, 1936**, and Muslim personal law with the Dissolution of Muslim Marriages Act, 1939. Cases are heard by the Family Court.

## Divorce by mutual consent
Under Section 13B of the Hindu Marriage Act (Section 28 of the Special Marriage Act), spouses who have lived separately for at least **one year** and agree that the marriage should end can file a joint petition. They usually settle alimony, return of belongings, child custody and visitation in writing first.
- **First motion**: both spouses appear and their statements are recorded.
- **Cooling-off period**: six months - the Supreme Court has held that it can be waived in suitable cases (Amardeep Singh v. Harveen Kaur, 2017).
- **Second motion**: both confirm consent, and the court grants the decree.

## Contested divorce
One spouse files on grounds such as cruelty, adultery, desertion for at least two years, conversion, serious mental disorder, or not being heard of for seven years. The Family Court first refers the parties to counselling or mediation. If that fails, both sides file pleadings and lead evidence. Contested cases take longer.

## Money and children
Interim maintenance and litigation costs can be claimed during the case (Section 24 HMA), and permanent alimony at the end (Section 25). Custody is decided on the welfare of the child.

## Triple talaq
Instant triple talaq (talaq-e-biddat) is void and a punishable offence under the Muslim Women (Protection of Rights on Marriage) Act, 2019.
""",
    },
    {
        "slug": "maintenance-for-wife-children-parents",
        "title": "Maintenance for wife, children and parents",
        "category": "family",
        "practice_areas": ["family"],
        "tags": ["maintenance", "section 144", "125 crpc", "interim maintenance", "alimony", "child support"],
        "summary": "Who can claim maintenance under BNSS 144 and other laws, interim maintenance, and how the amount is decided.",
        "body": """
## Who can claim (BNSS 144, earlier CrPC 125)
A wife who cannot maintain herself, minor children (and adult children with disabilities), and parents who cannot maintain themselves can claim monthly maintenance from a person with sufficient means who neglects or refuses to maintain them. A divorced wife who has not remarried also counts as a wife for this purpose.

## Where and how
The application is filed in the Family Court (or Magistrate's court where there is no Family Court) where the applicant or respondent lives. The court can order **interim maintenance** during the case. There is no upper limit on the amount.

## How the amount is decided
Courts look at the income and assets of both sides, the reasonable needs and lifestyle of the claimant, children's education and medical expenses, and the respondent's liabilities. In Rajnesh v. Neha (2020) the Supreme Court made it compulsory for both parties to file an **affidavit of assets and liabilities**, and held that maintenance is payable from the date of the application.

## Other laws
Maintenance can also be claimed under the Hindu Adoptions and Maintenance Act, 1956, the Hindu Marriage Act (Sections 24 and 25), and the Protection of Women from Domestic Violence Act, 2005 (Section 20). Senior citizens can approach the Maintenance Tribunal under the Senior Citizens Act, 2007.

## If payments stop
The court can issue a warrant to recover arrears, and the defaulter can be sent to jail for each month of default after recovery fails. Keep a record of payments received.
""",
    },
    {
        "slug": "domestic-violence-protection",
        "title": "Protection from domestic violence (PWDVA 2005)",
        "category": "family",
        "practice_areas": ["family", "criminal"],
        "tags": ["domestic violence", "pwdva", "protection order", "residence", "protection officer", "498a", "cruelty"],
        "summary": "What counts as domestic violence, the orders a Magistrate can pass, and how to get urgent help.",
        "body": """
## What counts as domestic violence
The Protection of Women from Domestic Violence Act, 2005 covers physical, sexual, verbal and emotional, and **economic abuse** - including dowry harassment and being thrown out of the shared home - by a husband, live-in partner or their relatives.

## Reliefs the Magistrate can grant
- **Protection orders** stopping the abuser from committing violence or contacting the woman (Section 18).
- **Residence orders** protecting her right to live in the shared household (Section 19).
- **Monetary relief** for expenses, loss of earnings and medical costs (Section 20).
- **Custody** of children (Section 21) and **compensation** (Section 22).
- Urgent **interim and ex parte orders** (Section 23).

## How to apply
Apply to the Magistrate directly, through a lawyer, or through the **Protection Officer** of the district, who records a Domestic Incident Report. The first hearing is usually within 3 days, and the Act aims to decide the case within 60 days.

## Criminal remedies
Cruelty by a husband or his relatives is an offence under BNS 85 and 86 (earlier IPC 498A). Dowry demands are punishable under the Dowry Prohibition Act, 1961.

## Get help now
In an emergency call **112**. The Women Helpline is **181**. One Stop Centres (Sakhi) in every district give shelter, medical, legal and counselling support. Free legal aid is available on **15100**.
""",
    },
    {
        "slug": "child-custody",
        "title": "Child custody and guardianship",
        "category": "family",
        "practice_areas": ["family"],
        "tags": ["custody", "guardianship", "visitation", "welfare of child", "guardians and wards act"],
        "summary": "How courts decide custody, the kinds of custody orders, and visitation rights.",
        "body": """
## The governing principle
In every custody dispute the **welfare of the child** is the paramount consideration - more important than the rights of either parent. Courts consider the child's age, health, education, emotional bonds, stability of each home, and, for older children, the child's own wishes.

## The laws
The **Guardians and Wards Act, 1890** applies to all communities. Hindus are also governed by the **Hindu Minority and Guardianship Act, 1956**, under which custody of a child below five years is ordinarily with the mother. Custody can also be decided in divorce proceedings and under the Domestic Violence Act.

## Kinds of orders
- **Physical custody** with one parent and **visitation** for the other (weekends, holidays, video calls).
- **Joint custody** where both parents share time and decisions.
- **Interim custody** while the case is pending.

## Practical tips
Keep records of school, medical care and day-to-day involvement. Never prevent the other parent's court-ordered visitation - courts take such conduct seriously. Mediation often produces parenting plans that work better for children than contested orders.
""",
    },
    {
        "slug": "buying-property-title-check",
        "title": "Buying property: title checks, registration and stamp duty",
        "category": "property",
        "practice_areas": ["property", "documentation"],
        "tags": ["sale deed", "encumbrance certificate", "patta", "registration", "stamp duty", "title", "tamil nadu"],
        "summary": "Documents to verify before you buy, why registration matters, and Tamil Nadu specifics like EC and patta.",
        "body": """
## Verify the title first
Ask for the **chain of title deeds** for at least 30 years, so you can see how ownership passed to the seller. Check that the seller's name matches revenue records, that there are no pending cases, and that all co-owners or legal heirs sign.

## Key documents (Tamil Nadu)
- **Encumbrance Certificate (EC)**: shows registered transactions such as sales and mortgages on the property; available online from the Registration Department (TNREGINET).
- **Patta and Chitta**: revenue records showing ownership and land details; **A-register / adangal** for agricultural land.
- **Approved building plan** and planning permission (CMDA in Chennai, DTCP elsewhere), and the completion certificate for buildings.
- Property tax receipts and electricity bills.

## Registration is essential
Under the Registration Act, 1908, a sale, gift or lease of more than one year of immovable property must be **registered** at the Sub-Registrar's office. An unregistered sale deed does not transfer ownership. Stamp duty and registration fees are paid on the guideline value or the sale price, whichever is higher.

## Apartments and builders
Check that the project is registered with the state **RERA** (TNRERA in Tamil Nadu). Under RERA, a builder must use carpet area for sale, keep 70% of buyers' money in a separate account, and pay interest or refund if possession is delayed.

## Inheritance
Daughters have equal coparcenary rights in Hindu joint family property by birth (Hindu Succession Act as amended in 2005; Vineeta Sharma, 2020). Inherited property may need a legal heirship certificate and mutation of revenue records.
""",
    },
    {
        "slug": "tenancy-and-rent",
        "title": "Tenancy, rent agreements and eviction",
        "category": "property",
        "practice_areas": ["property"],
        "tags": ["rent", "tenant", "landlord", "eviction", "security deposit", "rent authority", "tamil nadu"],
        "summary": "Written agreements, deposits, eviction grounds, and Tamil Nadu's Rent Authority, Rent Court and Rent Tribunal.",
        "body": """
## Put it in writing
In Tamil Nadu, the Tamil Nadu Regulation of Rights and Responsibilities of Landlords and Tenants Act, 2017 requires every tenancy to be in a **written agreement** that is intimated to the **Rent Authority**. The agreement should state the rent, deposit, period, maintenance responsibilities and notice period. Leases longer than one year must be registered.

## Security deposit and rent increases
The Act limits the security deposit for residential premises (three months' rent in Tamil Nadu). Rent can be revised as agreed in the tenancy agreement. Keep rent receipts or bank transfer records.

## Eviction
A landlord cannot throw a tenant out or cut off water or electricity on their own. Eviction requires an order of the **Rent Court**, on grounds such as non-payment of rent, sub-letting without consent, misuse or damage of the premises, or the landlord's bona fide need. Appeals go to the **Rent Tribunal**.

## Tenants' obligations
Pay rent on time, use the premises for the agreed purpose, allow inspection with notice, and hand back possession at the end of the tenancy. Keep move-in photographs to settle deposit disputes.

## Other states
Each state has its own rent law. The Model Tenancy Act, 2021 is a template that states may adopt.
""",
    },
    {
        "slug": "consumer-complaints",
        "title": "Consumer complaints: refunds, defects and deficient service",
        "category": "consumer",
        "practice_areas": ["consumer"],
        "tags": ["consumer commission", "consumer protection act 2019", "e-daakhil", "refund", "deficiency", "1915"],
        "summary": "Where to file, filing fees, the two-year limit, and how the Consumer Commission process works.",
        "body": """
## Who is a consumer?
Anyone who buys goods or hires services for consideration (not for resale or commercial purposes). Online purchases are covered. Complaints can be about defective goods, deficient services, unfair trade practices, overcharging or misleading advertisements.

## Where to file (Consumer Protection Act, 2019)
Based on the value paid for the goods or services:
- **District Commission**: up to Rs 50 lakh;
- **State Commission**: above Rs 50 lakh up to Rs 2 crore;
- **National Commission (NCDRC)**: above Rs 2 crore.
You can file where you live or work, and complaints can be filed online on the government's consumer e-filing portal (e-Daakhil).

## Fees, time limit and lawyers
There is **no fee for claims up to Rs 5 lakh**. Complaints must be filed within **two years** of the cause of action. You can argue your own case, though a lawyer helps in complex matters.

## Before filing
Write to the company with your bill and details and ask for a refund, replacement or repair. You can also call the **National Consumer Helpline (1915)**, which mediates many complaints.

## The process
The Commission admits the complaint and issues notice. The opposite party must reply within 30 days (extendable by 15 days). Both sides file evidence by affidavit, and after arguments the Commission can order a refund, replacement, compensation, and costs. The Act aims for disposal within 3 months (5 months if testing is needed). An appeal from the District Commission lies to the State Commission within 45 days.
""",
    },
    {
        "slug": "motor-accident-claims",
        "title": "Motor accident compensation claims (MACT)",
        "category": "consumer",
        "practice_areas": ["motor_accident"],
        "tags": ["accident", "mact", "compensation", "insurance", "hit and run", "section 166", "no fault"],
        "summary": "Claiming compensation for road accident injury or death, the six-month limit, and no-fault and hit-and-run payments.",
        "body": """
## Immediately after an accident
Get medical help first - call **112**. Report the accident to the police so an FIR is registered. Under the national cashless treatment scheme, accident victims can receive cashless treatment up to Rs 1.5 lakh for up to 7 days at designated hospitals. Good Samaritans who help victims are protected from harassment (Section 134A, Motor Vehicles Act).

## The claim
A claim petition is filed before the **Motor Accident Claims Tribunal (MACT)** under Section 166 of the Motor Vehicles Act, 1988 by the injured person or the legal heirs of the deceased. It must be filed within **six months** of the accident. The police file the accident reports with the Tribunal, and the insurer is made a party.

## How compensation is calculated
The Tribunal considers loss of income (using the victim's age, income and future prospects), medical expenses, disability, pain and suffering, loss of consortium and funeral expenses. Interest is usually awarded from the date of the petition.

## No-fault and hit-and-run
- In case of death or grievous hurt, fixed compensation is payable without proving negligence (Section 164): Rs 5 lakh for death and Rs 2.5 lakh for grievous hurt.
- For **hit-and-run** accidents where the vehicle is not traced, compensation of Rs 2 lakh for death and Rs 50,000 for grievous hurt is paid from the Motor Vehicle Accident Fund (Section 161).

## Documents to collect
FIR, medical records and bills, disability certificate, income proof (salary slips, ITR), age proof, death certificate and post-mortem report where applicable, and the vehicle and insurance details.
""",
    },
    {
        "slug": "employment-termination-wages-gratuity",
        "title": "Wrongful termination, unpaid wages, PF and gratuity",
        "category": "work",
        "practice_areas": ["labour"],
        "tags": ["termination", "salary", "gratuity", "pf", "labour court", "labour codes", "conciliation"],
        "summary": "Remedies for workers: conciliation, Labour Court, gratuity rules, and the new Labour Codes.",
        "body": """
## The legal framework
The four **Labour Codes** - on Wages, Industrial Relations, Social Security, and Occupational Safety, Health and Working Conditions - came into force on 21 November 2025, consolidating 29 older labour laws such as the Industrial Disputes Act, 1947 and the Payment of Gratuity Act, 1972. Disputes that arose earlier may still be decided under the old laws, so check with your lawyer.

## Termination and disputes
If a "workman" is dismissed, retrenched or otherwise terminated unfairly, they can raise an industrial dispute. The process usually begins with **conciliation** before the Labour Officer. If the dispute is not settled, it can go to the **Labour Court or Industrial Tribunal**; workers can approach the tribunal directly once the conciliation period ends without settlement. Managerial and supervisory employees typically use civil courts or arbitration under their employment contract.

## Unpaid wages
Wages must be paid on time and without unauthorised deductions. Claims can be filed with the authority under the wage law. Keep appointment letters, payslips, bank statements, attendance records and emails.

## Gratuity
Gratuity is generally payable on leaving after **five years** of continuous service, at 15 days' wages for every completed year, subject to the ceiling of Rs 20 lakh. Under the Code on Social Security, fixed-term employees become eligible after one year. The employer must pay within 30 days of it becoming payable; disputes go to the Controlling Authority.

## Provident Fund
PF withdrawals, transfers and grievances can be handled online through the EPFO portal (UAN) and the EPFiGMS grievance system.

## Sexual harassment at work
Under the POSH Act, 2013, a complaint can be made to the employer's **Internal Committee** within 3 months of the incident. Workplaces with fewer than 10 employees are covered by the district **Local Committee**.
""",
    },
    {
        "slug": "cyber-fraud-what-to-do",
        "title": "Online fraud and cyber crime: what to do",
        "category": "criminal",
        "practice_areas": ["cyber", "criminal", "banking"],
        "tags": ["cyber crime", "online fraud", "1930", "upi fraud", "digital arrest", "it act", "identity theft"],
        "summary": "Report within the golden hour on 1930, freeze the money, and know which laws apply.",
        "body": """
## Act within the "golden hour"
If money is stolen through UPI, card, net banking or a fake investment app, call the **National Cyber Crime Helpline 1930** or file a complaint on **cybercrime.gov.in** immediately. Quick reporting lets banks freeze the money in the fraudster's account. Also inform your own bank and block cards or UPI.

## Your liability to the bank
Under RBI rules, if an unauthorised electronic transaction happens because of a third-party breach and you report it within **3 working days**, your liability is zero. Reporting within 4 to 7 working days limits your liability. Keep the complaint acknowledgement.

## Which laws apply
- Information Technology Act, 2000: identity theft (Section 66C), cheating by personation using a computer (66D), privacy violation (66E), publishing obscene material (67).
- Bharatiya Nyaya Sanhita: cheating (BNS 318), cheating by personation (BNS 319), extortion (BNS 308), stalking (BNS 78) and defamation (BNS 356).

## "Digital arrest" scams
No police, CBI, customs or court officer arrests anyone over a video call or asks for money to "clear" a case. Disconnect, do not transfer money, and report on 1930. Suspected fraud calls and messages can be reported on the Sanchar Saathi portal (Chakshu).

## Preserve evidence
Take screenshots of chats, profiles, transaction IDs and UPI references, save phone numbers, email headers and website links, and do not delete messages. Your lawyer can use these for the complaint, account freezing and recovery.
""",
    },
    {
        "slug": "writ-petitions-fundamental-rights",
        "title": "Writ petitions and fundamental rights",
        "category": "rights",
        "practice_areas": ["constitutional"],
        "tags": ["writ", "article 226", "article 32", "habeas corpus", "mandamus", "certiorari", "pil"],
        "summary": "When you can approach the High Court or Supreme Court directly against the government.",
        "body": """
## What is a writ?
A writ is an order of a High Court (Article 226) or the Supreme Court (Article 32) directing a government body, authority or official to act according to law. Article 32 is itself a fundamental right. High Courts can issue writs both for fundamental rights and for other legal rights.

## The five writs
- **Habeas corpus**: produce a person who is illegally detained.
- **Mandamus**: direct an authority to perform its legal duty (for example, to decide a pending application).
- **Certiorari**: quash an order passed without jurisdiction or in violation of natural justice.
- **Prohibition**: stop a lower court or tribunal from exceeding its jurisdiction.
- **Quo warranto**: question a person's right to hold a public office.

## When a writ is suitable
Writs are used against the State and public authorities - for example arbitrary cancellation of a licence, denial of a pension, illegal demolition, or police inaction. Courts usually expect you to use an available alternative remedy (such as an appeal) first, and to approach the court without unreasonable delay.

## Public Interest Litigation
Any public-spirited person can file a PIL on issues affecting the public or people who cannot approach the court themselves, such as environmental harm or the rights of prisoners.

## How it works
The petition is filed with an affidavit and documents. At admission, the court may issue notice to the government and grant interim relief. The respondents file a counter affidavit, the petitioner files a reply, and the case is heard finally.
""",
    },
    {
        "slug": "free-legal-aid-lok-adalat",
        "title": "Free legal aid and Lok Adalats",
        "category": "rights",
        "practice_areas": ["civil", "criminal", "family"],
        "tags": ["legal aid", "nalsa", "dlsa", "15100", "lok adalat", "free lawyer"],
        "summary": "Who is entitled to a free lawyer, how to apply, and how Lok Adalats settle cases without court fees.",
        "body": """
## Who can get free legal aid
Under Section 12 of the Legal Services Authorities Act, 1987, free legal services are available to women and children; members of Scheduled Castes and Scheduled Tribes; victims of trafficking; persons with disabilities; victims of disasters, ethnic or caste violence; industrial workers; persons in custody; and people whose annual income is below the limit set by the state.

## What you get
A panel lawyer to advise and represent you, payment of court fees and other expenses, and help with drafting. Legal aid covers civil, criminal, family and many other matters, at every court level.

## How to apply
Contact the **District Legal Services Authority (DLSA)** at the district court, the Taluk Legal Services Committee, the State Legal Services Authority (in Tamil Nadu, TNSLSA), or call the national helpline **15100**. Front offices and legal aid clinics in courts and jails also help with applications.

## Lok Adalats
Lok Adalats are forums where pending or pre-litigation disputes are settled by compromise - for example cheque bounce, bank recovery, motor accident claims, family and electricity disputes. There is **no court fee**; if a pending case is settled, the court fee already paid is refunded. The award is final, binding and cannot be appealed. National Lok Adalats are held across the country on fixed dates during the year.

## Permanent Lok Adalats
For disputes with public utility services such as transport, electricity, water, telecom, insurance and hospitals, Permanent Lok Adalats can decide the matter even if settlement fails.
""",
    },
    {
        "slug": "limitation-periods",
        "title": "Time limits for cases (limitation periods)",
        "category": "courts",
        "practice_areas": ["civil", "criminal", "consumer", "cheque_bounce", "motor_accident", "labour"],
        "tags": ["limitation", "time limit", "delay", "condonation", "appeal period", "limitation act"],
        "summary": "Common deadlines under the Limitation Act and other laws - and why acting early matters.",
        "body": """
## Why limitation matters
Courts can dismiss a case filed after the time limit, however strong it is. The clock usually starts from the date the cause of action arose. For appeals and applications (but not suits), delay can be condoned for "sufficient cause" (Section 5, Limitation Act, 1963). Time taken to obtain a certified copy of the judgment is excluded when calculating appeal periods.

## Common civil time limits
- Recovery of money lent, price of goods, or breach of contract: **3 years**.
- Specific performance of a contract or a declaration: **3 years**.
- Possession of immovable property based on title: **12 years**.
- Execution of a decree: **12 years**.
- Appeal from a decree: **90 days** to the High Court, **30 days** to a District Court.
- Review of a judgment: **30 days**.

## Other important deadlines
- Cheque bounce: legal notice within **30 days** of the return memo; complaint within **one month** after the 15-day payment period ends.
- Consumer complaint: **2 years**.
- Motor accident claim: **6 months**.
- Notice to the Government before a civil suit (Section 80 CPC): **2 months** before filing.
- Criminal appeal against conviction: usually **30 days** to the Sessions Court and **60 days** to the High Court.
- Writ petitions have no fixed period, but unexplained delay can defeat them.

## Tip
If you think a deadline is near, tell your lawyer immediately and share the key dates and documents.
""",
    },
    {
        "slug": "legal-notice",
        "title": "Legal notices: when to send one and how to reply",
        "category": "money",
        "practice_areas": ["documentation", "civil", "cheque_bounce", "consumer"],
        "tags": ["legal notice", "section 80", "reply to notice", "demand notice", "advocate notice"],
        "summary": "What a legal notice is, when it is mandatory, what it should contain, and how to respond to one.",
        "body": """
## What is a legal notice?
A formal letter, usually sent through an advocate, telling the other party about your claim and giving them a chance to settle before you go to court or file a complaint. Many disputes settle at this stage.

## When it is mandatory
- Before suing the **Government** or a public officer: two months' notice under Section 80 of the Code of Civil Procedure (urgent relief can be sought with the court's permission).
- **Cheque bounce**: a demand notice within 30 days of the return memo is required under Section 138 of the NI Act.
- Some contracts and laws require notice before arbitration (Section 21 of the Arbitration Act) or termination.

## What a good notice contains
Names and addresses of the parties, the facts in date order, the legal basis of the claim, the exact demand (amount, action or remedy), a reasonable deadline, and the consequences of not complying. Send it by registered post or courier and email, and keep the proof of delivery.

## If you receive a legal notice
Do not ignore it. Note the deadline, collect your documents, and consult a lawyer. A well-drafted reply records your side of the facts, which helps if the matter goes to court. Never admit liability casually in messages or calls after receiving a notice.
""",
    },
    {
        "slug": "civil-suit-process",
        "title": "How a civil suit works",
        "category": "courts",
        "practice_areas": ["civil", "property", "corporate"],
        "tags": ["civil suit", "plaint", "written statement", "injunction", "decree", "execution", "cpc", "commercial suit"],
        "summary": "Plaint, summons, written statement, issues, evidence, judgment, decree and execution under the CPC.",
        "body": """
## Filing the suit
The plaintiff files a **plaint** stating the facts, cause of action and relief sought, with documents and the court fee (calculated on the value of the claim under the state's court fees law). The suit must be filed in the court with territorial and pecuniary jurisdiction.

## Urgent protection
The court can grant a **temporary injunction** (Order XXXIX) to preserve the property or prevent harm while the suit is pending, and can appoint commissioners or receivers.

## The defendant's reply
After summons is served, the defendant files a **written statement** within 30 days, extendable up to 90 days. In commercial suits, the outer limit of 120 days is strict.

## Issues, evidence and arguments
The court frames **issues** - the questions to be decided. Each side then leads evidence, usually by affidavit, followed by cross-examination. After final arguments, the court delivers **judgment** and draws up a **decree**.

## Execution and appeals
If the losing party does not comply, the decree holder files an **execution petition** - the court can attach property, bank accounts or salary, or order delivery of possession. An appeal lies to the next court within the limitation period.

## Faster routes
- **Summary suits** (Order XXXVII) for debts based on written contracts, cheques or promissory notes - the defendant needs the court's leave to defend.
- **Commercial disputes** must ordinarily go through pre-institution mediation first (Section 12A, Commercial Courts Act) unless urgent interim relief is needed.
- Courts may refer parties to mediation or Lok Adalat at any stage.
""",
    },
    {
        "slug": "arbitration-and-mediation",
        "title": "Arbitration and mediation",
        "category": "money",
        "practice_areas": ["arbitration", "corporate"],
        "tags": ["arbitration", "mediation", "arbitrator", "award", "section 34", "mediation act 2023"],
        "summary": "Resolving disputes outside court: how arbitration works, time limits, and mediated settlements.",
        "body": """
## Arbitration
If a contract has an **arbitration clause**, disputes are decided by a private arbitrator instead of a court, under the Arbitration and Conciliation Act, 1996. The process starts with a notice invoking arbitration (Section 21). If the parties cannot agree on an arbitrator, the High Court (or Supreme Court in international matters) appoints one (Section 11). Courts can grant interim protection before or during arbitration (Section 9).

## Time limits
Pleadings should be completed within 6 months, and the award should be made within 12 months after that, extendable by 6 months with the parties' consent (Section 29A); further extension needs the court.

## Challenging or enforcing an award
An award can be challenged only on limited grounds under Section 34, within 3 months (plus up to 30 days for sufficient cause). If not set aside, it is enforced like a court decree.

## Mediation
Mediation is voluntary and confidential: a neutral mediator helps the parties reach their own settlement. Under the Mediation Act, 2023, a settlement agreement signed by the parties is final and enforceable like a court judgment. Court-annexed mediation centres and Lok Adalats offer low-cost mediation, and commercial disputes usually require pre-institution mediation.

## When to choose what
Mediation suits disputes where the relationship matters (family business, landlord-tenant, employment). Arbitration suits commercial contracts needing a binding, private decision.
""",
    },
    {
        "slug": "senior-citizens-rights",
        "title": "Rights of senior citizens and parents",
        "category": "rights",
        "practice_areas": ["family", "property"],
        "tags": ["senior citizen", "parents", "maintenance tribunal", "property transfer", "14567"],
        "summary": "Maintenance from children and relatives, and cancelling property transfers when care is refused.",
        "body": """
## Maintenance from children and relatives
Under the Maintenance and Welfare of Parents and Senior Citizens Act, 2007, parents and senior citizens (60 years or above) who cannot maintain themselves can claim monthly maintenance from their children or, for childless senior citizens, from relatives who will inherit their property.

## The Maintenance Tribunal
Applications go to the Maintenance Tribunal (usually the Revenue Divisional Officer or Sub-Divisional Officer). The process is simple, lawyers are not required, and the Tribunal aims to decide within 90 days. It can order maintenance of up to Rs 10,000 per month.

## Protecting property
If a senior citizen transfers property by gift or otherwise on the condition that the transferee will provide basic amenities and care, and the transferee fails to do so, the transfer can be declared void by the Tribunal (Section 23).

## Other protections
Abandoning a senior citizen is an offence. Senior citizens also get priority in court hearings in many High Courts, and free legal aid in several states. The national helpline for senior citizens, **Elderline**, is **14567**.
""",
    },
    {
        "slug": "right-to-information",
        "title": "Right to Information (RTI)",
        "category": "rights",
        "practice_areas": ["constitutional"],
        "tags": ["rti", "information", "public authority", "first appeal", "information commission"],
        "summary": "How to file an RTI application, the 30-day deadline, and appeals.",
        "body": """
## What you can ask for
Under the Right to Information Act, 2005, any citizen can seek information held by a public authority - government departments, municipal bodies, public sector banks and other bodies substantially funded by the government. This includes file notings, records and copies of documents.

## How to apply
Write to the Public Information Officer (PIO) of the authority, stating the information you want clearly. Central government authorities accept applications online on the RTI Online portal; states have their own portals and procedures. The application fee is Rs 10 for central authorities (people below the poverty line are exempt). You do not have to give reasons.

## Deadlines
The PIO must reply within **30 days**, or within **48 hours** if the information concerns someone's life or liberty.

## Appeals
If there is no reply or the reply is unsatisfactory, file a **first appeal** with the First Appellate Authority within 30 days. A **second appeal** lies to the Central or State Information Commission within 90 days. The Commission can penalise a PIO who delays or refuses information without reason.

## Exemptions
Some information is exempt, for example information affecting national security, cabinet papers, or personal information that has no relationship to public interest.
""",
    },
    {
        "slug": "evidence-documents-electronic-records",
        "title": "Evidence: documents, WhatsApp chats and electronic records",
        "category": "courts",
        "practice_areas": ["civil", "criminal", "family", "cyber"],
        "tags": ["evidence", "bsa", "electronic evidence", "whatsapp", "section 63", "certificate", "documents"],
        "summary": "How courts treat documents and digital evidence under the Bharatiya Sakshya Adhiniyam, and how to preserve them.",
        "body": """
## The law of evidence
From 1 July 2024, the **Bharatiya Sakshya Adhiniyam, 2023 (BSA)** replaced the Indian Evidence Act, 1872. It decides what can be proved in court and how.

## Documents
Original documents are primary evidence. Copies (secondary evidence) are allowed in specific situations, such as when the original is lost or with the other side. Keep originals safe and give your lawyer clear copies.

## Electronic evidence
Emails, WhatsApp chats, call recordings, CCTV footage and other electronic records are admissible. To rely on them, a **certificate** about how the record was produced is usually required (BSA Section 63, earlier Section 65B of the Evidence Act).

## Preserving digital evidence
- Do not delete chats; export them and take screenshots showing the phone number, date and time.
- Keep the original device or storage that holds recordings or photos.
- Save bank statements, transaction IDs and email headers.
- Write down when and how each record was created.

## Confessions to police
A confession made to a police officer cannot be proved against the accused (BSA Section 23), though information leading to the discovery of a fact can be used.
""",
    },
    {
        "slug": "tamil-nadu-courts-guide",
        "title": "Courts in Tamil Nadu and Chennai",
        "category": "courts",
        "practice_areas": ["civil", "criminal", "family", "property"],
        "tags": ["madras high court", "madurai bench", "chennai", "city civil court", "small causes", "tamil nadu"],
        "summary": "The Madras High Court and its Madurai Bench, Chennai's city courts, and where common cases go.",
        "body": """
## Madras High Court
The **Madras High Court** is the High Court for Tamil Nadu and Puducherry. Its principal seat is in Chennai, and the **Madurai Bench** (since 2004) hears cases from the southern districts, including Madurai, Tiruchirappalli, Tirunelveli, Thoothukudi and Kanyakumari. It hears writ petitions, appeals, revisions, bail applications and, in Chennai, some original civil suits.

## Courts in Chennai
- **City Civil Court, Chennai**: civil suits within its pecuniary limits.
- **Court of Small Causes**: tenancy matters and small claims.
- **Metropolitan Magistrate courts** (Egmore, Saidapet, George Town and others): criminal cases, cheque bounce complaints and many bail matters.
- **Principal Sessions Court and Mahila Court**: serious offences and crimes against women.
- **Family Courts**: divorce, maintenance and custody.
- **Commercial Courts**, the **District Consumer Commission** and the **Motor Accident Claims Tribunal**.

## Courts in the districts
Each district has a Principal District and Sessions Court, Sub Courts, District Munsif Courts and Judicial Magistrate courts, along with Family Courts and special courts in larger districts.

## Help and information
Legal aid is available through the Tamil Nadu State Legal Services Authority and District Legal Services Authorities (helpline 15100). Case status for Tamil Nadu courts can be tracked on eCourts using the CNR number.
""",
    },
]
