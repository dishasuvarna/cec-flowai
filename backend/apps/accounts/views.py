from rest_framework.response import Response
from rest_framework.views import APIView


class MeView(APIView):
    def get(self, request):
        u = request.user
        data = {"id": u.id, "username": u.username, "role": u.role}
        if u.role == "STUDENT":
            s = u.student
            data.update(name=s.name, usn=s.usn, class_section=str(s.class_section))
        elif u.role == "FACULTY":
            data.update(name=u.faculty.name, roles=list(
                u.faculty.roleassignment_set.values_list("role", flat=True)))
        return Response(data)
