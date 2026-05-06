import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import secrets 

class Organization(models.Model):
    TIER_CHOICES = [('FREE', 'Free Tier'), ('PRO', 'Pro Tier')]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=200)
    tier = models.CharField(max_length=10, choices=TIER_CHOICES, default='FREE')
    api_key = models.CharField(max_length=64, unique=True, blank=True) # 👈 Make sure blank=True is here
    created_at = models.DateTimeField(auto_now_add=True)

    #  Auto-generate API Key before saving
    def save(self, *args, **kwargs):
        if not self.api_key:
            # Generates a highly secure 64-character random string
            self.api_key = f"nx_live_{secrets.token_hex(24)}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

class Membership(models.Model):
    ROLE_CHOICES = [
        ('OWNER', 'Owner'),
        ('ENGINEER', 'Engineer'),
        ('VIEWER', 'Dashboard Viewer'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='VIEWER')
    
    class Meta:
        # A user can only have one specific role per organization
        unique_together = ('user', 'organization') 

    def __str__(self):
        return f"{self.user.username} - {self.role} at {self.organization.name}"

class Device(models.Model):
    DEVICE_TYPES = [('ESP32', 'ESP32 Node'), ('RPI', 'Raspberry Pi Gateway')]
    
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    org = models.ForeignKey(Organization, related_name='devices', on_delete=models.CASCADE)
    name = models.CharField(max_length=100)
    device_type = models.CharField(max_length=10, choices=DEVICE_TYPES)
    is_online = models.BooleanField(default=False)
    last_ping = models.DateTimeField(auto_now=True)
    
    # Store dynamic AI rules or pin configurations here
    config= models.JSONField(default=dict, blank=True) 

    blueprint = models.JSONField(
        blank=True, 
        null=True, 
        help_text="The master JSON architecture map from the React Flow canvas"
    )
    def __str__(self):
        return f"{self.name} ({self.device_type})"


class TelemetryLog(models.Model):
    """
    The "Memory" of the system: Stores all sensor readings from connected devices.
    Enables historical analysis, charting, and report generation.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(Device, related_name='telemetry_logs', on_delete=models.CASCADE)
    limb_id = models.CharField(max_length=100, help_text="Sensor/Actuator identifier from the blueprint")
    value = models.FloatField(help_text="The numeric reading (temp, humidity, speed, etc.)")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)  # Index for fast queries
    
    class Meta:
        # Most recent logs first
        ordering = ['-timestamp']
        # For faster queries on device + time range
        indexes = [
            models.Index(fields=['device', '-timestamp']),
            models.Index(fields=['limb_id', '-timestamp']),
        ]

    def __str__(self):
        return f"{self.device.name} - {self.limb_id}: {self.value} @ {self.timestamp}"


class CommandHistory(models.Model):
    """
    The "Command Log": Tracks all control commands sent to limbs.
    Enables debugging, auditing, and understanding device behavior patterns.
    """
    COMMAND_TYPES = [
        ('SWITCH', 'Digital Switch (On/Off)'),
        ('SPEED', 'Motor Speed (0-255 PWM)'),
        ('COLOR', 'RGB Color Control'),
        ('BRIGHTNESS', 'Dimmer/Brightness'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(Device, related_name='command_history', on_delete=models.CASCADE)
    limb_id = models.CharField(max_length=100, help_text="Target limb/actuator ID")
    command_type = models.CharField(max_length=20, choices=COMMAND_TYPES)
    value = models.CharField(max_length=200, help_text="Command value (0/1 for switch, 0-255 for PWM, RGB hex, etc.)")
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)
    issued_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['device', '-timestamp']),
            models.Index(fields=['limb_id', '-timestamp']),
        ]

    def __str__(self):
        return f"{self.device.name} - {self.limb_id}: {self.command_type}={self.value} @ {self.timestamp}"
    
