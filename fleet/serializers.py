from rest_framework import serializers
from .models import Device, Organization

class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        # This exact list matches the mock JSON you gave Taran
        fields = ['id', 'org', 'name', 'device_type', 'is_online', 'last_ping', 'config']