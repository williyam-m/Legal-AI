"""India-first legal domain catalog: practice areas, courts, case types, process tracks, law maps.

This is reference data used by case management, the directory, the assistant and the UI.
Plain-language descriptions are client-facing; keep them simple and accurate.
"""
from __future__ import annotations

from typing import Any

LANGUAGES: dict[str, str] = {
    "en": "English",
    "ta": "Tamil",
    "hi": "Hindi",
    "te": "Telugu",
    "ml": "Malayalam",
    "kn": "Kannada",
    "mr": "Marathi",
    "gu": "Gujarati",
    "bn": "Bengali",
    "pa": "Punjabi",
    "or": "Odia",
    "as": "Assamese",
    "ur": "Urdu",
}

PRACTICE_AREAS: list[dict[str, str]] = [
    {"key": "criminal", "label": "Criminal Law", "description": "FIRs, arrest, bail, trials and criminal appeals."},
    {"key": "civil", "label": "Civil Disputes", "description": "Money recovery, contracts, injunctions and civil suits."},
    {"key": "family", "label": "Family & Divorce", "description": "Divorce, maintenance, child custody and domestic violence."},
    {"key": "property", "label": "Property & Real Estate", "description": "Title, partition, tenancy, registration and builder disputes."},
    {"key": "cheque_bounce", "label": "Cheque Bounce", "description": "Dishonoured cheques under Section 138 of the NI Act."},
    {"key": "consumer", "label": "Consumer Protection", "description": "Defective products, deficient services and refunds."},
    {"key": "labour", "label": "Labour & Employment", "description": "Wrongful termination, wages, gratuity and PF."},
    {"key": "motor_accident", "label": "Motor Accident Claims", "description": "Compensation for road accident injury or death."},
    {"key": "constitutional", "label": "Writs & Constitutional", "description": "Writ petitions and fundamental rights before High Courts."},
    {"key": "corporate", "label": "Corporate & Commercial", "description": "Contracts, company matters, insolvency and commercial suits."},
    {"key": "banking", "label": "Banking & Recovery", "description": "Loan recovery, SARFAESI notices and DRT matters."},
    {"key": "cyber", "label": "Cyber Crime", "description": "Online fraud, identity theft, harassment and data misuse."},
    {"key": "tax", "label": "Tax (GST & Income Tax)", "description": "Notices, assessments and tax appeals."},
    {"key": "arbitration", "label": "Arbitration & Mediation", "description": "Out-of-court dispute resolution and award enforcement."},
    {"key": "ip", "label": "Intellectual Property", "description": "Trademarks, copyright and brand protection."},
    {"key": "documentation", "label": "Legal Notices & Drafting", "description": "Legal notices, agreements, wills and opinions."},
]
PRACTICE_AREA_KEYS = {p["key"] for p in PRACTICE_AREAS}

