from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import PassengerViewSet, PassengerRelationViewSet

router = DefaultRouter()
router.register(r"passengers", PassengerViewSet, basename="pasajeros")
router.register(r"relations", PassengerRelationViewSet, basename="pasajeros-relation")

urlpatterns = [
    path("", include(router.urls)),
]
