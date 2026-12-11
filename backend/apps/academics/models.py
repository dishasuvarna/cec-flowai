from django.db import models


class Department(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.code


class ClassSection(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE)
    semester = models.PositiveSmallIntegerField()
    section = models.CharField(max_length=2)

    class Meta:
        unique_together = ("department", "semester", "section")

    def __str__(self):
        return f"{self.department.code}-{self.semester}{self.section}"


class Subject(models.Model):
    code = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.code


class TimetableEntry(models.Model):
    class_section = models.ForeignKey(ClassSection, on_delete=models.CASCADE)
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    faculty = models.ForeignKey("accounts.FacultyProfile", on_delete=models.CASCADE)
    weekday = models.PositiveSmallIntegerField()  # 0=Mon
    start = models.TimeField()
    end = models.TimeField()


class MentorMapping(models.Model):
    student = models.OneToOneField("accounts.StudentProfile", on_delete=models.CASCADE)
    mentor = models.ForeignKey("accounts.FacultyProfile", on_delete=models.CASCADE)


class ClassAdvisorMapping(models.Model):
    class_section = models.OneToOneField(ClassSection, on_delete=models.CASCADE)
    advisor = models.ForeignKey("accounts.FacultyProfile", on_delete=models.CASCADE)


class RoleAssignment(models.Model):
    """TECH_COORD / HOD scoped to a department; DEAN / PRINCIPAL / WARDEN are institution-wide (department null)."""
    ROLES = [("TECH_COORD", "Technical Coordinator"), ("HOD", "HOD"),
             ("DEAN", "Dean"), ("PRINCIPAL", "Principal"), ("WARDEN", "Hostel Warden")]
    faculty = models.ForeignKey("accounts.FacultyProfile", on_delete=models.CASCADE)
    role = models.CharField(max_length=15, choices=ROLES)
    department = models.ForeignKey(Department, null=True, blank=True, on_delete=models.CASCADE)
