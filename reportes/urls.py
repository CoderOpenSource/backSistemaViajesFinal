from rest_framework.routers import DefaultRouter
from .views import ReportsViewSet

router = DefaultRouter()
router.register(r"reportes", ReportsViewSet, basename="reportes")
urlpatterns = router.urls
