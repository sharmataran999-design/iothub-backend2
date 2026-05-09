from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .authentication import HardwareAPIKeyAuthentication
from .models import Device, Organization
from django.utils import timezone
import os
from django.conf import settings
from django.http import HttpResponse
import socket
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated, AllowAny
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from rest_framework.permissions import IsAuthenticated
from .serializers import DeviceSerializer
from .models import Membership
from django.db import models
from django.utils import timezone
from datetime import timedelta
from .models import Device, TelemetryLog, CommandHistory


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


class DeviceDetailView(APIView):
    # Handle GET, DELETE for individual devices
    permission_classes = [IsAuthenticated]

    def get(self, request, device_id):
        # 1. Verify user's organization
        user_membership = Membership.objects.filter(user=request.user).first()
        if not user_membership:
            return Response({"error": "No organization found"}, status=status.HTTP_403_FORBIDDEN)

        try:
            # 2. Ensure device belongs to their org
            device = Device.objects.get(id=device_id, org=user_membership.organization)
            serializer = DeviceSerializer(device)
            return Response(serializer.data)
        except Device.DoesNotExist:
            return Response({"error": "Device not found"}, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, device_id):
        # 1. Verify user's organization
        user_membership = Membership.objects.filter(user=request.user).first()
        if not user_membership:
            return Response({"error": "No organization found"}, status=status.HTTP_403_FORBIDDEN)

        try:
            # 2. Ensure device belongs to their org before deleting
            device = Device.objects.get(id=device_id, org=user_membership.organization)
            device_name = device.name
            device.delete()
            
            return Response({
                "status": "success",
                "message": f"Device '{device_name}' deleted successfully"
            }, status=status.HTTP_200_OK)
        except Device.DoesNotExist:
            return Response({"error": "Device not found"}, status=status.HTTP_404_NOT_FOUND)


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


