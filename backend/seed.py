"""Real Canara Engineering College (CSE) data for AY 2026-27. Run: python seed.py
Everyone's seeded password is: password123
Also writes data/real_attendance.xlsx (same format as the Excel upload).
"""
import csv
from datetime import date
from pathlib import Path

from openpyxl import Workbook

from app.config import DATA_DIR

SEED_DATA_DIR = Path(__file__).resolve().parent / "data"
from app.db import Base, SessionLocal, engine
from app.models import (Approval, Attendance, Hackathon, Subject, Team, TeamMember, Timetable, User)
from app.pdf import generate_letter
from app.security import hash_password

PW = "password123"
SEM = "2026-ODD"

# Canonical faculty list: (name, email, phone, vtu_id, aadhaar)
FACULTY = [
    ("Dr. Babitha Ganesh Kulal", "babitha.kulal@canaraengineering.in", "9400000101", "4DMIS0001224", "557869544532"),
    ("Dr. Demian Antony D'Mello", "demian.dmello@canaraengineering.in", "9400000102", "4CBCS0003227", "160278660114"),
    ("Dr. Gurudeva S Hiremath", "gurudeva.hiremath@canaraengineering.in", "9400000103", "4PMCS0005943", "766004300893"),
    ("Dr. Karthik Pai B H", "karthik.pai@canaraengineering.in", "9400000104", "4NMIS0015827", "837502685563"),
    ("Dr. Nagesh H R", "nagesh.hr@canaraengineering.in", "9400000105", "4JKIS0008581", "293405227578"),
    ("Dr. Nagesh Shenoy H", "nagesh.shenoy@canaraengineering.in", "9400000106", "4CBCS0003006", "890726236996"),
    ("Dr. Pavithra D S", "pavithra.ds@canaraengineering.in", "9400000107", "4CBCS0003173", "612993702489"),
    ("Dr. Rajgopal K T", "rajgopal.kt@canaraengineering.in", "9400000108", "4CBCS0003203", "792566738281"),
    ("Dr. Rakshith M D", "rakshith.md@canaraengineering.in", "9400000109", "4SUCS0004744", "139444124732"),
    ("Dr. Sunil Kumar B L", "sunil.kumar@canaraengineering.in", "9400000110", "4CBIS0002248", "107088095532"),
    ("Dr. Udaya Kumar K Shenoy", "udaya.shenoy@canaraengineering.in", "9400000111", "4NMCS0016747", "798962712346"),
    ("Dr. Vinay P", "vinay.p@canaraengineering.in", "9400000112", "4VPEC0008878", "676492585001"),
    ("Mr. Adithya M", "adithya.m@canaraengineering.in", "9400000113", "4CBCS0026418", "979312681448"),
    ("Mr. Ajay S Shet", "ajay.shet@canaraengineering.in", "9400000114", "4CBCS0012465", "393762434820"),
    ("Mr. Alok Ranjan", "alok.ranjan@canaraengineering.in", "9400000115", "4CBCS0002036", "574659971723"),
    ("Mr. Janardhana Bhat K", "janardhana.bhat@canaraengineering.in", "9400000116", "4SNIS0004013", "279069895809"),
    ("Mr. Kishor Shivathaya", "kishor.shivathaya@canaraengineering.in", "9400000117", "4BPCS0006278", "416469628331"),
    ("Mr. P Guruprasad Upadhya", "guruprasad.upadhya@canaraengineering.in", "9400000118", "4CBCS0099003", "900000000118"),
    ("Mr. Ravikumar D Kodadal", "ravikumar.kodadal@canaraengineering.in", "9400000119", "2KAIS0004856", "376603721611"),
    ("Mr. Shatananda Bhat P", "shatananda.bhat@canaraengineering.in", "9400000120", "4CBCS0003204", "562498413605"),
    ("Ms. Annapurna M", "annapurna.m@canaraengineering.in", "9400000121", "4CBCS0002666", "112157643353"),
    ("Ms. Aruna Kumari G K", "aruna.kumari@canaraengineering.in", "9400000122", "4JKIS0016209", "630256961054"),
    ("Ms. Bhavana D", "bhavana.d@canaraengineering.in", "9400000123", "4CBCS0027813", "832669436050"),
    ("Ms. Kavya A M", "kavya.am@canaraengineering.in", "9400000124", "4SFCS0013867", "403848526487"),
    ("Ms. Raksha Salian", "raksha.salian@canaraengineering.in", "9400000125", "4CBCS0099001", "900000000125"),
    ("Ms. Rashmi G S", "rashmi.gs@canaraengineering.in", "9400000126", "4CBCS0099002", "900000000126"),
    ("Ms. Saritha M", "saritha.m@canaraengineering.in", "9400000127", "4SUCS0000125", "552606017262"),
    ("Ms. Saritha Suvarna", "saritha.suvarna@canaraengineering.in", "9400000128", "4CBIS0009098", "280314527127"),
    ("Ms. Sowmya K", "sowmya.k@canaraengineering.in", "9400000129", "4SNCS0003309", "663038238205"),
    ("Ms. Sushma", "sushma@canaraengineering.in", "9400000130", "4JKCS0011904", "332668812734"),
    ("Mrs. Sukshma Shetty", "sukshma.shetty@canaraengineering.in", "9400000132", "4SHCS0017415", "498104638731"),
    ("Ms. Verdine Saviola Noronha", "verdine.noronha@canaraengineering.in", "9400000131", "4CBCS0002672", "166093908262"),
]

