from rest_framework import serializers
from .models import Device, Organization

class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        # ADDED 'blueprint' to the list so the frontend can read the JSON canvas
        fields = ['id', 'org', 'name', 'device_type', 'is_online', 'last_ping', 'config', 'blueprint']