COURT_TYPES: list[dict[str, str]] = [
    {"key": "supreme_court", "label": "Supreme Court of India", "level": "apex",
     "description": "Highest court. Hears appeals, special leave petitions and Article 32 writs."},
    {"key": "high_court", "label": "High Court", "level": "state",
     "description": "Highest court of a state. Writs (Article 226), appeals, revisions and bail."},
    {"key": "district_court", "label": "District & Sessions Court", "level": "district",
     "description": "Principal civil (District Judge) and criminal (Sessions Judge) court of a district."},
    {"key": "civil_judge", "label": "Civil Judge / Sub-Court / Munsif Court", "level": "subordinate",
     "description": "Civil suits within pecuniary limits set by the state."},
    {"key": "magistrate", "label": "Judicial / Metropolitan Magistrate Court", "level": "subordinate",
     "description": "Criminal cases, bail in magistrate-triable offences, cheque bounce complaints."},
    {"key": "city_civil_court", "label": "City Civil Court", "level": "district",
     "description": "Civil court for metropolitan cities such as Chennai, Mumbai and Kolkata."},
    {"key": "family_court", "label": "Family Court", "level": "district",
     "description": "Divorce, maintenance, custody and other matrimonial disputes."},
    {"key": "commercial_court", "label": "Commercial Court", "level": "district",
     "description": "Commercial disputes of specified value under the Commercial Courts Act, 2015."},
    {"key": "consumer_district", "label": "District Consumer Commission", "level": "district",
     "description": "Consumer complaints up to Rs 50 lakh."},
    {"key": "consumer_state", "label": "State Consumer Commission", "level": "state",
     "description": "Consumer complaints above Rs 50 lakh up to Rs 2 crore, and appeals."},
    {"key": "consumer_national", "label": "National Consumer Commission (NCDRC)", "level": "apex",
     "description": "Consumer complaints above Rs 2 crore, and appeals."},
    {"key": "mact", "label": "Motor Accident Claims Tribunal", "level": "district",
     "description": "Compensation claims for road accidents."},
    {"key": "labour_court", "label": "Labour Court / Industrial Tribunal", "level": "district",
     "description": "Industrial disputes, termination and wage claims."},
    {"key": "drt", "label": "Debts Recovery Tribunal", "level": "regional",
     "description": "Bank and financial institution recovery above Rs 20 lakh; SARFAESI appeals."},
    {"key": "nclt", "label": "National Company Law Tribunal", "level": "regional",
     "description": "Insolvency (IBC) and company law matters."},
    {"key": "rent_court", "label": "Rent Controller / Rent Court", "level": "district",
     "description": "Tenancy, eviction and fair rent disputes under state rent laws."},
    {"key": "lok_adalat", "label": "Lok Adalat", "level": "district",
     "description": "Settlement-based forum; awards are final and no court fee is payable."},
    {"key": "special_court", "label": "Special Court (POCSO / NDPS / PMLA / SC-ST)", "level": "district",
     "description": "Courts designated for specific statutes."},
    {"key": "tribunal_other", "label": "Other Tribunal / Authority", "level": "other",
     "description": "RERA, tax tribunals, administrative tribunals and other bodies."},
]
COURT_TYPE_KEYS = {c["key"] for c in COURT_TYPES}


def _stages(*items: tuple[str, str, str]) -> list[dict[str, str]]:
    return [{"key": k, "label": label, "description": d} for k, label, d in items]


