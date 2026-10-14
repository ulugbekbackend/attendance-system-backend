from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework_simplejwt.views import TokenRefreshView

from accounts import views as accounts
from attendance import views as attendance
from faces import views as faces

from .views import health

api_v1 = [
    path("health/", health, name="health"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    # Auth
    path("auth/login/", accounts.LoginView.as_view(), name="login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", accounts.LogoutView.as_view(), name="logout"),
    # Xodim
    path("me/", accounts.MeView.as_view(), name="me"),
    path("me/consent/", accounts.MyConsentView.as_view(), name="my-consent"),
    path("consent/", accounts.ConsentTextView.as_view(), name="consent-text"),
    path("faces/enroll/", faces.EnrollView.as_view(), name="enroll"),
    # Davomat
    path("attendance/challenge/", attendance.ChallengeView.as_view(), name="challenge"),
    path("attendance/check-in/", attendance.CheckInView.as_view(), name="check-in"),
    path("attendance/check-out/", attendance.CheckOutView.as_view(), name="check-out"),
    path("attendance/today/", attendance.TodayView.as_view(), name="today"),
    path("attendance/history/", attendance.HistoryView.as_view(), name="history"),
    path("attendance/stats/", attendance.StatsView.as_view(), name="stats"),
    # Boshqaruv paneli (manager / admin)
    path("manage/", include("panel.urls")),
    # Rasmlar (manager / admin)
    path("photos/<str:kind>/<int:pk>/", attendance.PhotoView.as_view(), name="photo"),
]

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
]
