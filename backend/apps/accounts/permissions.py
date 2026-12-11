from rest_framework.permissions import BasePermission


class _Role(BasePermission):
    role = None

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.role == self.role)


class IsStudent(_Role):
    role = "STUDENT"


class IsFaculty(_Role):
    role = "FACULTY"


class IsAdminRole(_Role):
    role = "ADMIN"