# Process tracks: the stages a matter moves through. Client-facing descriptions.
TRACKS: dict[str, dict[str, Any]] = {
    "criminal_trial": {
        "label": "Criminal trial",
        "stages": _stages(
            ("fir", "FIR / Complaint", "The police record the complaint (FIR under Section 173 BNSS) or a complaint is filed before the Magistrate."),
            ("investigation", "Investigation", "Police collect evidence, record statements and may arrest the accused."),
            ("bail", "Arrest & Bail", "If arrested, the accused is produced before a Magistrate within 24 hours and bail is sought."),
            ("chargesheet", "Chargesheet filed", "Police file the final report (Section 193 BNSS) listing evidence and witnesses."),
            ("cognizance", "Cognizance & Summons", "The court takes note of the offence and summons the accused."),
            ("documents_supply", "Copies of documents", "The accused receives copies of the police report and documents (Section 230 BNSS)."),
            ("charges", "Framing of charges", "The judge decides the charges, or discharges the accused if there is no case."),
            ("prosecution_evidence", "Prosecution evidence", "Prosecution witnesses are examined and cross-examined."),
            ("accused_statement", "Statement of accused", "The court questions the accused on the evidence (Section 351 BNSS)."),
            ("defence_evidence", "Defence evidence", "The defence may examine its own witnesses."),
            ("arguments", "Final arguments", "Both sides argue the case on facts and law."),
            ("judgment", "Judgment", "The court acquits or convicts; sentencing follows a conviction."),
            ("appeal", "Appeal / Revision", "A party may appeal to the higher court within the limitation period."),
        ),
    },
    "bail": {
        "label": "Bail",
        "stages": _stages(
            ("drafting", "Application prepared", "Your lawyer prepares the bail application with grounds and documents."),
            ("filed", "Application filed", "The application is filed before the Magistrate, Sessions Court or High Court."),
            ("notice", "Notice to prosecution", "The Public Prosecutor is notified and may file objections."),
            ("hearing", "Bail hearing", "Arguments are heard on the bail application."),
            ("order", "Order", "The court grants bail (with conditions) or rejects it."),
            ("sureties", "Bonds & sureties", "Bail bonds and sureties are furnished and verified."),
            ("released", "Released / compliance", "The accused is released and must follow bail conditions."),
        ),
    },
    "anticipatory_bail": {
        "label": "Anticipatory bail",
        "stages": _stages(
            ("drafting", "Application prepared", "Application under Section 482 BNSS (old Section 438 CrPC) is prepared."),
            ("filed", "Filed in Sessions / High Court", "The application is filed and listed for hearing."),
            ("interim", "Interim protection", "The court may grant interim protection from arrest till the next date."),
            ("hearing", "Final hearing", "Arguments by your lawyer and the Public Prosecutor."),
            ("order", "Order", "Anticipatory bail is granted with conditions or refused."),
            ("compliance", "Compliance", "Appear before police when called and follow conditions."),
        ),
    },
    "civil_suit": {
        "label": "Civil suit",
        "stages": _stages(
            ("notice", "Legal notice", "A legal notice is sent to the other side before filing (mandatory against the Government - Section 80 CPC)."),
            ("plaint", "Plaint filed", "The suit is filed with court fee, documents and valuation."),
            ("summons", "Summons served", "The court issues summons to the defendant."),
            ("written_statement", "Written statement", "The defendant replies within 30 days (extendable up to 90 days)."),
            ("issues", "Framing of issues", "The court identifies the questions to be decided."),
            ("plaintiff_evidence", "Plaintiff evidence", "Plaintiff's witnesses give evidence (usually by affidavit) and are cross-examined."),
            ("defendant_evidence", "Defendant evidence", "Defendant's witnesses give evidence and are cross-examined."),
            ("arguments", "Final arguments", "Both sides argue on the evidence and law."),
            ("judgment", "Judgment & decree", "The court decides the suit and draws up the decree."),
            ("execution", "Execution / appeal", "The decree is enforced, or an appeal is filed within limitation."),
        ),
    },
    "cheque_bounce": {
        "label": "Cheque bounce (Section 138 NI Act)",
        "stages": _stages(
            ("dishonour", "Cheque dishonoured", "The bank returns the cheque with a return memo (e.g. 'funds insufficient')."),
            ("legal_notice", "Legal notice sent", "A demand notice must be sent within 30 days of receiving the return memo."),
            ("notice_period", "15-day payment period", "The drawer has 15 days from receiving the notice to pay."),
            ("complaint", "Complaint filed", "If unpaid, the complaint is filed within one month after the 15 days end."),
            ("sworn_statement", "Sworn statement", "The complainant's sworn statement is recorded."),
            ("summons", "Summons to accused", "The court takes cognizance and summons the accused."),
            ("appearance", "Appearance & plea", "The accused appears; interim compensation (up to 20%) may be ordered under Section 143A."),
            ("evidence", "Evidence", "Evidence of both sides, mostly by affidavit."),
            ("accused_statement", "Statement of accused", "The accused is questioned on the evidence."),
            ("arguments", "Arguments", "Final arguments are heard."),
            ("judgment", "Judgment", "Conviction can mean up to 2 years' imprisonment and/or fine up to twice the cheque amount."),
        ),
    },
    "mutual_divorce": {
        "label": "Divorce by mutual consent",
        "stages": _stages(
            ("terms", "Settlement terms", "Spouses agree on alimony, custody, property and other terms."),
            ("petition", "Joint petition filed", "Joint petition filed in the Family Court (Section 13B Hindu Marriage Act or Section 28 Special Marriage Act)."),
            ("first_motion", "First motion", "Both spouses appear and their statements are recorded."),
            ("cooling_off", "Cooling-off period", "A six-month waiting period, which the court can waive in suitable cases."),
            ("second_motion", "Second motion", "Both spouses confirm consent before the court."),
            ("decree", "Decree of divorce", "The court passes the divorce decree."),
        ),
    },
    "family": {
        "label": "Family matter (contested)",
        "stages": _stages(
            ("petition", "Petition filed", "Petition for divorce, maintenance, custody or protection is filed."),
            ("notice", "Notice to other side", "The court issues notice to the respondent."),
            ("mediation", "Counselling / mediation", "The Family Court refers parties to counselling or mediation."),
            ("counter", "Counter statement", "The respondent files a reply."),
            ("interim", "Interim relief", "Interim maintenance, custody or visitation orders may be passed."),
            ("evidence", "Evidence", "Both sides lead evidence and cross-examine witnesses."),
            ("arguments", "Arguments", "Final arguments are heard."),
            ("judgment", "Judgment / decree", "The court passes its final order or decree."),
        ),
    },
    "consumer": {
        "label": "Consumer complaint",
        "stages": _stages(
            ("notice", "Notice to company", "A notice is sent to the seller or service provider asking for a remedy."),
            ("complaint", "Complaint filed", "Complaint filed before the Consumer Commission, including online via e-Daakhil."),
            ("admission", "Admission", "The Commission admits the complaint and issues notice."),
            ("written_version", "Reply by company", "The opposite party replies within 30 days (extendable by 15 days)."),
            ("rejoinder", "Rejoinder", "You respond to the company's reply."),
            ("evidence", "Evidence by affidavit", "Both sides file evidence affidavits and documents."),
            ("arguments", "Arguments", "Final hearing before the Commission."),
            ("order", "Order", "The Commission orders refund, replacement, compensation or dismisses the complaint."),
            ("execution", "Execution / appeal", "Orders are enforced, or an appeal is filed within 45 days."),
        ),
    },
    "writ": {
        "label": "Writ petition",
        "stages": _stages(
            ("drafting", "Petition prepared", "Petition under Article 226 (High Court) or Article 32 (Supreme Court) is drafted."),
            ("filed", "Filed & numbered", "The petition is filed, checked by the Registry and numbered."),
            ("admission", "Admission hearing", "The court decides whether to admit the petition and may grant interim orders."),
            ("notice", "Notice to respondents", "Government or authorities are directed to respond."),
            ("counter", "Counter affidavit", "Respondents file their reply."),
            ("rejoinder", "Rejoinder", "Petitioner replies to the counter affidavit."),
            ("final_hearing", "Final hearing", "The matter is heard finally."),
            ("judgment", "Judgment", "The court allows or dismisses the petition."),
        ),
    },
    "mact": {
        "label": "Motor accident claim",
        "stages": _stages(
            ("fir", "Accident & FIR", "The accident is reported to police; an FIR is registered."),
            ("police_report", "Police accident report", "Police file the accident information report with the Tribunal."),
            ("claim", "Claim petition", "Claim petition filed under Section 166 of the Motor Vehicles Act (within 6 months)."),
            ("notice", "Notice to insurer & owner", "The Tribunal issues notice to the insurance company and vehicle owner."),
            ("written_statement", "Written statement", "Insurer and owner file their replies."),
            ("evidence", "Evidence", "Medical records, disability certificate, income proof and witnesses."),
            ("arguments", "Arguments", "Final arguments on liability and compensation."),
            ("award", "Award", "The Tribunal decides compensation and interest."),
            ("disbursal", "Deposit & disbursal", "The insurer deposits the amount; it is released to the claimant."),
        ),
    },
    "labour": {
        "label": "Labour dispute",
        "stages": _stages(
            ("representation", "Representation to employer", "A written representation or demand is made to the employer."),
            ("conciliation", "Conciliation", "The Labour Officer tries to settle the dispute."),
            ("failure_report", "Failure report", "If no settlement, a failure report is sent to the Government."),
            ("reference", "Reference / direct filing", "Dispute is referred to the Labour Court or filed directly where permitted."),
            ("claim", "Claim statement", "Claim statement and documents are filed."),
            ("evidence", "Evidence", "Both sides lead evidence."),
            ("award", "Award", "The Labour Court or Tribunal passes its award."),
        ),
    },
    "arbitration": {
        "label": "Arbitration",
        "stages": _stages(
            ("notice", "Notice invoking arbitration", "Notice under Section 21 of the Arbitration Act is sent."),
            ("appointment", "Arbitrator appointed", "Arbitrator appointed by agreement or by the court (Section 11)."),
            ("pleadings", "Claim & defence", "Statement of claim and statement of defence are filed."),
            ("evidence", "Evidence", "Documents and witness evidence."),
            ("arguments", "Arguments", "Final hearing before the tribunal."),
            ("award", "Award", "Award to be made within 12 months of pleadings (extendable by 6 months)."),
            ("enforcement", "Challenge / enforcement", "Challenge under Section 34 within 3 months, or enforcement as a decree."),
        ),
    },
    "insolvency": {
        "label": "Insolvency (IBC)",
        "stages": _stages(
            ("demand_notice", "Demand notice", "Operational creditors send a demand notice (Section 8)."),
            ("application", "Application to NCLT", "Application under Section 7 or 9 (default of Rs 1 crore or more)."),
            ("admission", "Admission", "NCLT admits the application; moratorium begins."),
            ("cirp", "Resolution process", "Resolution professional takes charge; claims are collated."),
            ("resolution", "Resolution / liquidation", "A resolution plan is approved or the company is liquidated."),
        ),
    },
    "drt": {
        "label": "Bank recovery / SARFAESI",
        "stages": _stages(
            ("demand_notice", "Demand notice", "Bank issues a 60-day notice under Section 13(2) SARFAESI."),
            ("objection", "Objection / reply", "Borrower sends objections; the bank must respond."),
            ("possession", "Possession notice", "Bank issues possession notice under Section 13(4)."),
            ("application", "Securitisation application", "Borrower files application before DRT under Section 17 within 45 days."),
            ("hearing", "Hearing", "DRT hears both sides."),
            ("order", "Order", "DRT passes orders; appeal lies to DRAT."),
        ),
    },
    "appeal": {
        "label": "Appeal / revision",
        "stages": _stages(
            ("certified_copy", "Certified copy", "Certified copy of the judgment is obtained."),
            ("filed", "Appeal filed", "Appeal filed within limitation (commonly 30 / 60 / 90 days)."),
            ("admission", "Admission", "Appellate court admits the appeal; may stay the order."),
            ("notice", "Notice to respondent", "The other side is notified."),
            ("records", "Records called", "Lower court records are called for."),
            ("hearing", "Hearing", "Arguments in appeal."),
            ("judgment", "Judgment", "Appeal allowed, dismissed or sent back."),
        ),
    },
    "police_complaint": {
        "label": "Police / cyber complaint",
        "stages": _stages(
            ("drafting", "Complaint prepared", "Facts, evidence and screenshots are compiled into a complaint."),
            ("filed", "Complaint filed", "Filed with the police station or the cyber crime portal (cybercrime.gov.in / 1930)."),
            ("fir", "FIR registered", "FIR registered; a Zero FIR can be filed at any police station."),
            ("escalation", "Escalation if refused", "If police refuse, approach the SP (Section 173(4) BNSS) or Magistrate (Section 175(3) BNSS)."),
            ("investigation", "Investigation", "Police investigate and may freeze accounts or trace the accused."),
            ("outcome", "Report / trial", "Police file a report; the matter may go to trial."),
        ),
    },
    "execution": {
        "label": "Execution of decree",
        "stages": _stages(
            ("petition", "Execution petition", "Petition filed to enforce the decree or award."),
            ("notice", "Notice to judgment debtor", "The other side is asked to comply or show cause."),
            ("objections", "Objections", "Objections, if any, are decided."),
            ("enforcement", "Attachment / delivery", "Attachment of property, salary or bank accounts, or delivery of possession."),
            ("satisfaction", "Satisfaction recorded", "Payment or delivery is recorded and the case is closed."),
        ),
    },
    "advisory": {
        "label": "Advice & drafting",
        "stages": _stages(
            ("consultation", "Consultation", "Your lawyer understands the facts and your goals."),
            ("review", "Document review", "Relevant documents are reviewed."),
            ("draft", "Draft prepared", "Opinion, notice or agreement is drafted."),
            ("client_review", "Your review", "You review the draft and share feedback."),
            ("final", "Finalised", "The final document is signed, sent or registered."),
        ),
    },
}

