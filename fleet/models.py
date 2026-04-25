import uuid
from django.db import models
from django.contrib.auth.models import User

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
    config = models.JSONField(default=dict, blank=True) 


    def __str__(self):
        return f"{self.name} ({self.device_type})"
    
 