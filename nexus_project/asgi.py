import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter, URLRouter
from django.urls import path
from fleet.consumers import DeviceConsumer

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'nexus_project.settings')

application = ProtocolTypeRouter({
    "http": get_asgi_application(),
    "websocket": URLRouter([
        # The WebSocket URL the ESP32 will connect to
        path('ws/hardware/<uuid:device_id>/', DeviceConsumer.as_asgi()),
    ]),
})