# Section -> Class Advisor (CA)
SECTION_CA = {
    "3A": "Ms. Aruna Kumari G K",
    "3B": "Ms. Saritha M",
    "3C": "Mr. Ravikumar D Kodadal",
    "5A": "Ms. Verdine Saviola Noronha",
    "5B": "Mr. Kishor Shivathaya",
    "5C": "Mr. Shatananda Bhat P",
    "7A": "Ms. Sushma",
    "7B": "Dr. Babitha Ganesh Kulal",
    "7C": "Dr. Vinay P",
}

# (code, name, primary_teacher_name, weekdays [0=Mon .. 5=Sat])
SUBJECTS = [
    # Sem III - Sec A
    ("1BMCAS301-3A", "Probability, Distributions and Statistics (PDS)", "Ms. Raksha Salian", [0, 1, 2, 3, 4]),
    ("1BCSIP302-3A", "Object Oriented Programming with Java (OOPS)", "Ms. Bhavana D", [0, 1, 4, 5]),
    ("1BCSPC303-3A", "Digital Design and Computer Organization (DDCO)", "Ms. Aruna Kumari G K", [0, 1, 2, 3, 5]),
    ("1BCSPC304-3A", "Operating Systems (OS)", "Dr. Karthik Pai B H", [1, 2, 3, 5]),
    ("1BCSPC305-3A", "Data Structures and Applications (DS)", "Dr. Demian Antony D'Mello", [1, 3, 4, 5]),
    ("1BCSPL306-3A", "Data Structures and Applications Lab (DS LAB)", "Mr. Adithya M", [0, 2]),
    ("1BCSAL307-3A", "Project Management with Git (Git LAB)", "Ms. Kavya A M", [0, 2]),
    # Sem III - Sec B
    ("1BMCAS301-3B", "Probability, Distributions and Statistics (PDS)", "Ms. Raksha Salian", [1, 2, 3, 4]),
    ("1BCSIP302-3B", "Object Oriented Programming with Java (OOPS)", "Dr. Nagesh H R", [0, 2, 3, 4, 5]),
    ("1BCSPC303-3B", "Digital Design and Computer Organization (DDCO)", "Ms. Saritha M", [0, 2, 3, 4, 5]),
    ("1BCSPC304-3B", "Operating Systems (OS)", "Dr. Babitha Ganesh Kulal", [1, 2, 4, 5]),
    ("1BCSPC305-3B", "Data Structures and Applications (DS)", "Ms. Saritha Suvarna", [0, 2, 3, 5]),
    ("1BCSPL306-3B", "Data Structures and Applications Lab (DS LAB)", "Ms. Saritha Suvarna", [0, 1]),
    ("1BCSAL307-3B", "Project Management with Git (Git LAB)", "Ms. Bhavana D", [0, 1]),
    # Sem III - Sec C
    ("1BMCAS301-3C", "Probability, Distributions and Statistics (PDS)", "Ms. Rashmi G S", [0, 1, 2, 4]),
    ("1BCSIP302-3C", "Object Oriented Programming with Java (OOPS)", "Mr. Shatananda Bhat P", [0, 1, 2, 3, 5]),
    ("1BCSPC303-3C", "Digital Design and Computer Organization (DDCO)", "Dr. Vinay P", [0, 1, 3, 4, 5]),
    ("1BCSPC304-3C", "Operating Systems (OS)", "Mr. Ajay S Shet", [1, 2, 4, 5]),
    ("1BCSPC305-3C", "Data Structures and Applications (DS)", "Ms. Sowmya K", [0, 1, 2, 5]),
    ("1BCSPL306-3C", "Data Structures and Applications Lab (DS LAB)", "Ms. Sowmya K", [3, 4]),
    ("1BCSAL307-3C", "Project Management with Git (Git LAB)", "Mr. Adithya M", [3, 4]),
    ("1BMDAS310-3C", "Additional Mathematics - I (Dip Maths)", "Mr. P Guruprasad Upadhya", [4]),
    # Sem V - Sec A
    ("BCS501-5A", "Software Engineering & Project Management (SE & PM)", "Ms. Aruna Kumari G K", [1, 3, 4, 5]),
    ("BCS502-5A", "Computer Networks (CN)", "Dr. Rajgopal K T", [0, 2, 3, 5]),
    ("BCS503-5A", "Theory of Computation (TOC)", "Dr. Sunil Kumar B L", [0, 1, 2, 3, 4, 5]),
    ("BCSL504-5A", "Web Technology Lab (Web Lab)", "Ms. Verdine Saviola Noronha", [1, 2]),
    ("BCS515B-5A", "Artificial Intelligence (AI)", "Ms. Verdine Saviola Noronha", [1, 3, 4, 5]),
    ("BCS586-5A", "Mini Project", "Ms. Saritha Suvarna", [1, 2, 4]),
    ("BRMK557-5A", "Research Methodology and IPR (RM)", "Dr. Rakshith M D", [0, 1, 3, 4]),
    ("BCS508-5A", "Environmental Studies and E-waste Management (EVS)", "Mr. Ajay S Shet", [0, 2]),
    ("BPEK559-5A", "Physical Education & Sports (PE)", "Ms. Saritha M", [3]),
    ("BNSK559-5A", "National Service Scheme (NSS)", "Ms. Kavya A M", [3]),
    # Sem V - Sec B
    ("BCS501-5B", "Software Engineering & Project Management (SE & PM)", "Ms. Annapurna M", [2, 3, 4, 5]),
    ("BCS502-5B", "Computer Networks (CN)", "Mr. Kishor Shivathaya", [0, 1, 2, 4, 5]),
    ("BCS503-5B", "Theory of Computation (TOC)", "Ms. Saritha M", [0, 1, 2, 3, 4, 5]),
    ("BCSL504-5B", "Web Technology Lab (Web Lab)", "Ms. Annapurna M", [0, 1]),
    ("BCS515B-5B", "Artificial Intelligence (AI)", "Mr. Ravikumar D Kodadal", [0, 2, 3, 5]),
    ("BCS586-5B", "Mini Project", "Dr. Pavithra D S", [0, 1, 2]),
    ("BRMK557-5B", "Research Methodology and IPR (RM)", "Ms. Sowmya K", [1, 2, 3, 4]),
    ("BCS508-5B", "Environmental Studies and E-waste Management (EVS)", "Ms. Kavya A M", [3, 4]),
    ("BPEK559-5B", "Physical Education & Sports (PE)", "Ms. Saritha M", [3]),
    ("BNSK559-5B", "National Service Scheme (NSS)", "Ms. Kavya A M", [3]),
    # Sem V - Sec C
    ("BCS501-5C", "Software Engineering & Project Management (SE & PM)", "Ms. Sushma", [1, 2, 3, 5]),
    ("BCS502-5C", "Computer Networks (CN)", "Dr. Nagesh H R", [0, 1, 2, 5]),
    ("BCS503-5C", "Theory of Computation (TOC)", "Mr. Janardhana Bhat K", [0, 1, 2, 3, 4, 5]),
    ("BCSL504-5C", "Web Technology Lab (Web Lab)", "Dr. Rakshith M D", [3, 4]),
    ("BCS515B-5C", "Artificial Intelligence (AI)", "Ms. Kavya A M", [0, 1, 2, 5]),
    ("BCS586-5C", "Mini Project", "Ms. Sushma", [1, 3, 4]),
    ("BRMK557-5C", "Research Methodology and IPR (RM)", "Dr. Vinay P", [1, 2, 3, 4]),
    ("BCS508-5C", "Environmental Studies and E-waste Management (EVS)", "Mr. Ravikumar D Kodadal", [0, 2]),
    ("BPEK559-5C", "Physical Education & Sports (PE)", "Ms. Bhavana D", [3]),
    ("BNSK559-5C", "National Service Scheme (NSS)", "Ms. Kavya A M", [3]),
    # Sem VII - Sec A
    ("BCS701-7A", "Internet of Things (IOT)", "Dr. Gurudeva S Hiremath", [0, 1, 3, 4]),
    ("BCS702-7A", "Parallel Computing (PC)", "Mr. Janardhana Bhat K", [0, 1, 2, 3]),
    ("BCS703-7A", "Cryptography & Network Security (CNS)", "Dr. Udaya Kumar K Shenoy", [0, 1, 3, 4]),
    ("BCS714D-7A", "Big Data Analytics (BDA)", "Dr. Karthik Pai B H", [2, 3, 4]),
    ("BME755A-7A", "Introduction to Non Traditional Machining (NTM)", "Ms. Annapurna M", [0, 2, 4]),
    ("BCS786-7A", "Major Project Phase-II", "Dr. Gurudeva S Hiremath", [2, 3, 5]),
    # Sem VII - Sec B
    ("BCS701-7B", "Internet of Things (IOT)", "Dr. Rakshith M D", [0, 2, 3]),
    ("BCS702-7B", "Parallel Computing (PC)", "Dr. Pavithra D S", [0, 1, 3, 4]),
    ("BCS703-7B", "Cryptography & Network Security (CNS)", "Mr. Shatananda Bhat P", [1, 2, 3, 4]),
    ("BCS714D-7B", "Big Data Analytics (BDA)", "Dr. Babitha Ganesh Kulal", [0, 1, 4]),
    ("BME755A-7B", "Introduction to Non Traditional Machining (NTM)", "Mr. Ajay S Shet", [0, 1, 4]),
    ("BCS786-7B", "Major Project Phase-II", "Dr. Babitha Ganesh Kulal", [0, 1, 5]),
    # Sem VII - Sec C
    ("BCS701-7C", "Internet of Things (IOT)", "Ms. Sushma", [0, 1, 2, 4]),
    ("BCS702-7C", "Parallel Computing (PC)", "Dr. Sunil Kumar B L", [0, 1, 3, 4]),
    ("BCS703-7C", "Cryptography & Network Security (CNS)", "Mr. Alok Ranjan", [0, 1, 2, 3]),
    ("BCS714D-7C", "Big Data Analytics (BDA)", "Mr. Adithya M", [0, 1, 4]),
    ("BME755A-7C", "Introduction to Non Traditional Machining (NTM)", "Mr. Kishor Shivathaya", [2, 3, 4]),
    ("BCS786-7C", "Major Project Phase-II", "Dr. Vinay P", [3, 4, 5]),
]


