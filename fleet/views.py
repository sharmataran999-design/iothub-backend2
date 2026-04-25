from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .authentication import HardwareAPIKeyAuthentication
from .models import Device, Organization
from django.utils import timezone
import os
from django.conf import settings
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from rest_framework.permissions import IsAuthenticated
from .serializers import DeviceSerializer
from .models import Membership
from django.db import models


class DeviceListView(APIView):
    # This view requires a Human JWT Token!
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # 1. Find which Organization this user belongs to
        user_membership = Membership.objects.filter(user=request.user).first()
        
        if not user_membership:
            return Response({"error": "No organization found"}, status=status.HTTP_403_FORBIDDEN)
            
        # 2. Fetch only the devices for their organization
        devices = Device.objects.filter(org=user_membership.organization)
        
        # 3. Translate to JSON and return
        serializer = DeviceSerializer(devices, many=True)
        return Response(serializer.data)
    
    def post(self, request):
        # 1. Figure out which organization this user belongs to
        user_membership = Membership.objects.filter(user=request.user).first()
        if not user_membership:
            return Response({"error": "User does not belong to an organization"}, status=status.HTTP_400_BAD_REQUEST)

        # 2. Grab the data Taran sent from the React Modal
        org = user_membership.organization
        name = request.data.get('name', 'New IoT Node')
        device_type = request.data.get('device_type', 'ESP32')

        # 3. Create the new device in the database!
        new_device = Device.objects.create(
            org=org,
            name=name,
            device_type=device_type,
            config={"pin_state": False} # Give it a default sticky note
        )

        # 4. Return the new UUID back to React so Taran can immediately trigger the Firmware Download
        return Response({
            "id": str(new_device.id),
            "name": new_device.name,
            "device_type": new_device.device_type
        }, status=status.HTTP_201_CREATED)


class DeviceToggleView(APIView):
    # (Assuming you already have JWT Auth set up here)
    def post(self, request, device_id):
        # 1. Taran sends true or false
        new_state = request.data.get('state') 
        
        try:
            device = Device.objects.get(id=device_id)
            
            # 2. Update the database sticky note
            device.config['pin_state'] = new_state
            device.save()
            
            # --- THE MAGIC TUNNEL TRIGGER ---
            # 3. Shoot the command down the WebSocket tunnel to the ESP32!
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f'device_{device_id}', # The exact room we created in consumers.py
                {
                    'type': 'send_command', # This triggers the send_command function in consumers.py
                    'command': new_state    # The data we are sending
                }
            )
            # --------------------------------
            
            return Response({"status": "success"})
        except Device.DoesNotExist:
            return Response({"error": "Device not found"}, status=404)

class TelemetryIngestView(APIView):
    # Tell DRF to use our new Hardware Guard for this specific view
    authentication_classes = [HardwareAPIKeyAuthentication]

    def post(self, request):
        # The organization is passed to us by the authentication class
        organization = request.auth 
        
        device_id = request.data.get('device_id')
        payload = request.data.get('payload') # e.g., {"temperature": 24, "humidity": 60}

        try:
            # Make sure the device actually belongs to the Organization sending the API key!
            device = Device.objects.get(id=device_id, org=organization)
            
            # Update the device's last seen status
            device.is_online = True
            device.save()

            # TODO: Later, we will dump this 'payload' into MongoDB or Supabase JSONB!
            print(f"Data received from {device.name}: {payload}")

            return Response({"status": "success", "message": "Telemetry logged"}, status=status.HTTP_200_OK)

        except Device.DoesNotExist:
            return Response({"error": "Device not found or unauthorized"}, status=status.HTTP_403_FORBIDDEN)


from rest_framework.views import APIView
from rest_framework.response import Response
from django.http import HttpResponse

class CompileFirmwareView(APIView):
    # Require JWT Authentication!
    
    def post(self, request, workspace_id):
        # 1. Grab the JSON payload sent by Taran's React Flow canvas
        nodes = request.data.get('nodes', [])
        edges = request.data.get('edges', []) # The wires connecting the nodes
        
        pin_setup = ""
        pin_modes = ""
        
        # 2. The Logic Engine: Read the nodes and translate to C++
        for edge in edges:
            # Example: If wire goes from ESP32(Pin 4) to a Relay
            if edge['sourceHandle'] == 'pin_4' and edge['targetType'] == 'relay':
                pin_setup += "const int RELAY_PIN = 4;\n"
                pin_modes += "pinMode(RELAY_PIN, OUTPUT);\n"

        # 3. Inject into the base template
        # (In reality, you'd use Django's render_to_string, but here is the concept)
        template = open('esp32_base.ino').read()
        compiled_code = template.replace('{{ PIN_SETUP }}', pin_setup)
        compiled_code = compiled_code.replace('{{ PIN_MODES }}', pin_modes)
        
        # 4. Return it as a downloadable file!
        response = HttpResponse(compiled_code, content_type='text/plain')
        response['Content-Disposition'] = 'attachment; filename="nexus_firmware.ino"'
        return response       



class DeviceStatusView(APIView):
    # No JWT needed for the hardware
    def get(self, request, device_id):
        try:
            device = Device.objects.get(id=device_id)
            
            # --- THE FIX: THE RECEPTIONIST WRITES DOWN THE TIME ---
            device.last_ping = timezone.now()
            device.is_online = True
            device.save(update_fields=['last_ping', 'is_online']) 
            # ------------------------------------------------------

            # Grab the current state from the config JSON
            current_state = device.config.get('pin_state', False)
            return Response({"pin_state": current_state})
            
        except Device.DoesNotExist:
            return Response({"error": "Device not found"}, status=status.HTTP_404_NOT_FOUND)


class FirmwareGeneratorView(APIView):
    # Require them to be logged in to generate code
    permission_classes = [IsAuthenticated]

    def post(self, request, device_id):
        # 1. Grab the form data Taran sends from React
        wifi_ssid = request.data.get('ssid', 'MyWiFi')
        wifi_password = request.data.get('password', 'secret')
        server_ip = request.data.get('server_ip', '127.0.0.1')

        # 2. Open our base C++ template
        template_path = os.path.join(settings.BASE_DIR, 'fleet', 'templates', 'esp32_base.ino')
        with open(template_path, 'r') as file:
            c_code = file.read()

        # 3. Inject the specific user data (The Factory Engine!)
        c_code = c_code.replace('{{ WIFI_SSID }}', wifi_ssid)
        c_code = c_code.replace('{{ WIFI_PASSWORD }}', wifi_password)
        c_code = c_code.replace('{{ SERVER_IP }}', server_ip)
        c_code = c_code.replace('{{ DEVICE_ID }}', str(device_id))

        # 4. Package it as a downloadable file!
        response = HttpResponse(c_code, content_type='text/plain')
        # Name the file so it looks super professional when it downloads
        response['Content-Disposition'] = f'attachment; filename="nexus_device_{str(device_id)[:8]}.ino"'
        
        return response
    
class WorkspaceSettings(models.Model):
    org = models.OneToOneField(Organization, on_delete=models.CASCADE)
    supabase_url = models.URLField(blank=True, null=True)
    supabase_anon_key = models.CharField(max_length=500, blank=True, null=True)
    ai_provider = models.CharField(max_length=50, choices=[('gemini', 'Gemini'), ('openai', 'OpenAI')], default='gemini')
    ai_api_key = models.CharField(max_length=200, blank=True, null=True)
    
    def __str__(self):
        return f"Settings for {self.org.name}"
