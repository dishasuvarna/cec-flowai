"""Institutional dataset transcribed from the CEC documents:
  * Form-4A Academic Time Tables AY 2026-27 (III, V, VII sem, sections A and B)
  * Mentor/Mentee allotment list AY 2026-27

Notes / assumptions (change here, then re-run `seed_mock`):
  * DEPT: the time tables are headed "Information Science & Engineering" but the mentor list and the USNs
    (4CBxxCSxxx) are CSE. Everything is attached to ONE department so HOD / Tech Coordinator routing works.
  * Every instructor listed for a course is routed for that course's timetable slots (theory and lab).
  * Remedial, Mentoring (TG), departmental activities, the NSS/PE/Yoga/Music (non-credit) slots and "SET"
    (no instructor listed) have no subject faculty, so they create no approval.
  * HOD / Technical Coordinator / Dean / Principal names are not in the documents -> PLACEHOLDERS.
"""
import re

DEPT = {"code": "CSE", "name": "Computer Science and Engineering"}

# slot no -> (start, end)
SLOTS = {1: ("09:00", "09:55"), 2: ("10:15", "11:10"), 3: ("11:10", "12:05"), 4: ("13:00", "13:55"),
         5: ("13:55", "14:45"), 6: ("14:55", "15:40"), 7: ("15:40", "16:35")}

MON, TUE, WED, THU, FRI, SAT = range(6)

# ---- instructor shortcuts (normalised names) -------------------------------------------------------------
_ = {
    "pangal": "Ms. Ananya Pangal", "abhishek": "Dr. Abhishek S Rao", "namitha": "Ms. Namitha Arun",
    "navya": "Ms. Navyashree Shetty B", "sadhana": "Ms. Sadhana B", "yashaswini": "Ms. Yashaswini K L",
    "sushma": "Ms. Sushma M D", "stanley": "Mr. Stanley Pradeep D Souza", "deepthi": "Ms. Deepthi Preethika D'Souza",
    "ramesh": "Mr. Ramesh Nayak", "vasanth": "Mr. Vasanth Nayak", "ganesh": "Dr. Ganesh Pai", "shilpa": "Ms. Shilpa B",
    "pradeep": "Mr. Pradeep M", "sandeep": "Mr. Sandeep Kini M", "geetha": "Ms. Geethalaxmi",
    "ranganatha": "Mr. Ranganatha K", "gagan": "Mr. Gagan Bangera", "narayan": "Dr. Narayan Naik",
    "manoj": "Dr. H Manoj T Gadiyar", "aishwarya": "Ms. Aishwarya K",
}


def _c(code, name, *who):
    return {"code": code, "name": name, "who": [_[w] for w in who]}


