# inteligencia_artificial/urls.py
from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ForecastViewSet
from .views_chat import ChatBotView

router = DefaultRouter()
router.register(r"forecast", ForecastViewSet, basename="forecast")

urlpatterns = [
    path("", include(router.urls)),
    path("chat/", ChatBotView.as_view(), name="inteligencia_artificial-chat"),
]
