import json
from channels.generic.websocket import AsyncWebsocketConsumer
from asgiref.sync import sync_to_async

class DeviceConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        # Grab the device UUID from the WebSocket URL
        self.device_id = self.scope['url_route']['kwargs']['device_id']
        self.device_group_name = f'device_{self.device_id}'

        # Join a "room" specifically for this microchip
        await self.channel_layer.group_add(
            self.device_group_name,
            self.channel_name
        )
        await self.accept()
        print(f"🟢 DEVICE CONNECTED: {self.device_id}")

    async def disconnect(self, close_code):
        # Leave the room when the microchip loses power/wifi
        await self.channel_layer.group_discard(
            self.device_group_name,
            self.channel_name
        )
        print(f"🔴 DEVICE DISCONNECTED: {self.device_id}")

    async def receive(self, text_data):
        data = json.loads(text_data)
        
        # This is the fast lane. It listens for commands from your React website.
        # When a command arrives, it must update the Supabase database before broadcasting.
        if data.get('type') == 'limb_command':
            payload = data.get('payload', {})
            
            @sync_to_async
            def update_db():
                from .models import Device
                try:
                    device = Device.objects.get(id=self.device_id)
                    # Update the database
                    if payload.get('type') == 'SWITCH':
                        device.config['pin_state'] = bool(payload.get('value'))
                    else:
                        device.config['pin_state'] = True
                    device.save()
                except Device.DoesNotExist:
                    pass

            await update_db()
            
        elif data.get('type') == 'ping':
            @sync_to_async
            def update_ping():
                from .models import Device
                from django.utils import timezone
                try:
                    device = Device.objects.get(id=self.device_id)
                    device.is_online = True
                    device.last_ping = timezone.now()
                    device.save(update_fields=['is_online', 'last_ping'])
                except Device.DoesNotExist:
                    pass
            
            await update_ping()
            # We don't need to broadcast pings to the frontend necessarily, but we could.
            # Keeping it simple and just updating the DB so the device appears online.
            
            # Broadcast it to the Raspberry Pi / ESP32
            await self.channel_layer.group_send(
                self.device_group_name,
                {
                    'type': 'send_limb_command',
                    'limb_command': payload
                }
            )

    # This function is triggered by your Django Views when Taran clicks the button
    async def send_command(self, event):
        command = event['command']
        
        # Push the command down the tunnel to the physical ESP32
        await self.send(text_data=json.dumps({
            'command': command
        }))

    # The "Nervous System": Handle limb-specific commands
    async def send_limb_command(self, event):
        """
        Receives a structured limb command from DeviceCommandView.
        Routes it to the connected ESP32 via WebSocket.
        
        Command format:
        {
            "limb_id": "motor_01",
            "type": "SPEED",
            "value": 128
        }
        """
        limb_command = event['limb_command']
        
        # Broadcast the limb command to the ESP32
        await self.send(text_data=json.dumps({
            'type': 'limb_command',
            'payload': limb_command
        }))
        
        print(f"📤 Sent limb command to {self.device_id}: {limb_command}")
