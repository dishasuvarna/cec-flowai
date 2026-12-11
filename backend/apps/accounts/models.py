from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "STUDENT"
        FACULTY = "FACULTY"
        ADMIN = "ADMIN"

    role = models.CharField(max_length=10, choices=Role.choices, default=Role.STUDENT)
    # username = USN for students, employee id for faculty/admin


class StudentProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="student")
    usn = models.CharField(max_length=20, unique=True, db_index=True)
    name = models.CharField(max_length=120)
    class_section = models.ForeignKey("academics.ClassSection", on_delete=models.PROTECT)
    parent_name = models.CharField(max_length=120, blank=True)
    parent_phone = models.CharField(max_length=20, blank=True)
    parent_email = models.EmailField(blank=True)
    is_hosteller = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.usn} {self.name}"


class FacultyProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="faculty")
    employee_id = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    department = models.ForeignKey("academics.Department", null=True, on_delete=models.SET_NULL)

    def __str__(self):
        return self.name
