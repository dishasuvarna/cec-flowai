from django.contrib import admin
from django.urls import path
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from apps.accounts.views import MeView
from apps.events import views as ev
from apps.workflow import views as wf
from apps.policies.views import PolicySearchView
from apps.audit.views import AdminOverviewView

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/auth/token/", TokenObtainPairView.as_view()),
    path("api/auth/refresh/", TokenRefreshView.as_view()),
    path("api/me/", MeView.as_view()),
    path("api/events/", ev.EventListCreate.as_view()),
    path("api/events/verify-usn/", ev.VerifyUSN.as_view()),
    path("api/events/<int:pk>/", ev.EventDetail.as_view()),
    path("api/events/<int:pk>/letter/", ev.EventLetter.as_view()),
    path("api/verify/od/<str:token>/", ev.VerifyLetter.as_view()),
    path("api/approvals/inbox/", wf.Inbox.as_view()),
    path("api/approvals/<int:pk>/act/", wf.Act.as_view()),
    path("api/policies/search/", PolicySearchView.as_view()),
    path("api/admin/overview/", AdminOverviewView.as_view()),
]