SECTIONS = [
    {   # ---------------------------------------------------------------- III-A
        "semester": 3, "section": "A", "room": "LH 301", "advisor": _["sadhana"],
        "courses": {
            "PD&S": _c("1BMCAS301", "Probability, Distributions and Statistics", "pangal"),
            "OOP": _c("1BCSIP302", "Object Oriented Programming with Java", "abhishek", "namitha"),
            "IDS": _c("1BISPC303", "Introduction to Data Science", "navya"),
            "FCS": _c("1BISPC304", "Fundamentals of Computer Systems", "sadhana"),
            "DS&A": _c("1BCSPC305", "Data Structures and Applications", "yashaswini"),
            "DS Lab": _c("1BCSPL306", "Data Structures Laboratory", "yashaswini", "sushma"),
            "WAD": _c("1BISAL307", "Web Application Development", "stanley", "deepthi"),
            "CP/SP": _c("1BCSPJ308", "Community Project / Societal Project", "ramesh"),
        },
        "grid": {
            MON: [(1, 1, "PD&S"), (2, 2, "FCS"), (3, 3, "IDS"), (4, 4, "OOP")],
            TUE: [(1, 1, "FCS"), (2, 2, "OOP"), (3, 3, "PD&S"), (4, 4, "DS&A"), (5, 6, "WAD Lab|DS Lab")],
            WED: [(1, 1, "FCS"), (2, 3, "OOP Lab"), (4, 4, "IDS"), (5, 5, "PD&S")],
            THU: [(1, 1, "DS&A"), (2, 3, "WAD Lab|DS Lab"), (4, 4, "OOP"), (5, 5, "PD&S")],
            FRI: [(1, 1, "IDS"), (2, 2, "PD&S"), (3, 3, "FCS"), (4, 4, "DS&A"), (5, 5, "CP/SP")],
            SAT: [(1, 1, "PD&S"), (2, 2, "IDS"), (3, 3, "DS&A")],
        },
    },
    {   # ---------------------------------------------------------------- III-B
        "semester": 3, "section": "B", "room": "LH 302", "advisor": _["stanley"],
        "courses": {
            "PD&S": _c("1BMCAS301", "Probability, Distributions and Statistics", "pangal"),
            "OOP": _c("1BCSIP302", "Object Oriented Programming with Java", "vasanth", "stanley"),
            "IDS": _c("1BISPC303", "Introduction to Data Science", "ganesh"),
            "FCS": _c("1BISPC304", "Fundamentals of Computer Systems", "sadhana"),
            "DS&A": _c("1BCSPC305", "Data Structures and Applications", "shilpa"),
            "DS Lab": _c("1BCSPL306", "Data Structures Laboratory", "shilpa", "namitha"),
            "WAD": _c("1BISAL307", "Web Application Development", "sushma", "deepthi"),
            "CP/SP": _c("1BCSPJ308", "Community Project / Societal Project", "navya"),
        },
        "grid": {
            MON: [(1, 1, "OOP"), (2, 2, "IDS"), (3, 3, "DS&A"), (4, 4, "PD&S"), (5, 5, "FCS")],
            TUE: [(1, 1, "PD&S"), (2, 3, "WAD Lab|DS Lab"), (4, 4, "FCS")],
            WED: [(1, 1, "OOP"), (2, 2, "IDS"), (3, 3, "PD&S"), (4, 5, "OOP Lab")],
            THU: [(1, 1, "PD&S"), (2, 2, "FCS"), (3, 3, "DS&A"), (4, 4, "OOP"), (5, 5, "CP/SP")],
            FRI: [(1, 1, "FCS"), (2, 2, "IDS"), (3, 3, "DS&A"), (4, 4, "PD&S"), (5, 6, "WAD Lab|DS Lab")],
            SAT: [(1, 1, "OOP"), (2, 2, "FCS"), (3, 3, "PD&S")],
        },
    },
    {   # ---------------------------------------------------------------- V-A
        "semester": 5, "section": "A", "room": "LH 104", "advisor": _["aishwarya"],
        "courses": {
            "SE&PM": _c("BCS501", "Software Engineering & Project Management", "pradeep"),
            "CN": _c("BCS502", "Computer Networks", "vasanth", "sandeep"),
            "TOC": _c("BCS503", "Theory of Computations", "geetha"),
            "DV Lab": _c("BAIL504", "Data Visualization Lab", "stanley", "namitha", "deepthi"),
            "AI": _c("BCS515B", "Artificial Intelligence", "sandeep"),
            "MiniProject": _c("BIS586", "Mini Project", "sandeep"),
            "RM&IPR": _c("BRMK557", "Research Methodology and IPR", "ranganatha"),
            "ES": _c("BCS508", "Environmental Studies and E-Waste Management", "gagan"),
        },
        "grid": {
            MON: [(1, 1, "AI"), (2, 2, "SE&PM"), (4, 4, "TOC"), (5, 5, "ES"), (6, 7, "DV Lab|MiniProject")],
            TUE: [(1, 1, "RM&IPR"), (2, 2, "CN"), (3, 3, "SE&PM"), (4, 4, "TOC"), (5, 6, "MiniProject")],
            WED: [(1, 1, "TOC"), (2, 2, "AI"), (3, 3, "RM&IPR"), (4, 4, "ES")],
            THU: [(1, 1, "TOC"), (2, 2, "SE&PM"), (3, 3, "CN"), (4, 4, "RM&IPR"), (5, 5, "AI"), (6, 7, "DV Lab|MiniProject")],
            FRI: [(1, 1, "RM&IPR"), (2, 2, "CN"), (3, 3, "TOC"), (4, 5, "CN Lab")],
            SAT: [(1, 1, "RM&IPR"), (2, 2, "AI"), (3, 3, "CN")],
        },
    },
    {   # ---------------------------------------------------------------- V-B
        "semester": 5, "section": "B", "room": "LH 105", "advisor": _["yashaswini"],
        "courses": {
            "SE&PM": _c("BCS501", "Software Engineering & Project Management", "pradeep"),
            "CN": _c("BCS502", "Computer Networks", "sandeep", "navya"),
            "TOC": _c("BCS503", "Theory of Computations", "shilpa"),
            "DV Lab": _c("BAIL504", "Data Visualization Lab", "geetha", "ramesh"),
            "AI": _c("BCS515B", "Artificial Intelligence", "ramesh"),
            "MiniProject": _c("BIS586", "Mini Project", "pradeep"),
            "RM&IPR": _c("BRMK557", "Research Methodology and IPR", "yashaswini"),
            "ES": _c("BCS508", "Environmental Studies and E-Waste Management", "geetha"),
        },
        "grid": {
            MON: [(1, 1, "TOC"), (2, 2, "RM&IPR"), (4, 4, "SE&PM"), (5, 5, "AI"), (6, 6, "ES")],
            TUE: [(1, 1, "SE&PM"), (2, 3, "CN Lab"), (4, 4, "CN"), (5, 5, "TOC")],
            WED: [(1, 1, "AI"), (2, 3, "DV Lab|MiniProject"), (4, 4, "TOC"), (5, 5, "RM&IPR"), (6, 7, "MiniProject")],
            THU: [(1, 1, "TOC"), (2, 2, "CN"), (3, 3, "ES"), (4, 5, "DV Lab|MiniProject"), (6, 6, "RM&IPR")],
            FRI: [(1, 1, "TOC"), (2, 2, "RM&IPR"), (3, 3, "CN"), (4, 4, "AI"), (5, 5, "SE&PM")],
            SAT: [(1, 1, "CN"), (2, 2, "AI"), (3, 3, "SE&PM")],
        },
    },
    {   # ---------------------------------------------------------------- VII-A
        "semester": 7, "section": "A", "room": "CL 201", "advisor": _["narayan"],
        "courses": {
            "BDA": _c("BIS701", "Big Data Analytics", "gagan", "yashaswini"),
            "PC": _c("BCS702", "Parallel Computing", "sushma", "narayan"),
            "INS": _c("BIS703", "Information & Network Security", "ranganatha"),
            "DL": _c("BCS714A", "Deep Learning", "manoj"),
            "SQA": _c("BIS714B", "Software Quality Assurance", "ramesh"),
            "NTM": _c("BME755A", "Introduction to Non-Traditional Machining", "aishwarya"),
            "PROJECT WORK": _c("BIS786", "Major Project Phase-II", "ranganatha"),
        },
        "grid": {
            MON: [(1, 1, "BDA"), (2, 3, "PC Lab"), (4, 4, "INS"), (5, 5, "NTM")],
            TUE: [(1, 1, "DL|SQA"), (2, 3, "BDA Lab"), (5, 7, "PROJECT WORK")],
            WED: [(1, 1, "INS"), (2, 2, "PC"), (3, 3, "BDA"), (4, 4, "DL|SQA"), (5, 7, "PROJECT WORK")],
            THU: [(1, 1, "INS"), (2, 2, "NTM"), (3, 3, "DL|SQA"), (4, 4, "PC"), (5, 7, "PROJECT WORK")],
            FRI: [(1, 1, "PC"), (2, 2, "INS"), (3, 3, "NTM"), (4, 4, "BDA")],
            SAT: [(1, 3, "PROJECT WORK")],
        },
    },
    {   # ---------------------------------------------------------------- VII-B
        "semester": 7, "section": "B", "room": "CL 201", "advisor": _["pradeep"],
        "courses": {
            "BDA": _c("BIS701", "Big Data Analytics", "aishwarya", "stanley"),
            "PC": _c("BCS702", "Parallel Computing", "narayan", "gagan"),
            "INS": _c("BIS703", "Information & Network Security", "navya"),
            "DL": _c("BCS714A", "Deep Learning", "manoj"),
            "SQA": _c("BIS714B", "Software Quality Assurance", "ramesh"),
            "NTM": _c("BME755A", "Introduction to Non-Traditional Machining", "stanley"),
            "PROJECT WORK": _c("BIS786", "Major Project Phase-II", "sadhana"),
        },
        "grid": {
            MON: [(1, 1, "NTM"), (2, 3, "BDA Lab"), (4, 4, "INS")],
            TUE: [(1, 1, "DL|SQA"), (2, 2, "PC"), (3, 3, "BDA"), (4, 4, "INS"), (5, 7, "PROJECT WORK")],
            WED: [(1, 1, "BDA"), (2, 2, "NTM"), (3, 3, "INS"), (4, 4, "DL|SQA"), (5, 7, "PROJECT WORK")],
            THU: [(1, 1, "PC"), (2, 2, "INS"), (3, 3, "DL|SQA"), (4, 4, "BDA"), (5, 7, "PROJECT WORK")],
            FRI: [(1, 1, "PC"), (2, 3, "PC Lab"), (4, 4, "NTM"), (6, 7, "PROJECT WORK")],
            SAT: [(1, 3, "PROJECT WORK")],
        },
    },
]


