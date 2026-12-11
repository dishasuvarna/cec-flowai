"""IMS integration boundary. Everything else depends only on IMSProvider."""
from abc import ABC, abstractmethod
from dataclasses import dataclass

from django.conf import settings


@dataclass(frozen=True)
class SubjectAttendance:
    subject_code: str
    held: int
    attended: int


class IMSProvider(ABC):
    @abstractmethod
    def get_attendance(self, usn: str) -> list[SubjectAttendance]: ...


class MockIMSProvider(IMSProvider):
    def get_attendance(self, usn):
        from .models import MockAttendance
        return [SubjectAttendance(r.subject_code, r.held, r.attended)
                for r in MockAttendance.objects.filter(usn=usn)]


class RealIMSProvider(IMSProvider):
    """TODO: implement once authorised API access is granted. Use read-only scoped credentials."""
    def get_attendance(self, usn):
        raise NotImplementedError("IMS API access not yet authorised")


def get_provider() -> IMSProvider:
    return RealIMSProvider() if settings.IMS_PROVIDER == "real" else MockIMSProvider()
