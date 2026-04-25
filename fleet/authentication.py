from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from .models import Organization

class HardwareAPIKeyAuthentication(BaseAuthentication):
    """
    Custom authentication for ESP32s and Raspberry Pis.
    It looks for the 'X-Api-Key' header in the HTTP request.
    """
    def authenticate(self, request):
        # 1. Look for the key in the headers
        api_key = request.headers.get('X-Api-Key')
        
        if not api_key:
            return None # Skip this auth method if no key is provided (might be a human logging in)
            
        try:
            # 2. Find the Organization that owns this key
            organization = Organization.objects.get(api_key=api_key)
            
            # 3. Return a tuple of (user, auth). 
            # Since hardware isn't a user, we pass None for user, and the org as auth context.
            return (None, organization)
            
        except Organization.DoesNotExist:
            raise AuthenticationFailed('Invalid Hardware API Key')