def resolve_cell(courses, cell):
    """'WAD Lab|DS Lab' -> [course dicts]. A trailing ' Lab' falls back to the base course (OOP Lab -> OOP)."""
    out = []
    for tok in cell.split("|"):
        c = courses.get(tok) or courses.get(tok[:-4] if tok.endswith(" Lab") else tok)
        if c is None:
            raise KeyError(f"Unknown course '{tok}' in cell '{cell}'")
        out.append(c)
    return out


# ---- Mentor / mentee allotment list (year II/III/IV == semester 3/5/7) ----------------------------------------
YEAR_TO_SEM = {"II": 3, "III": 5, "IV": 7}
MENTORS = [  # (faculty, "year & section", USN ranges)
    ("Mr. Kishor Shivathaya", "II A", ["4CB25CS001-032"]),
    ("Dr. Pavithra D S", "II A", ["4CB25CS033-064"]),
    ("Ms. Saritha Suvarna", "II B", ["4CB25CS065-096"]),
    ("Dr. Babitha Ganesh Kulal", "II B", ["4CB25CS097-128"]),
    ("Mr. Shathananda Bhat P", "II C", ["4CB25CS129-159", "4CB25CS187"]),
    ("Ms. Sowmya K", "II C", ["4CB25CS160-186", "4CB24CS122", "4CB25CS188"]),  # + one diploma student without USN
    ("Dr. Rakshith M D", "III A", ["4CB24CS001-024"]),
    ("Dr. Gurudeva S Hiremath", "III A", ["4CB24CS025-048"]),
    ("Ms. Kavya A M", "III A & B", ["4CB24CS049-065", "4CB25CS400-406"]),
    ("Mr. Adithya M", "III B", ["4CB24CS066-089"]),
    ("Dr. Vinay P", "III B", ["4CB24CS090-113"]),
    ("Mr. Ravikumar D Kodadal", "III B & C", ["4CB24CS114-137"]),
    ("Dr. Sunil Kumar B L", "III C", ["4CB24CS138-161"]),
    ("Ms. Bhavana D", "III C", ["4CB24CS162-185", "4CB23CS140"]),
    ("Mr. Janardhana Bhat K", "IV A", ["4CB23CS001-018", "4CB23CS037-042"]),
    ("Ms. Aruna Kumari G K", "IV A", ["4CB23CS019-036", "4CB23CS043-048"]),
    ("Ms. Sushma", "IV A & B", ["4CB23CS049-054", "4CB23CS056-072"]),
    ("Ms. Annapurna M", "IV B", ["4CB23CS073-078", "4CB23CS091-108"]),
    ("Ms. Saritha M", "IV B", ["4CB23CS079-084", "4CB23CS109-126"]),
    ("Dr. Karthik Pai B H", "IV B & C", ["4CB23CS085-090", "4CB23CS127-139", "4CB23CS141-144"]),
    ("Ms. Verdine Saviola Noronha", "IV B & C", ["4CB23CS145-162", "4CB23CS187-190", "4CB24CS400-401"]),
    ("Mr. Ajay S Shet", "IV C", ["4CB23CS163-186"]),
]