# Case types per practice area -> process track + typical forum.
CASE_TYPES: list[dict[str, str]] = [
    # criminal
    {"key": "regular_bail", "label": "Regular bail", "practice_area": "criminal", "track": "bail", "court_type": "magistrate"},
    {"key": "anticipatory_bail", "label": "Anticipatory bail", "practice_area": "criminal", "track": "anticipatory_bail", "court_type": "district_court"},
    {"key": "sessions_trial", "label": "Sessions trial", "practice_area": "criminal", "track": "criminal_trial", "court_type": "district_court"},
    {"key": "magistrate_trial", "label": "Magistrate trial", "practice_area": "criminal", "track": "criminal_trial", "court_type": "magistrate"},
    {"key": "quashing_petition", "label": "Quashing petition (Section 528 BNSS)", "practice_area": "criminal", "track": "writ", "court_type": "high_court"},
    {"key": "criminal_appeal", "label": "Criminal appeal / revision", "practice_area": "criminal", "track": "appeal", "court_type": "district_court"},
    # civil
    {"key": "money_recovery", "label": "Money recovery suit", "practice_area": "civil", "track": "civil_suit", "court_type": "civil_judge"},
    {"key": "summary_suit", "label": "Summary suit (Order XXXVII CPC)", "practice_area": "civil", "track": "civil_suit", "court_type": "civil_judge"},
    {"key": "injunction_suit", "label": "Injunction suit", "practice_area": "civil", "track": "civil_suit", "court_type": "civil_judge"},
    {"key": "execution_petition", "label": "Execution petition", "practice_area": "civil", "track": "execution", "court_type": "civil_judge"},
    {"key": "civil_appeal", "label": "Civil appeal", "practice_area": "civil", "track": "appeal", "court_type": "district_court"},
    # family
    {"key": "mutual_divorce", "label": "Divorce by mutual consent", "practice_area": "family", "track": "mutual_divorce", "court_type": "family_court"},
    {"key": "contested_divorce", "label": "Contested divorce", "practice_area": "family", "track": "family", "court_type": "family_court"},
    {"key": "maintenance", "label": "Maintenance (Section 144 BNSS)", "practice_area": "family", "track": "family", "court_type": "family_court"},
    {"key": "child_custody", "label": "Child custody / guardianship", "practice_area": "family", "track": "family", "court_type": "family_court"},
    {"key": "domestic_violence", "label": "Domestic violence (PWDVA 2005)", "practice_area": "family", "track": "family", "court_type": "magistrate"},
    # property
    {"key": "partition_suit", "label": "Partition suit", "practice_area": "property", "track": "civil_suit", "court_type": "civil_judge"},
    {"key": "title_suit", "label": "Title / declaration suit", "practice_area": "property", "track": "civil_suit", "court_type": "civil_judge"},
    {"key": "eviction", "label": "Eviction / rent dispute", "practice_area": "property", "track": "civil_suit", "court_type": "rent_court"},
    {"key": "title_verification", "label": "Title verification & registration", "practice_area": "property", "track": "advisory", "court_type": "tribunal_other"},
    {"key": "rera_complaint", "label": "RERA complaint against builder", "practice_area": "property", "track": "consumer", "court_type": "tribunal_other"},
    # cheque bounce
    {"key": "cheque_138", "label": "Cheque bounce complaint (Section 138)", "practice_area": "cheque_bounce", "track": "cheque_bounce", "court_type": "magistrate"},
    # consumer
    {"key": "consumer_complaint", "label": "Consumer complaint", "practice_area": "consumer", "track": "consumer", "court_type": "consumer_district"},
    # labour
    {"key": "wrongful_termination", "label": "Wrongful termination", "practice_area": "labour", "track": "labour", "court_type": "labour_court"},
    {"key": "wages_gratuity", "label": "Unpaid wages / gratuity / PF", "practice_area": "labour", "track": "labour", "court_type": "labour_court"},
    # motor accident
    {"key": "mact_claim", "label": "Motor accident compensation claim", "practice_area": "motor_accident", "track": "mact", "court_type": "mact"},
    # constitutional
    {"key": "writ_226", "label": "Writ petition (Article 226)", "practice_area": "constitutional", "track": "writ", "court_type": "high_court"},
    {"key": "writ_32", "label": "Writ petition (Article 32)", "practice_area": "constitutional", "track": "writ", "court_type": "supreme_court"},
    {"key": "pil", "label": "Public interest litigation", "practice_area": "constitutional", "track": "writ", "court_type": "high_court"},
    # corporate
    {"key": "commercial_suit", "label": "Commercial suit", "practice_area": "corporate", "track": "civil_suit", "court_type": "commercial_court"},
    {"key": "insolvency_petition", "label": "Insolvency petition (IBC)", "practice_area": "corporate", "track": "insolvency", "court_type": "nclt"},
    {"key": "contract_review", "label": "Contract drafting / review", "practice_area": "corporate", "track": "advisory", "court_type": "tribunal_other"},
    # banking
    {"key": "sarfaesi", "label": "SARFAESI / DRT matter", "practice_area": "banking", "track": "drt", "court_type": "drt"},
    # cyber
    {"key": "cyber_fraud", "label": "Online fraud / cyber complaint", "practice_area": "cyber", "track": "police_complaint", "court_type": "magistrate"},
    # tax
    {"key": "tax_appeal", "label": "Tax notice / appeal", "practice_area": "tax", "track": "appeal", "court_type": "tribunal_other"},
    # arbitration
    {"key": "arbitration", "label": "Arbitration proceeding", "practice_area": "arbitration", "track": "arbitration", "court_type": "tribunal_other"},
    # ip
    {"key": "trademark", "label": "Trademark registration / opposition", "practice_area": "ip", "track": "advisory", "court_type": "tribunal_other"},
    # documentation
    {"key": "legal_notice", "label": "Legal notice", "practice_area": "documentation", "track": "advisory", "court_type": "tribunal_other"},
    {"key": "will_drafting", "label": "Will / agreement drafting", "practice_area": "documentation", "track": "advisory", "court_type": "tribunal_other"},
    {"key": "legal_opinion", "label": "Legal opinion", "practice_area": "documentation", "track": "advisory", "court_type": "tribunal_other"},
]
CASE_TYPE_BY_KEY = {c["key"]: c for c in CASE_TYPES}

