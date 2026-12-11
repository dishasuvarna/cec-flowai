"""Seed the CEC dataset (time tables + mentor list, see apps/academics/seed_data.py) and a few demo students.
Safe to re-run (get_or_create everywhere)."""
from datetime import time

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand

from apps.academics.models import (ClassAdvisorMapping, ClassSection, Department, MentorMapping, RoleAssignment,
                                   Subject, TimetableEntry)
from apps.academics import seed_data as D
from apps.accounts.models import FacultyProfile, StudentProfile, User
from apps.ims.models import AttendanceSnapshot, MockAttendance
from apps.policies.models import PolicyChunk, PolicyDocument

PW = "demo1234"


def _t(hhmm):
    h, m = hhmm.split(":")
    return time(int(h), int(m))


class Command(BaseCommand):
    help = "Seed the CEC time-table / mentor dataset plus demo students (placeholder HOD/TC/Dean/Principal)."

    def add_arguments(self, parser):
        parser.add_argument("--roster", action="store_true", help="print every faculty login (employee id, name)")

    def handle(self, *a, **k):
        pw_hash = make_password(PW)  # hash once: 100+ users would otherwise take minutes

        def make_user(username, role, **extra):
            u, made = User.objects.get_or_create(username=username, defaults={"role": role, **extra})
            if made:
                u.password = pw_hash
                u.save(update_fields=["password"])
            return u

        dept, _ = Department.objects.get_or_create(code=D.DEPT["code"], defaults={"name": D.DEPT["name"]})
        faculty, next_id = {}, {"tt": 101, "mentor": 201}

        def fac(name, bucket):
            if name not in faculty:
                eid = f"F{next_id[bucket]}"
                next_id[bucket] += 1
                faculty[name] = FacultyProfile.objects.get_or_create(
                    employee_id=eid, defaults={"user": make_user(eid, "FACULTY"), "name": name, "department": dept})[0]
            return faculty[name]

        # placeholders for roles the documents don't name
        for eid, name, role in D.ROLE_HOLDERS:
            f = FacultyProfile.objects.get_or_create(
                employee_id=eid, defaults={"user": make_user(eid, "FACULTY"), "name": name, "department": dept})[0]
            faculty[name] = f
            RoleAssignment.objects.get_or_create(faculty=f, role=role, department=None if role in ("DEAN", "PRINCIPAL", "WARDEN") else dept)
        eid, name = D.UNRELATED
        FacultyProfile.objects.get_or_create(employee_id=eid, defaults={"user": make_user(eid, "FACULTY"), "name": name, "department": dept})

        # sections, advisors, subjects, timetable
        sections, section_codes = {}, {}
        for sec in D.SECTIONS:
            cs, _ = ClassSection.objects.get_or_create(department=dept, semester=sec["semester"], section=sec["section"])
            sections[(sec["semester"], sec["section"])] = cs
            ClassAdvisorMapping.objects.get_or_create(class_section=cs, defaults={"advisor": fac(sec["advisor"], "tt")})
            subjects = {}
            for key, c in sec["courses"].items():
                subjects[key] = Subject.objects.get_or_create(code=c["code"], defaults={"name": c["name"][:100]})[0]
                for w in c["who"]:
                    fac(w, "tt")
            section_codes[(sec["semester"], sec["section"])] = sorted({c["code"] for c in sec["courses"].values()})
            seen = set()
            for day, cells in sec["grid"].items():
                for first, last, cell in cells:
                    for course in D.resolve_cell(sec["courses"], cell):
                        subj = next(s for key, s in subjects.items() if sec["courses"][key] is course)
                        for w in course["who"]:
                            key = (day, first, last, subj.id, w)
                            if key in seen:
                                continue
                            seen.add(key)
                            TimetableEntry.objects.get_or_create(
                                class_section=cs, subject=subj, faculty=faculty[w], weekday=day,
                                start=_t(D.SLOTS[first][0]), end=_t(D.SLOTS[last][1]))

        # mentors from the allotment list
        for name, _ys, _r in D.MENTORS:
            fac(name, "mentor")

        # demo students
        for usn, name, sem, secl, pct in D.DEMO_STUDENTS:
            cs = sections[(sem, secl)]
            sp, _ = StudentProfile.objects.get_or_create(user=make_user(usn, "STUDENT"), defaults={
                "usn": usn, "name": name, "class_section": cs, "parent_name": f"Parent of {name}",
                "parent_phone": "9000000000", "parent_email": f"parent.{usn.lower()}@example.com"})
            mentor = D.mentor_for_usn(usn)
            if mentor:
                MentorMapping.objects.get_or_create(student=sp, defaults={"mentor": faculty[mentor]})
            for code in section_codes[(sem, secl)]:
                MockAttendance.objects.get_or_create(usn=usn, subject_code=code, defaults={"held": 40, "attended": int(40 * pct / 100)})

        # students from the uploaded attendance PDF: IMS mock = dashboard, plus both dated snapshots
        for usn, name, sem, secl, hostel in D.PDF_STUDENTS:
            sp, _ = StudentProfile.objects.get_or_create(user=make_user(usn, "STUDENT"), defaults={
                "usn": usn, "name": name, "class_section": sections[(sem, secl)], "parent_name": f"Parent of {name}",
                "parent_phone": "9000000000", "parent_email": f"parent.{usn.lower()}@example.com", "is_hosteller": hostel})
            mentor = D.mentor_for_usn(usn)
            if mentor:
                MentorMapping.objects.get_or_create(student=sp, defaults={"mentor": faculty[mentor]})
            for code, pct in D.DASHBOARD[usn].items():
                MockAttendance.objects.get_or_create(usn=usn, subject_code=code, defaults={"held": 100, "attended": pct})
            for src, as_of, table in (("DASHBOARD", D.DASHBOARD_AS_OF, D.DASHBOARD), ("FORM_11C", D.FORM_11C_AS_OF, D.FORM_11C)):
                for code, pct in table[usn].items():
                    AttendanceSnapshot.objects.get_or_create(usn=usn, subject_code=code, source=src, as_of=as_of,
                                                             defaults={"percent": pct})

        a = make_user("admin1", "ADMIN", is_staff=True, is_superuser=True)
        doc, _ = PolicyDocument.objects.get_or_create(title="MOCK External Event Policy", source_ref="HST-01 (MOCK PLACEHOLDER)")
        for sec, txt in [("§1 Attendance", "MOCK: Students must satisfy the minimum attendance requirement to attend external events."),
                         ("§2 Approval", "MOCK: External event permission flow: team application, automatic IMS attendance check, Class Advisor, Subject Faculty, Technical Coordinator, Mentor, HOD, then final notification and audit record."),
                         ("§3 Financial support", "MOCK: Requests for financial support additionally require Dean / Principal approval before the request is finalised.")]:
            PolicyChunk.objects.get_or_create(document=doc, section_ref=sec, defaults={"text": txt})
        rules = [
            ("CEC Hostel Rules", "12.08.2016", "Hostel Rules (website PDF)", [
                ("Attendance and outpass 1", "Hostellers must be within the college premises by 7:30 PM and within the hostel before 9:30 PM for attendance, unless on an outpass."),
                ("Attendance and outpass 2", "An outpass must be obtained from the Warden well in advance; sign the movement register at the hostel gate, show the pass to security at the main gate and submit it on return. Wear the college ID when going out."),
                ("Attendance and outpass 3", "For a day's visit or outing, apply in writing to the Warden at least 2 days prior."),
                ("Discipline", "Ragging in any form is prohibited. Offenders face suspension and legal penalty under college and government norms.")]),
            ("CEC General Instructions", "2026", "General Instructions (website PDF)", [
                ("Office timings", "Students may interact with office staff 12:00 PM-2:00 PM and 3:50 PM-4:30 PM. No student engagement on Saturdays."),
                ("Devices", "Mobile phones with cameras are not permitted for students; such devices may be confiscated.")]),
        ]
        for title, version, src, chunks in rules:
            rd, _ = PolicyDocument.objects.get_or_create(title=title, defaults={"version": version, "source_ref": src})
            for sec, txt in chunks:
                PolicyChunk.objects.get_or_create(document=rd, section_ref=sec, defaults={"text": txt})

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(D.SECTIONS)} sections, {TimetableEntry.objects.count()} timetable slots, {len(faculty)} faculty. "
            f"Password for all users: {PW}"))
        self.stdout.write("Class Advisors: " + ", ".join(
            f"{m.class_section}={m.advisor.employee_id}" for m in ClassAdvisorMapping.objects.select_related("class_section", "advisor")))
        if k.get("roster"):
            for f in FacultyProfile.objects.order_by("employee_id"):
                self.stdout.write(f"{f.employee_id}  {f.name}")