def _usn_range(prefix: str, start: int, end: int):
    return [f"{prefix}{i:03d}" for i in range(start, end + 1)]


TG_MAP = {}
for usn in _usn_range("4CB25CS", 1, 32):
    TG_MAP[usn] = "Mr. Kishor Shivathaya"
for usn in _usn_range("4CB25CS", 33, 64):
    TG_MAP[usn] = "Dr. Pavithra D S"
for usn in _usn_range("4CB25CS", 65, 96):
    TG_MAP[usn] = "Ms. Saritha Suvarna"
for usn in _usn_range("4CB25CS", 97, 128):
    TG_MAP[usn] = "Dr. Babitha Ganesh Kulal"
for usn in _usn_range("4CB25CS", 129, 159) + ["4CB25CS187"]:
    TG_MAP[usn] = "Mr. Shatananda Bhat P"
for usn in _usn_range("4CB25CS", 160, 186) + ["4CB24CS122", "4CB25CS188"]:
    TG_MAP[usn] = "Ms. Sowmya K"

for usn in _usn_range("4CB24CS", 1, 24):
    TG_MAP[usn] = "Dr. Rakshith M D"
for usn in _usn_range("4CB24CS", 25, 48):
    TG_MAP[usn] = "Dr. Gurudeva S Hiremath"
