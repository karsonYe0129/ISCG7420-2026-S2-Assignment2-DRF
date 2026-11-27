from django.urls import include, path
from rest_framework.routers import DefaultRouter
from clinic import api

# 把 API 地址连接到对应的 ViewSet；appointments 处理患者预约。
router = DefaultRouter()
router.register("doctors", api.DoctorViewSet, basename="doctor")
router.register("slots", api.SlotViewSet, basename="slot")
router.register("appointments", api.BookingViewSet, basename="booking")
router.register("patients", api.PatientViewSet, basename="patient")
urlpatterns = [
    path("api/health/", api.health),
    path("api/auth/login/", api.LoginView.as_view()),
    path("api/auth/register/", api.register),
    path("api/auth/me/", api.me),
    path("api/auth/logout/", api.logout),
    path("api/", include(router.urls)),
]
