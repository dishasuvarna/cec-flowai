from datetime import time
from django.core.management.base import BaseCommand

from apps.academics.models import *
from apps.accounts.models import FacultyProfile, StudentProfile, User
from apps.ims.models import MockAttendance
from apps.policies.models import PolicyChunk, PolicyDocument

PW = "demo1234"


class Command(BaseCommand):
    help = "Seed MOCK data (all institutional content is placeholder)."

    def handle(self, *a, **k):
        d, _ = Department.objects.get_or_create(code="CSE", defaults={"name": "Computer Science"})
        cs, _ = ClassSection.objects.get_or_create(department=d, semester=5, section="A")
        subs = [Subject.objects.get_or_create(code=c, defaults={"name": n})[0] for c, n in [("CS501", "DBMS"), ("CS502", "OS")]]

        def fac(eid, name, dept=d):
            u, made = User.objects.get_or_create(username=eid, defaults={"role": "FACULTY"})
            if made: u.set_password(PW); u.save()
            return FacultyProfile.objects.get_or_create(user=u, defaults={"employee_id": eid, "name": name, "department": dept})[0]

        adv, s1, s2, tc, mentor, hod, dean, prin, other = [fac(i, n) for i, n in [
            ("F001", "Class Advisor"), ("F002", "Prof. DBMS"), ("F003", "Prof. OS"), ("F004", "Tech Coordinator"),
            ("F005", "Mentor"), ("F006", "HOD CSE"), ("F007", "Dean"), ("F008", "Principal"), ("F900", "Unrelated Faculty")]]
        for f, r, dept in [(tc, "TECH_COORD", d), (hod, "HOD", d), (dean, "DEAN", None), (prin, "PRINCIPAL", None)]:
            RoleAssignment.objects.get_or_create(faculty=f, role=r, department=dept)
        ClassAdvisorMapping.objects.get_or_create(class_section=cs, defaults={"advisor": adv})
        for wd in range(6):
            for sub, f, h in ((subs[0], s1, 9), (subs[1], s2, 10)):
                TimetableEntry.objects.get_or_create(class_section=cs, subject=sub, faculty=f, weekday=wd,
                                                     defaults={"start": time(h), "end": time(h + 1)})
        data = [("1CE22CS001", "Asha Rao", 90), ("1CE22CS002", "Bharath K", 85), ("1CE22CS003", "Chitra S", 88), ("1CE22CS004", "Dev P", 60)]
        for usn, name, pct in data:
            u, made = User.objects.get_or_create(username=usn, defaults={"role": "STUDENT"})
            if made: u.set_password(PW); u.save()
            sp, _ = StudentProfile.objects.get_or_create(user=u, defaults={
                "usn": usn, "name": name, "class_section": cs, "parent_name": f"Parent of {name}",
                "parent_phone": "9000000000", "parent_email": f"parent.{usn.lower()}@example.com"})
            MentorMapping.objects.get_or_create(student=sp, defaults={"mentor": mentor})
            MockAttendance.objects.get_or_create(usn=usn, subject_code="CS501", defaults={"held": 40, "attended": int(40 * pct / 100)})
            MockAttendance.objects.get_or_create(usn=usn, subject_code="CS502", defaults={"held": 40, "attended": int(40 * pct / 100)})
        a, made = User.objects.get_or_create(username="admin1", defaults={"role": "ADMIN", "is_staff": True, "is_superuser": True})
        if made: a.set_password(PW); a.save()
        doc, _ = PolicyDocument.objects.get_or_create(title="MOCK External Event Policy", source_ref="HST-01 (MOCK PLACEHOLDER)")
        for sec, txt in [("§1 Attendance", "MOCK: Students must satisfy the minimum attendance requirement to attend external events."),
                         ("§2 Approval", "MOCK: External event permission flow: team application, automatic IMS attendance check, Class Advisor, Subject Faculty, Technical Coordinator, Mentor, HOD, then final notification and audit record."),
                         ("§3 Financial support", "MOCK: Requests for financial support additionally require Dean / Principal approval before the HOD-approved request is finalised.")]:
            PolicyChunk.objects.get_or_create(document=doc, section_ref=sec, defaults={"text": txt})
        self.stdout.write(self.style.SUCCESS(f"Seeded. Password for all users: {PW}. Students 1CE22CS001..4 (004 ineligible), faculty F001-F008, admin1"))