for usn in _usn_range("4CB24CS", 49, 65) + _usn_range("4CB25CS", 400, 406):
    TG_MAP[usn] = "Ms. Kavya A M"
for usn in _usn_range("4CB24CS", 66, 89):
    TG_MAP[usn] = "Mr. Adithya M"
for usn in _usn_range("4CB24CS", 90, 113):
    TG_MAP[usn] = "Dr. Vinay P"
for usn in _usn_range("4CB24CS", 114, 137):
    if usn != "4CB24CS122":
        TG_MAP[usn] = "Mr. Ravikumar D Kodadal"
for usn in _usn_range("4CB24CS", 138, 161):
    TG_MAP[usn] = "Dr. Sunil Kumar B L"
for usn in _usn_range("4CB24CS", 162, 185) + ["4CB23CS140"]:
    TG_MAP[usn] = "Ms. Bhavana D"

for usn in _usn_range("4CB23CS", 1, 18) + _usn_range("4CB23CS", 37, 42) + _usn_range("4CB23CS", 141, 144):
    TG_MAP[usn] = "Mr. Janardhana Bhat K"
for usn in _usn_range("4CB23CS", 19, 36) + _usn_range("4CB23CS", 43, 48):
    TG_MAP[usn] = "Ms. Aruna Kumari G K"