CLIENT_ROLES = [
    "Petitioner", "Respondent", "Plaintiff", "Defendant", "Complainant", "Accused",
    "Appellant", "Applicant", "Claimant", "Opposite Party",
]

# Old law -> new law (criminal laws in force from 1 July 2024).
LAW_TRANSITIONS: list[dict[str, str]] = [
    {"old": "IPC 302", "new": "BNS 103", "topic": "Murder"},
    {"old": "IPC 307", "new": "BNS 109", "topic": "Attempt to murder"},
    {"old": "IPC 304A", "new": "BNS 106", "topic": "Death by negligence"},
    {"old": "IPC 304B", "new": "BNS 80", "topic": "Dowry death"},
    {"old": "IPC 323", "new": "BNS 115(2)", "topic": "Voluntarily causing hurt"},
    {"old": "IPC 354", "new": "BNS 74", "topic": "Assault on a woman's modesty"},
    {"old": "IPC 376", "new": "BNS 64", "topic": "Rape"},
    {"old": "IPC 379", "new": "BNS 303(2)", "topic": "Theft"},
    {"old": "IPC 406", "new": "BNS 316(2)", "topic": "Criminal breach of trust"},
    {"old": "IPC 420", "new": "BNS 318(4)", "topic": "Cheating"},
    {"old": "IPC 467 / 468 / 471", "new": "BNS 338 / 336(3) / 340(2)", "topic": "Forgery"},
    {"old": "IPC 498A", "new": "BNS 85 / 86", "topic": "Cruelty by husband or relatives"},
    {"old": "IPC 499 / 500", "new": "BNS 356", "topic": "Defamation"},
    {"old": "IPC 506", "new": "BNS 351", "topic": "Criminal intimidation"},
    {"old": "IPC 509", "new": "BNS 79", "topic": "Insulting a woman's modesty"},
    {"old": "IPC 120B", "new": "BNS 61(2)", "topic": "Criminal conspiracy"},
    {"old": "IPC 34", "new": "BNS 3(5)", "topic": "Common intention"},
    {"old": "IPC 279", "new": "BNS 281", "topic": "Rash driving"},
    {"old": "CrPC 41A", "new": "BNSS 35(3)", "topic": "Notice of appearance instead of arrest"},
    {"old": "CrPC 50", "new": "BNSS 47", "topic": "Right to know grounds of arrest"},
    {"old": "CrPC 57", "new": "BNSS 58", "topic": "Production before Magistrate within 24 hours"},
    {"old": "CrPC 125", "new": "BNSS 144", "topic": "Maintenance of wife, children and parents"},
    {"old": "CrPC 154", "new": "BNSS 173", "topic": "FIR (includes e-FIR and Zero FIR)"},
    {"old": "CrPC 156(3)", "new": "BNSS 175(3)", "topic": "Magistrate ordering investigation"},
    {"old": "CrPC 161", "new": "BNSS 180", "topic": "Police examination of witnesses"},
    {"old": "CrPC 164", "new": "BNSS 183", "topic": "Statements before Magistrate"},
    {"old": "CrPC 167", "new": "BNSS 187", "topic": "Remand and default bail"},
    {"old": "CrPC 173", "new": "BNSS 193", "topic": "Police report (chargesheet)"},
    {"old": "CrPC 200", "new": "BNSS 223", "topic": "Examination of complainant"},
    {"old": "CrPC 207", "new": "BNSS 230", "topic": "Supply of documents to accused"},
    {"old": "CrPC 313", "new": "BNSS 351", "topic": "Examination of accused"},
    {"old": "CrPC 397", "new": "BNSS 438", "topic": "Revision"},
    {"old": "CrPC 436A", "new": "BNSS 479", "topic": "Maximum period of undertrial detention"},
    {"old": "CrPC 437", "new": "BNSS 480", "topic": "Bail in non-bailable offences (Magistrate)"},
    {"old": "CrPC 438", "new": "BNSS 482", "topic": "Anticipatory bail"},
    {"old": "CrPC 439", "new": "BNSS 483", "topic": "Bail powers of High Court / Sessions Court"},
    {"old": "CrPC 482", "new": "BNSS 528", "topic": "Inherent powers of High Court (quashing)"},
    {"old": "Evidence Act 65B", "new": "BSA 63", "topic": "Electronic evidence certificate"},
    {"old": "Evidence Act 25", "new": "BSA 23", "topic": "Confession to police inadmissible"},
]

