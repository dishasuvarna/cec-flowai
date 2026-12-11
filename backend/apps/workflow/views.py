from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsFaculty
from .models import ApprovalStep
from . import service
from .sla import sla_state


class Inbox(APIView):
    permission_classes = [IsFaculty]

    def get(self, request):
        from apps.events.views import app_to_dict
        steps = ApprovalStep.objects.filter(approver__user=request.user, status="PENDING").select_related("application")
        return Response([{"step_id": s.id, "role": s.role, "flow_step": service.ROLE_FLOW_STEP[s.role], "context": s.context,
                          "sla": sla_state(s), "application": app_to_dict(s.application)} for s in steps])


class Act(APIView):
    permission_classes = [IsFaculty]

    def post(self, request, pk):
        try:
            step = service.act(pk, request.user, request.data.get("decision", ""), request.data.get("remarks", ""))
        except ApprovalStep.DoesNotExist:
            return Response(status=404)
        except service.ApprovalError as e:
            return Response({"error": str(e)}, status=400)
        return Response({"step_id": step.id, "status": step.status})