for usn in _usn_range("4CB23CS", 49, 72):
    TG_MAP[usn] = "Ms. Sushma"
for usn in _usn_range("4CB23CS", 73, 78) + _usn_range("4CB23CS", 91, 108):
    TG_MAP[usn] = "Ms. Annapurna M"
for usn in _usn_range("4CB23CS", 79, 84) + _usn_range("4CB23CS", 109, 126):
    TG_MAP[usn] = "Ms. Saritha M"
for usn in _usn_range("4CB23CS", 85, 90) + _usn_range("4CB23CS", 127, 139) + _usn_range("4CB23CS", 145, 162):
    TG_MAP[usn] = "Dr. Karthik Pai B H"
for usn in _usn_range("4CB23CS", 187, 190) + _usn_range("4CB24CS", 400, 401):
    TG_MAP[usn] = "Ms. Verdine Saviola Noronha"
for usn in _usn_range("4CB23CS", 163, 186):
    TG_MAP[usn] = "Mr. Ajay S Shet"


def _student_section(usn: str, semester: int) -> str:
    if semester == 3:
        if usn.startswith("4CB25CB"):
            return "3A"
        num = int(usn[-3:])
        if num <= 64:
            return "3A"
        if num <= 128:
            return "3B"
        return "3C"
    if semester == 5:
        if usn.startswith("4CB25CS4"):
            return "5A"
        num = int(usn[-3:])
        if num <= 58:
            return "5A"
        if num <= 121:
            return "5B"
        return "5C"
    # semester == 7
    if usn.startswith("4CB24CS4"):
        return "7B"
    num = int(usn[-3:])
    if num <= 65:
        return "7A"
    if num <= 126:
        return "7B"
    return "7C"


