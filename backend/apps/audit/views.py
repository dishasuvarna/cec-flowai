from django.db.models import Count
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsAdminRole
from apps.events.models import EventApplication
from apps.events.views import app_to_dict
from .models import AuditLog
from .service import verify_chain


class AdminOverviewView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        ok, bad_id = verify_chain()
        return Response({
            "counts": dict(EventApplication.objects.values_list("status").annotate(c=Count("id"))),
            "audit_chain_valid": ok, "audit_first_bad_id": bad_id,
            "applications": [app_to_dict(a) for a in EventApplication.objects.order_by("-created_at")[:50]],
            "audit": list(AuditLog.objects.order_by("-id").values("id", "ts", "actor", "action", "entity", "entity_id")[:50]),
        })