class DeviceCommandView(APIView):
    """
    The "Nervous System": Unified Command Logic
    Handles any limb-specific action: Speed, Color, State, Brightness, etc.
    
    Request body:
    {
        "limb_id": "motor_01",
        "command_type": "SPEED",  // or "SWITCH", "COLOR", "BRIGHTNESS"
        "value": 128,  // 0-255 for PWM, 0-1 for digital, RGB hex for color
    }
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, device_id):
        try:
            # 1. Verify ownership
            user_membership = Membership.objects.filter(user=request.user).first()
            if not user_membership:
                return Response({"error": "No organization found"}, status=status.HTTP_403_FORBIDDEN)

            device = Device.objects.get(id=device_id, org=user_membership.organization)

            # 2. Extract command parameters
            limb_id = request.data.get('limb_id')
            command_type = request.data.get('command_type')  # SWITCH, SPEED, COLOR, BRIGHTNESS
            value = request.data.get('value')

            if not limb_id or not command_type or value is None:
                return Response(
                    {"error": "Missing required fields: limb_id, command_type, value"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # 3. Validate command type
            valid_types = ['SWITCH', 'SPEED', 'COLOR', 'BRIGHTNESS']
            if command_type not in valid_types:
                return Response(
                    {"error": f"Invalid command_type. Must be one of: {', '.join(valid_types)}"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # 4. Validate value ranges based on command type
            if command_type == 'SWITCH' and value not in [0, 1, True, False]:
                return Response(
                    {"error": "SWITCH command value must be 0 or 1 (boolean)"},
                    status=status.HTTP_400_BAD_REQUEST
                )
            elif command_type in ['SPEED', 'BRIGHTNESS'] and not (0 <= int(value) <= 255):
                return Response(
                    {"error": f"{command_type} value must be 0-255 (PWM)"},
                    status=status.HTTP_400_BAD_REQUEST
                )

            # 5. Log the command in CommandHistory
            from .models import CommandHistory
            CommandHistory.objects.create(
                device=device,
                limb_id=limb_id,
                command_type=command_type,
                value=str(value),
                issued_by=request.user
            )

            # 6. Build the command payload for the ESP32
            command_payload = {
                'limb_id': limb_id,
                'type': command_type,
                'value': value
            }

            # 7. Broadcast via WebSocket to the connected ESP32
            channel_layer = get_channel_layer()
            async_to_sync(channel_layer.group_send)(
                f'device_{device_id}',
                {
                    'type': 'send_limb_command',  # New WebSocket handler
                    'limb_command': command_payload
                }
            )

            # 8. Return success
            return Response({
                "status": "success",
                "message": f"Command sent to {limb_id}",
                "limb_id": limb_id,
                "command_type": command_type,
                "value": value
            }, status=status.HTTP_200_OK)

        except Device.DoesNotExist:
            return Response({"error": "Device not found or unauthorized"}, status=status.HTTP_404_NOT_FOUND)
        except Exception as e:
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from .models import Device, Membership

class BlueprintSaveView(APIView):
    # Only logged-in students can save blueprints
    permission_classes = [IsAuthenticated]

    def post(self, request, device_id):
        # 1. Verify the user belongs to an organization
        user_membership = Membership.objects.filter(user=request.user).first()
        if not user_membership:
            return Response({"error": "No organization found"}, status=status.HTTP_403_FORBIDDEN)

        # 2. Grab the JSON payload sent by Taran's React Flow
        blueprint_data = request.data
        
        # 3. Guardrail: Ensure Taran is sending the correct version
        if blueprint_data.get('blueprint_version') != "1.0":
            return Response(
                {"error": "Unsupported blueprint version. Expected v1.0"}, 
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            # 4. Find the specific device and ensure it belongs to their Org
            device = Device.objects.get(id=device_id, org=user_membership.organization)
            
            # 5. Lock the blueprint into the database!
            device.blueprint = blueprint_data
            device.save()
            
            return Response({
                "status": "success", 
                "message": "Architecture blueprint securely locked in!"
            }, status=status.HTTP_200_OK)

        except Device.DoesNotExist:
            return Response({"error": "Device not found or unauthorized"}, status=status.HTTP_404_NOT_FOUND)
class TelemetryIngestView(APIView):
    """
    The "Memory": Telemetry Ingestion & Storage
    Receives sensor data from connected ESP32s and stores it in TelemetryLog.
    
    Request body:
    {
        "device_id": "uuid-here",
        "payload": [
            {"limb_id": "temp_01", "value": 24.5},
            {"limb_id": "humidity_01", "value": 60},
            {"limb_id": "motor_speed", "value": 128}
        ]
    }
    """
    authentication_classes = [HardwareAPIKeyAuthentication]

    def post(self, request):
        # The organization is passed to us by the authentication class
        organization = request.auth 
        
        device_id = request.data.get('device_id')
        payload = request.data.get('payload', [])  # Array of {limb_id, value} objects

        try:
            # Make sure the device actually belongs to the Organization sending the API key!
            device = Device.objects.get(id=device_id, org=organization)
            
            # Update the device's last seen status
            device.is_online = True
            device.last_ping = timezone.now()
            device.save(update_fields=['is_online', 'last_ping'])

            # 🧠 THE MEMORY: Save each telemetry reading to the database
            from .models import TelemetryLog
            
            logs_to_create = []
            for reading in payload:
                limb_id = reading.get('limb_id')
                value = reading.get('value')

                if limb_id and value is not None:
                    logs_to_create.append(TelemetryLog(
                        device=device,
                        limb_id=limb_id,
                        value=float(value)
                    ))

            saved_count = 0
            if logs_to_create:
                TelemetryLog.objects.bulk_create(logs_to_create)
                saved_count = len(logs_to_create)
                print(f"📊 Telemetry bulk saved: {saved_count} readings for {device.name}")
                
            # 🧹 STORAGE SAVER: Delete logs older than 2 hours to keep the Supabase DB tiny and fast
            from datetime import timedelta
            cleanup_threshold = timezone.now() - timedelta(hours=2)
            deleted_count, _ = TelemetryLog.objects.filter(device=device, timestamp__lt=cleanup_threshold).delete()
            if deleted_count > 0:
                print(f"🧹 Cleaned up {deleted_count} old logs for {device.name}")

            return Response({
                "status": "success",
                "message": f"Telemetry logged: {saved_count} readings saved",
                "readings_saved": saved_count
            }, status=status.HTTP_200_OK)

        except Device.DoesNotExist:
            return Response({"error": "Device not found or unauthorized"}, status=status.HTTP_403_FORBIDDEN)


class DeviceStatusView(APIView):
    # No JWT needed for the hardware
    permission_classes = [AllowAny]
    def get(self, request, device_id):
        try:
            device = Device.objects.get(id=device_id)
            
            # (Removed the last_ping update here so the React dashboard doesn't accidentally mark the device as online)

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
    




import socket
from django.conf import settings
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
        return local_ip
    except Exception:
        return "127.0.0.1"

class SuggestedServerView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, device_id):
        # If DEBUG is True, we are likely in your local college/home lab
        if settings.DEBUG:
            server_address = get_local_ip()
        else:
            # If on Render, use your production URL from .env or a default
            server_address = os.getenv('PRODUCTION_URL', 'api.nexusiot.com')

        return Response({
            "server_ip": server_address,
            "is_debug": settings.DEBUG
        })


class CompileFirmwareView(APIView):
    # Only logged-in students can compile code
    permission_classes = [IsAuthenticated]

    def post(self, request, device_id):
        try:
            # 1. Find the device
            device = Device.objects.get(id=device_id)
            
            # 2. Guardrail: Did they actually save a design first?
            blueprint = device.blueprint
            if not blueprint:
                return Response(
                    {"error": "No architecture blueprint found. Please save a design first."}, 
                    status=status.HTTP_400_BAD_REQUEST
                )

            # 3. Grab the ephemeral Wi-Fi credentials Taran sends from the modal
            # (We provide defaults here just in case, for local testing)
            wifi_ssid = request.data.get('wifi_ssid', 'YOUR_WIFI_NAME')
            wifi_password = request.data.get('wifi_password', 'YOUR_WIFI_PASSWORD')
            server_ip = request.data.get('server_ip', None)
            
            # 3a. AUTO-DETECT SERVER IP based on DEBUG setting
            if server_ip is None:
                if settings.DEBUG:
                    # Local development: detect the machine's local IP
                    server_ip = get_local_ip()
                    suggested_ip = server_ip
                else:
                    # Production: use a default production URL or environment variable
                    server_ip = os.getenv('PRODUCTION_SERVER_URL', 'api.nexusiot.com')
                    suggested_ip = server_ip
            else:
                suggested_ip = server_ip

            # 4. Extract the architecture
            brain = blueprint['architecture']['brain']
            limbs = blueprint['architecture']['limbs']
            nerves = blueprint['architecture']['nerves']

            # 5. THE PROMPT BUILDER: Translate JSON to English
            prompt = f"""
            You are an expert IoT C++ Developer. Write a complete, production-ready .ino file for an ESP32.
            
            HARDWARE SPECIFICATIONS:
            - Microcontroller: {brain['board_model']}
            - Unique Device ID: "{device.id}"
            
            NETWORK CREDENTIALS (Hardcode these for the student):
            - Wi-Fi SSID: "{wifi_ssid}"
            - Wi-Fi Password: "{wifi_password}"
            - WebSocket Server IP: "{server_ip}"
            
            PIN WIRING & COMPONENTS:
            """
            
            # Separate lists for telemetry sensors and actuators
            telemetry_limbs = []
            control_limbs = []
            
            # Loop through the wires (nerves) to tell the AI what is plugged in
            for nerve in nerves:
                # Find the matching component (limb) for this wire
                target_limb = next((limb for limb in limbs if limb['id'] == nerve['target_node']), None)
                if target_limb:
                    pin_num = nerve['source_pin']
                    hardware_name = target_limb['hardware_module']
                    display_name = target_limb['display_name']
                    category = target_limb['category']
                    signal_type = nerve['signal_type']
                    ui_element = target_limb.get('ui_element', 'generic')
                    
                    prompt += f"- Pin {pin_num}: Connect a {hardware_name} ({display_name}). "
                    prompt += f"It uses a {signal_type} signal. Role: {category}.\n            "
                    
                    # Categorize for smarter AI instructions
                    if category == 'sensor' or ui_element == 'graph':
                        telemetry_limbs.append({
                            'limb_id': target_limb['id'],
                            'pin': pin_num,
                            'name': display_name,
                            'type': hardware_name
                        })
                    else:
                        control_limbs.append({
                            'limb_id': target_limb['id'],
                            'pin': pin_num,
                            'name': display_name,
                            'type': hardware_name,
                            'ui_element': ui_element
                        })

            # Add smart instructions based on control types
            if control_limbs:
                prompt += "\n            CONTROL INSTRUCTIONS (Actuators):\n            "
                for ctrl in control_limbs:
                    if ctrl['ui_element'] == 'slider':
                        prompt += f"\n            - {ctrl['name']} (Pin {ctrl['pin']}): Use ledcSetup() and ledcWrite() for PWM control (0-255). Listen for commands with 'limb_id': '{ctrl['limb_id']}'."
                    elif ctrl['ui_element'] == 'toggle':
                        prompt += f"\n            - {ctrl['name']} (Pin {ctrl['pin']}): Use digitalWrite() for digital ON/OFF (0 or 1). Listen for commands with 'limb_id': '{ctrl['limb_id']}'."
                    elif ctrl['ui_element'] == 'color_picker':
                        prompt += f"\n            - {ctrl['name']} (Pin {ctrl['pin']}): Parse RGB hex color codes and use ledcWrite() for each color channel. Listen for commands with 'limb_id': '{ctrl['limb_id']}'."
                    else:
                        prompt += f"\n            - {ctrl['name']} (Pin {ctrl['pin']}): Generic actuator control. Listen for commands with 'limb_id': '{ctrl['limb_id']}'."

            # Add telemetry collection instructions
            if telemetry_limbs:
                prompt += "\n            TELEMETRY INSTRUCTIONS (Sensors):\n            "
                for telemetry in telemetry_limbs:
                    prompt += f"\n            - {telemetry['name']} (Pin {telemetry['pin']}): Read analog/digital values and include in the telemetry payload with 'limb_id': '{telemetry['limb_id']}'."

            prompt += """
            
            WEBSOCKET COMMAND FORMAT (Incoming):
            When you receive a WebSocket message, parse it as JSON:
            {
                "limb_id": "motor_01",
                "type": "SPEED",
                "value": 128
            }
            Then apply the appropriate action (PWM, digital, color, etc.).

            TELEMETRY PAYLOAD FORMAT (Outgoing):
            Every 30 seconds, send a JSON payload with all sensor readings:
            {
                "device_id": "{device.id}",
                "payload": [
                    {{"limb_id": "temp_01", "value": 24.5}},
                    {{"limb_id": "humidity_01", "value": 60}},
                    {{"limb_id": "pressure_01", "value": 1013}}
                ]
            }

            REQUIREMENTS:
            1. Connect to Wi-Fi on boot.
            2. Connect to the WebSocket server using the WebSocketsClient library.
            3. In the main loop(), read the telemetry sensors and send a JSON payload every 30 seconds.
            4. Listen for incoming WebSocket messages to control the actuators.
            5. Output ONLY the raw C++ code. Do not include markdown formatting, explanations, or introductory text. Just the code.
            """

            # FOR NOW: We are just returning the prompt to the frontend so you can verify it looks perfect.
            return Response({
                "status": "success",
                "generated_prompt": prompt,
                "suggested_ip": suggested_ip,
                "is_debug": settings.DEBUG
            }, status=status.HTTP_200_OK)

        except Device.DoesNotExist:
            return Response({"error": "Device not found"}, status=status.HTTP_404_NOT_FOUND)
        except KeyError as e:
            return Response({"error": f"Invalid blueprint format. Missing key: {str(e)}"}, status=status.HTTP_400_BAD_REQUEST)
        
class DeviceAnalyticsView(APIView):
    # Only authenticated users can view device analytics
    permission_classes = [IsAuthenticated]

    def get(self, request, device_id):
        try:
            device = Device.objects.get(id=device_id)
            
            # --- 1. LATEST READINGS (For the Top Gauges) ---
            latest_readings = {}
            # Efficiently grab the absolute newest value for each sensor in ONE query
            latest_logs = TelemetryLog.objects.filter(device=device).order_by('limb_id', '-timestamp').distinct('limb_id')
            
            for log in latest_logs:
                # Clean up the number for the UI (e.g. 24.5678 becomes 24.6, or 24.0 becomes 24)
                clean_value = round(log.value, 1)
                latest_readings[log.limb_id] = int(clean_value) if clean_value % 1 == 0 else clean_value

            # --- 2. COMMAND HISTORY (For the Audit Table) ---
            # Grab the last 15 commands issued to this device
            commands = CommandHistory.objects.filter(device=device).order_by('-timestamp')[:15]
            command_history = []
            for cmd in commands:
                command_history.append({
                    "id": str(cmd.id),
                    "timestamp": cmd.timestamp.strftime("%I:%M %p"), # e.g., 10:22 AM
                    "user": cmd.issued_by.username if cmd.issued_by else "System Auto",
                    "type": cmd.command_type,
                    "limb": cmd.limb_id,
                    "value": cmd.value
                })

            # --- 3. TELEMETRY HISTORY (For the Recharts Line Chart) ---
            # Fetch data from the last 1 hour
            time_threshold = timezone.now() - timedelta(hours=1)
            logs = TelemetryLog.objects.filter(device=device, timestamp__gte=time_threshold).order_by('timestamp')

            # Recharts needs data grouped by time: [{time: '10:00', temp_01: 22, humidity: 60}]
            history_dict = {}
            for log in logs:
                time_key = log.timestamp.strftime("%H:%M") # Group data by minute
                if time_key not in history_dict:
                    history_dict[time_key] = {"time": time_key}
                
                # Add the sensor reading to that specific minute's dictionary
                history_dict[time_key][log.limb_id] = round(log.value, 2)

            # Convert the dictionary to a clean list
            telemetry_history = list(history_dict.values())

            # --- SEND THE PAYLOAD ---
            return Response({
                "status": "success",
                "latestReadings": latest_readings,
                "commandHistory": command_history,
                "telemetryHistory": telemetry_history
            }, status=200)

        except Device.DoesNotExist:
            return Response({"error": "Device not found"}, status=404)        