from django.urls import path
from rest_framework.routers import SimpleRouter

from . import views

router = SimpleRouter()
router.register("attempts", views.AttemptViewSet, basename="panel-attempt")
router.register("employees", views.EmployeeViewSet, basename="panel-employee")
router.register("branches", views.BranchViewSet, basename="panel-branch")
router.register("shifts", views.ShiftViewSet, basename="panel-shift")
router.register("holidays", views.HolidayViewSet, basename="panel-holiday")
router.register("consent-texts", views.ConsentTextViewSet, basename="panel-consent-text")
router.register("offsite-checks", views.OffsiteCheckViewSet, basename="panel-offsite-check")

urlpatterns = [
    path("profile/", views.ProfileView.as_view(), name="panel-profile"),
    path("dashboard/", views.DashboardView.as_view(), name="panel-dashboard"),
    path("attendance/daily/", views.DailyView.as_view(), name="panel-daily"),
    path("stats/summary/", views.StatsSummaryView.as_view(), name="panel-stats-summary"),
    *router.urls,
]
