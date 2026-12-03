"""Demonstration data: lawyer profiles across India (most in Chennai) and two sample clients."""
from __future__ import annotations

LAWYERS: list[dict] = [
    {
        "email": "priya.raman@demo.legalai.in", "full_name": "Priya Raman", "phone": "+919840011001",
        "state": "Tamil Nadu", "district": "Chennai", "city": "Chennai",
        "firm_name": "Raman & Associates", "headline": "Family law & divorce · 14 years at the Family Court, Chennai",
        "bio": "Priya represents clients in divorce, maintenance, child custody and domestic violence matters before the "
               "Family Courts in Chennai and the Madras High Court. She believes in settling disputes through mediation "
               "where possible, and in fighting hard where it isn't.",
        "practice_areas": ["family", "civil", "property"], "languages": ["en", "ta", "hi"],
        "courts": ["Family Court, Chennai", "Madras High Court"], "enrolment_year": 2011,
        "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/1423/2011",
        "office_address": "No. 12, 2nd Floor, Armenian Street, George Town, Chennai 600001",
        "consultation_fee": 1500, "fee_note": "First 30-minute call at half fee for new clients.",
        "rating": 4.8, "reviews": 64, "cases_handled": 410, "verified": True,
    },
    {
        "email": "karthik.subramanian@demo.legalai.in", "full_name": "Karthik Subramanian", "phone": "+919840011002",
        "state": "Tamil Nadu", "district": "Chennai", "city": "Chennai",
        "headline": "Criminal defence & bail · Sessions Court and Madras High Court",
        "bio": "Karthik has defended clients in bail, anticipatory bail, sessions trials and quashing petitions for over "
               "a decade. Available for urgent bail matters, including weekends.",
        "practice_areas": ["criminal", "cyber", "cheque_bounce"], "languages": ["en", "ta"],
        "courts": ["Principal Sessions Court, Chennai", "Madras High Court", "Egmore Metropolitan Magistrate Court"],
        "enrolment_year": 2013, "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/2290/2013",
        "office_address": "Flat 4B, Law Chambers, NSC Bose Road, Parrys, Chennai 600001",
        "consultation_fee": 2000, "fee_note": "Urgent bail consultations available the same day.",
        "rating": 4.7, "reviews": 51, "cases_handled": 520, "verified": True,
    },
    {
        "email": "fathima.begum@demo.legalai.in", "full_name": "Fathima Begum", "phone": "+919840011003",
        "state": "Tamil Nadu", "district": "Chennai", "city": "Chennai",
        "headline": "Consumer & property disputes · RERA, builders and insurance claims",
        "bio": "Fathima helps home buyers, consumers and small businesses recover what they are owed - from delayed "
               "flats and defective products to rejected insurance claims.",
        "practice_areas": ["consumer", "property", "civil"], "languages": ["en", "ta", "ur"],
        "courts": ["District Consumer Commission, Chennai (North)", "City Civil Court, Chennai", "TNRERA"],
        "enrolment_year": 2016, "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/3187/2016",
        "office_address": "22 Greams Road, Thousand Lights, Chennai 600006",
        "consultation_fee": 1000, "rating": 4.6, "reviews": 38, "cases_handled": 260, "verified": True,
    },
    {
        "email": "arjun.menon@demo.legalai.in", "full_name": "Arjun Menon", "phone": "+919840011004",
        "state": "Tamil Nadu", "district": "Chennai", "city": "Chennai",
        "firm_name": "Menon Legal LLP", "headline": "Corporate, commercial & arbitration · startups and SMEs",
        "bio": "Arjun advises founders and businesses on contracts, shareholder disputes, commercial suits, insolvency "
               "and arbitration.",
        "practice_areas": ["corporate", "arbitration", "ip", "documentation"], "languages": ["en", "ml", "ta"],
        "courts": ["Commercial Court, Chennai", "NCLT Chennai Bench", "Madras High Court"],
        "enrolment_year": 2009, "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/0981/2009",
        "office_address": "Level 6, Prestige Palladium Bayan, Greams Road, Chennai 600006",
        "consultation_fee": 3500, "rating": 4.9, "reviews": 29, "cases_handled": 180, "verified": True,
    },
    {
        "email": "lakshmi.narayanan@demo.legalai.in", "full_name": "Lakshmi Narayanan", "phone": "+919840011005",
        "state": "Tamil Nadu", "district": "Chennai", "city": "Chennai",
        "headline": "Labour, service & motor accident claims",
        "bio": "Lakshmi represents workers and families in wrongful termination, gratuity and PF claims, and in motor "
               "accident compensation before the MACT.",
        "practice_areas": ["labour", "motor_accident", "constitutional"], "languages": ["en", "ta", "te"],
        "courts": ["Labour Court, Chennai", "Motor Accident Claims Tribunal, Chennai", "Madras High Court"],
        "enrolment_year": 2014, "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/2756/2014",
        "office_address": "18 Luz Church Road, Mylapore, Chennai 600004",
        "consultation_fee": 800, "fee_note": "Free first consultation for accident victims' families.",
        "rating": 4.5, "reviews": 22, "cases_handled": 300, "verified": True, "availability": "busy",
    },
    {
        "email": "senthil.kumar@demo.legalai.in", "full_name": "Senthil Kumar", "phone": "+919840011006",
        "state": "Tamil Nadu", "district": "Coimbatore", "city": "Coimbatore",
        "headline": "Civil, property & banking recovery · Coimbatore",
        "bio": "Senthil handles partition suits, title disputes, cheque bounce and SARFAESI matters in Coimbatore and "
               "Tiruppur.",
        "practice_areas": ["property", "banking", "cheque_bounce", "civil"], "languages": ["en", "ta"],
        "courts": ["District Court, Coimbatore", "Debts Recovery Tribunal, Coimbatore"], "enrolment_year": 2007,
        "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/0712/2007",
        "office_address": "45 Race Course Road, Coimbatore 641018",
        "consultation_fee": 1000, "rating": 4.6, "reviews": 41, "cases_handled": 650, "verified": True,
    },
    {
        "email": "meenakshi.sundaram@demo.legalai.in", "full_name": "Meenakshi Sundaram", "phone": "+919840011007",
        "state": "Tamil Nadu", "district": "Madurai", "city": "Madurai",
        "headline": "Criminal & writ matters · Madurai Bench of Madras High Court",
        "bio": "Meenakshi practises before the Madurai Bench, handling bail, quashing petitions, writs and service "
               "matters for clients across southern Tamil Nadu.",
        "practice_areas": ["criminal", "constitutional", "family"], "languages": ["en", "ta"],
        "courts": ["Madurai Bench of Madras High Court", "Principal District Court, Madurai"], "enrolment_year": 2012,
        "bar_council": "Bar Council of Tamil Nadu & Puducherry", "enrolment_number": "MS/1765/2012",
        "office_address": "7 West Veli Street, Madurai 625001",
        "consultation_fee": 1200, "rating": 4.7, "reviews": 33, "cases_handled": 390, "verified": True,
    },
    {
        "email": "rohan.deshpande@demo.legalai.in", "full_name": "Rohan Deshpande", "phone": "+919820011008",
        "state": "Maharashtra", "district": "Mumbai City", "city": "Mumbai",
        "headline": "Commercial litigation & cheque bounce · Bombay High Court",
        "bio": "Rohan represents businesses and individuals in commercial suits, Section 138 complaints and recovery.",
        "practice_areas": ["corporate", "cheque_bounce", "civil"], "languages": ["en", "mr", "hi"],
        "courts": ["Bombay High Court", "Esplanade Court, Mumbai"], "enrolment_year": 2010,
        "bar_council": "Bar Council of Maharashtra & Goa", "enrolment_number": "MAH/2201/2010",
        "office_address": "Fort Chambers, Dalal Street, Fort, Mumbai 400001",
        "consultation_fee": 3000, "rating": 4.6, "reviews": 47, "cases_handled": 340, "verified": True,
    },
    {
        "email": "ananya.rao@demo.legalai.in", "full_name": "Ananya Rao", "phone": "+919880011009",
        "state": "Karnataka", "district": "Bengaluru (Bangalore) Urban", "city": "Bengaluru",
        "headline": "Cyber crime, IT & employment law · Bengaluru",
        "bio": "Ananya advises on online fraud, data misuse, harassment and employment disputes in the tech sector.",
        "practice_areas": ["cyber", "labour", "ip"], "languages": ["en", "kn", "hi", "ta"],
        "courts": ["Karnataka High Court", "City Civil Court, Bengaluru"], "enrolment_year": 2015,
        "bar_council": "Karnataka State Bar Council", "enrolment_number": "KAR/3011/2015",
        "office_address": "3rd Floor, 100 Feet Road, Indiranagar, Bengaluru 560038",
        "consultation_fee": 2500, "rating": 4.8, "reviews": 36, "cases_handled": 210, "verified": True,
    },
    {
        "email": "vikram.singh@demo.legalai.in", "full_name": "Vikram Singh", "phone": "+919810011010",
        "state": "Delhi", "district": "New Delhi", "city": "New Delhi",
        "headline": "Supreme Court & Delhi High Court · criminal and constitutional",
        "bio": "Vikram appears before the Supreme Court and the Delhi High Court in criminal appeals, SLPs and writs.",
        "practice_areas": ["criminal", "constitutional", "tax"], "languages": ["en", "hi", "pa"],
        "courts": ["Supreme Court of India", "Delhi High Court"], "enrolment_year": 2005,
        "bar_council": "Bar Council of Delhi", "enrolment_number": "D/1180/2005",
        "office_address": "Chamber 412, Lawyers' Chambers, Supreme Court, New Delhi 110001",
        "consultation_fee": 5000, "rating": 4.9, "reviews": 58, "cases_handled": 700, "verified": True,
    },
]

# Support staff who join a demo lawyer's practice (handovers between lawyer and support team).
STAFF: list[dict] = [
    {"email": "meera.support@demo.legalai.in", "full_name": "Meera Iyer", "phone": "+919840033001",
     "practice_of": "karthik.subramanian@demo.legalai.in", "role": "staff"},
]

CLIENTS: list[dict] = [
    {"email": "ravi.kumar@demo.legalai.in", "full_name": "Ravi Kumar", "phone": "+919840022001",
     "state": "Tamil Nadu", "district": "Chennai", "preferred_language": "en"},
    {"email": "divya.s@demo.legalai.in", "full_name": "Divya Srinivasan", "phone": "+919840022002",
     "state": "Tamil Nadu", "district": "Chennai", "preferred_language": "ta"},
]

REVIEWS = [
    "Explained every step of the case patiently. Very responsive.",
    "Got me a quick resolution. The reminders before each hearing were a big help.",
    "Professional and honest about what to expect.",
]