_USN = re.compile(r"^(4CB\d{2}CS)(\d{3})(?:-(\d{3}))?$")


def mentor_for_usn(usn):
    """Mentor name for a USN according to the allotment list, or None. Explicit single USNs beat ranges."""
    m = re.match(r"^(4CB\d{2}CS)(\d{3})$", usn.strip().upper())
    if not m:
        return None
    prefix, n = m.group(1), int(m.group(2))
    for singles_only in (True, False):
        for name, _ys, ranges in MENTORS:
            for r in ranges:
                rm = _USN.match(r)
                if not rm or rm.group(1) != prefix or (singles_only != (rm.group(3) is None)):
                    continue
                if int(rm.group(2)) <= n <= int(rm.group(3) or rm.group(2)):
                    return name
    return None


# ---- Placeholders (names not present in the documents) -----------------------------------------------------------
ROLE_HOLDERS = [  # (employee id, name, role)
    ("F001", "HOD (placeholder)", "HOD"),
    ("F002", "Technical Coordinator (placeholder)", "TECH_COORD"),
    ("F003", "Dean (placeholder)", "DEAN"),
    ("F004", "Principal (placeholder)", "PRINCIPAL"),
    ("F005", "Hostel Warden (placeholder)", "WARDEN"),
]
UNRELATED = ("F900", "Unrelated Faculty")

