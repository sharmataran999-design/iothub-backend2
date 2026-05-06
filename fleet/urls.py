from django.urls import path
from .views import DeviceAnalyticsView, TelemetryIngestView, DeviceListView, DeviceDetailView, DeviceToggleView, DeviceStatusView, FirmwareGeneratorView, BlueprintSaveView, CompileFirmwareView, SuggestedServerView, DeviceCommandView

urlpatterns = [
    # This maps to: /api/v1/fleet/hardware/telemetry/
    path('hardware/telemetry/', TelemetryIngestView.as_view(), name='hardware-telemetry'),
    
    # The Human API (Uses JWT)
    path('devices/', DeviceListView.as_view(), name='device-list'),
    path('devices/<uuid:device_id>/', DeviceDetailView.as_view(), name='device-detail'),
    path('devices/<uuid:device_id>/toggle/', DeviceToggleView.as_view(), name='device-toggle'),
    path('devices/<uuid:device_id>/command/', DeviceCommandView.as_view(), name='device-command'),
    path('hardware/<uuid:device_id>/status/', DeviceStatusView.as_view(), name='device-status'),
    path('devices/<uuid:device_id>/generate-firmware/', FirmwareGeneratorView.as_view(), name='generate-firmware'),
    path('devices/<uuid:device_id>/blueprint/', BlueprintSaveView.as_view(), name='device-blueprint'),
    path('devices/<uuid:device_id>/blueprint', BlueprintSaveView.as_view(), name='device-blueprint-no-slash'),
    path('devices/<uuid:device_id>/compile/', CompileFirmwareView.as_view(), name='device-compile'),
    path('devices/<uuid:device_id>/suggested-server/', SuggestedServerView.as_view(), name='suggested-server'),
    path('devices/<uuid:device_id>/analytics/', DeviceAnalyticsView.as_view(), name='device-analytics'),
]