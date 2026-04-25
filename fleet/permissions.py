from rest_framework import permissions
from .models import Membership



class IsEngineerOrOwner(permissions.BasePermission):
    """
    Custom permission to only allow Owners and Engineers to edit devices.
    """
    def has_permission(self, request, view):
        # Find the user's role in the organization they are trying to access
        org_id = request.headers.get('X-Organization-ID')
        try:
            membership = Membership.objects.get(user=request.user, organization_id=org_id)
            return membership.role in ['OWNER', 'ENGINEER']
        except Membership.DoesNotExist:
            return False