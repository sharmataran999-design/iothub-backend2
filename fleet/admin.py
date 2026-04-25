from django.contrib import admin
from .models import Organization, Device, Membership

@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'get_owner', 'tier', 'created_at')

    def get_owner(self, obj):
        # This looks into the Membership table to find the owner
        owner_membership = obj.membership_set.filter(role='OWNER').first()
        return owner_membership.user.username if owner_membership else "No Owner"
    
    get_owner.short_description = 'Owner'

# Keep your other registrations
admin.site.register(Membership)
@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    # This will make the UUID show up in the list!
    list_display = ('id', 'name', 'org', 'device_type', 'is_online')