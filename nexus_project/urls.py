from django.contrib import admin
from django.urls import path, include

from django.urls import path, include
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView




urlpatterns = [
    path('admin/', admin.site.urls),
    # This says: "If the URL starts with api/v1/, go look inside fleet/urls.py"
    path('api/v1/', include('fleet.urls')),
    path('api/v1/auth/login/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/v1/auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'), 


]