# ---- Demo students (generic names; USNs fall inside the mentor allotment ranges) --------------------------------
# (usn, name, semester, section, attendance %)
DEMO_STUDENTS = [
    ("4CB24CS001", "Demo Student V-A 1", 5, "A", 90),
    ("4CB24CS025", "Demo Student V-A 2", 5, "A", 88),   # different mentor than 001
    ("4CB24CS066", "Demo Student V-B 1", 5, "B", 92),   # other section -> second Class Advisor
    ("4CB24CS030", "Demo Student V-A 3 (low attendance)", 5, "A", 60),  # blocked by the IMS step
    ("4CB23CS001", "Demo Student VII-A 1", 7, "A", 90),
    ("4CB25CS001", "Demo Student III-A 1", 3, "A", 90),
]


# ---- Attendance snapshots transcribed from the uploaded CEC PDF (CSE, Sem V Sec A, AY 2026-27) -------------------
# Two sources that disagree on purpose: the IMS dashboard print dated 10/12/2026 and the Form 11C shortage report.
# Form 11C is undated in the source, so its as_of below is an ASSUMPTION. Form 11C lists only shortages (< 85%).
# Names are anonymised (blueprint privacy rule); USNs and percentages are as printed.
from datetime import date as _date

DASHBOARD_AS_OF = _date(2026, 12, 10)
FORM_11C_AS_OF = _date(2026, 12, 1)   # ASSUMPTION
# (usn, anonymised name, semester, section, is_hosteller [synthetic flag for the hostel demo])
PDF_STUDENTS = [
    ("4CB24CS005", "Student V-A 005", 5, "A", False),
    ("4CB24CS033", "Student V-A 033", 5, "A", False),
    ("4CB25CS401", "Student V-A 401 (lateral entry)", 5, "A", True),
]
DASHBOARD = {  # columns BCS515B, BCS501, BCS502, BCS503, BCSL504, BCS508, BRMK557, BPEK559
    "4CB24CS005": {"BCS515B": 91, "BCS501": 90, "BCS502": 95, "BCS503": 79, "BCSL504": 75, "BCS508": 96, "BRMK557": 85, "BPEK559": 92},
    "4CB24CS033": {"BCS515B": 81, "BCS501": 72, "BCS502": 90, "BCS503": 81, "BCSL504": 84, "BCS508": 84, "BRMK557": 71, "BPEK559": 84},
    "4CB25CS401": {"BCS515B": 86, "BCS501": 88, "BCS502": 97, "BCS503": 79, "BCSL504": 84, "BCS508": 92, "BRMK557": 87, "BPEK559": 84},
}
FORM_11C = {
    "4CB24CS005": {"BCS503": 79, "BCS586": 83, "BRMK557": 82},
    "4CB24CS033": {"BCS503": 81, "BCSL504": 78, "BCS515B": 75, "BCS586": 83, "BCS508": 80,   # 75-85% list
                   "BCS501": 71, "BRMK557": 65},                                               # below-75% list
    "4CB25CS401": {"BCS503": 79, "BCSL504": 78, "BCS515B": 81, "BCS586": 83},
}