HELPLINES: list[dict[str, str]] = [
    {"label": "Emergency (Police / Ambulance / Fire)", "number": "112"},
    {"label": "Free legal aid (NALSA)", "number": "15100"},
    {"label": "Cyber fraud reporting", "number": "1930"},
    {"label": "Women helpline", "number": "181"},
    {"label": "Child helpline", "number": "1098"},
    {"label": "National Consumer Helpline", "number": "1915"},
]

DEFAULT_LOCATION = {"state": "Tamil Nadu", "district": "Chennai"}


def track_stages(track: str) -> list[dict[str, str]]:
    return TRACKS.get(track, TRACKS["advisory"])["stages"]


def stage_label(track: str, stage_key: str) -> str:
    for s in track_stages(track):
        if s["key"] == stage_key:
            return s["label"]
    return stage_key.replace("_", " ").capitalize()


def practice_area_label(key: str | None) -> str:
    for p in PRACTICE_AREAS:
        if p["key"] == key:
            return p["label"]
    return (key or "General").replace("_", " ").title()


def court_type_label(key: str | None) -> str:
    for c in COURT_TYPES:
        if c["key"] == key:
            return c["label"]
    return key or ""


def catalog_payload() -> dict[str, Any]:
    return {
        "languages": [{"code": k, "label": v} for k, v in LANGUAGES.items()],
        "practice_areas": PRACTICE_AREAS,
        "court_types": COURT_TYPES,
        "case_types": CASE_TYPES,
        "tracks": {k: {"label": v["label"], "stages": v["stages"]} for k, v in TRACKS.items()},
        "client_roles": CLIENT_ROLES,
        "law_transitions": LAW_TRANSITIONS,
        "helplines": HELPLINES,
        "default_location": DEFAULT_LOCATION,
    }
