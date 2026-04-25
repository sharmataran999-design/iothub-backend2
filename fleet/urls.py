from django.urls import path
from .views import TelemetryIngestView, DeviceListView, DeviceToggleView, DeviceStatusView, FirmwareGeneratorView

urlpatterns = [
    # This maps to: /api/v1/hardware/telemetry/
    path('hardware/telemetry/', TelemetryIngestView.as_view(), name='hardware-telemetry'),
    path('hardware/telemetry/', TelemetryIngestView.as_view(), name='hardware-telemetry'),
    
    # The Human API (Uses JWT)
    path('fleet/devices/', DeviceListView.as_view(), name='device-list'),
    path('fleet/devices/<uuid:device_id>/toggle/', DeviceToggleView.as_view(), name='device-toggle'),
    path('hardware/<uuid:device_id>/status/', DeviceStatusView.as_view(), name='device-status'),
    path('devices/<uuid:device_id>/generate-firmware/', FirmwareGeneratorView.as_view(), name='generate-firmware'),
]