def _load_attendance_rows():
    """Yields (usn, subject_code_with_section, percent) from real CSVs."""
    for fname in ("attendance_sem5.csv", "attendance_sem7.csv"):
        with open(SEED_DATA_DIR / fname, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            subj_cols = [c for c in reader.fieldnames if c not in ("section", "usn")]
            for row in reader:
                sec = row["section"].strip()
                usn = row["usn"].strip().upper()
                for col in subj_cols:
                    val = row[col].strip()
                    if val and val.upper() != "NA":
                        yield usn, f"{col}-{sec}", float(val)


def run(db):
    pw_hash = hash_password(PW)
    ca_names = set(SECTION_CA.values())
    tg_names = set(TG_MAP.values())

    def user(**kw):
        u = User(password_hash=pw_hash, **kw)
        db.add(u)
        db.flush()
        return u

    hod = user(name="Dr. Rajgopal K T (HoD)", email="hod@canaraengineering.in", role="hod", phone="9400000001",
               vtu_id="HODCSE001", aadhaar="900000000001")
    user(name="Dept. Technical Coordinator (CSE)", email="coord@canaraengineering.in",
         role="coordinator", phone="9400000002", vtu_id="COORDCSE01", aadhaar="900000000002")

    faculty = {}
    for name, email, phone, vtu_id, aadhaar in FACULTY:
        role = "ca" if name in ca_names else ("tg" if name in tg_names else "teacher")
        faculty[name] = user(name=name, email=email, role=role, phone=phone,
                             vtu_id=vtu_id, aadhaar=aadhaar)

    # Subjects and weekly timetables
    subj_ids = {}
    for code, title, teacher_name, days in SUBJECTS:
        s = Subject(code=code, name=title, teacher_id=faculty[teacher_name].id)
        db.add(s)
        db.flush()
        subj_ids[code] = s.id
        for d in days:
            db.add(Timetable(subject_id=s.id, weekday=d))

    # 571 CSE students
    with open(SEED_DATA_DIR / "students.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            usn = row["usn"].strip().upper()
            sem = int(row["semester"])
            sec = _student_section(usn, sem)
            ca_id = faculty[SECTION_CA[sec]].id
            tg_name = TG_MAP.get(usn)
            tg_id = faculty[tg_name].id if tg_name else ca_id
            db.add(User(
                usn=usn,
                aadhaar=(row.get("aadhaar") or "").strip(),
                alt_aadhaar=(row.get("alt_aadhaar") or "").strip() or None,
                name=row["name"].strip(),
                email=row["email"].strip().lower(),
                phone=row["phone"].strip(),
                role="student",
                password_hash=pw_hash,
                tg_id=tg_id,
                ca_id=ca_id,
            ))
    db.flush()

    # Real attendance records (Sem V & Sem VII)
    for usn, code, pct in _load_attendance_rows():
        db.add(Attendance(usn=usn, subject_id=subj_ids[code], percent=pct))

    db.commit()


def write_excel():
    wb = Workbook()
    ws = wb.active
    ws.append(["usn", "subject_code", "percent"])
    for usn, code, pct in _load_attendance_rows():
        ws.append([usn, code, pct])
    path = DATA_DIR / "real_attendance.xlsx"
    wb.save(path)
    return path


if __name__ == "__main__":
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        run(db)
        # Demo: nothing may show "approved" until a person approves it, whatever AUTOPILOT says in .env.
        # The HOD can still switch Autopilot on later in Agent center.
        from app import settings_store
        settings_store.set_value(db, "autopilot", "off")
        db.commit()
    print("Autopilot: OFF (every approval waits for the named person)")
    print("Seeded 571 CSE students, 31 faculty, 70 section-subjects, and real attendance.")
    print("Excel written to", write_excel())
    print("Logins (password123): hod@canaraengineering.in, coord@canaraengineering.in,")
    print("faculty emails e.g. aruna.kumari@canaraengineering.in, verdine.noronha@canaraengineering.in,")
    print("students by USN e.g. 4CB24CS041 (Disha G), 4CB24CS002 (Abhinav Ravindra), 4CB23CS001 (A Ankitha)")
