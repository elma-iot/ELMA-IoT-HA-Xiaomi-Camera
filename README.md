<img src="custom_components/elma_xiaomi_camera/brand/icon.png" width="88" alt="ELMA-IoT">

# ELMA-IoT Xiaomi Camera

View supported Xiaomi Home cameras in Home Assistant using a directly authorized owner account. Each camera has a native camera entity, connection status, response time and a reconnect button. Available settings depend on the camera model.

**Beta · 0.1.0b3** · [Download the installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.1.0b3/elma_xiaomi_camera-0.1.0b3.zip) · [Release notes](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/tag/v0.1.0b3) · [Privacy and security](SECURITY.md)

Streaming requires a Xiaomi cloud grant. Home Assistant receives encrypted video directly from the camera over your LAN. No separate streaming service, developer account or vendor application binary is required. This is an independent community integration. Xiaomi can change or withdraw access to the consumer service.

## Compatibility

Tested with Home Assistant Core 2026.12.2 on a Raspberry Pi 5 and the Singapore service. Other regions and firmware versions may behave differently. Match the exact model identifier in Xiaomi Home.

| Camera | Model | Tested firmware | Verified video profiles |
| --- | --- | --- | --- |
| Xiaomi Outdoor Camera CW700S | `isa.camera.700sa` | `5.3.1_0081` | 1280 × 720 and 2560 × 1440 |
| Mi 360 Home Security Camera 2K | `chuangmi.camera.029a02` | `4.3.7_0428` | 640 × 360 and 2304 × 1296 |
| Xiaomi Smart Camera C300 | `xiaomi.camera.c01a01` | `5.1.6_1083` | 2304 × 1296 |

Use the Xiaomi account that **owns** the cameras. Shared devices are excluded. Connect Home Assistant and the cameras to the same trusted IPv4 LAN. Check that your network permits direct communication between them. New connections and reconnects require Internet access to Xiaomi.

## Install with HACS

1. In HACS, open the menu in the upper right and select **Custom repositories**.
2. Paste `https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera` and select **Integration** as the type. Choose **Add**.
3. Find **ELMA-IoT Xiaomi Camera** in HACS and select **Download**. If the Beta release is hidden, enable pre-release versions or choose the `main` branch.
4. Restart Home Assistant Core when it is safe to interrupt your automations. Refresh the browser.

This is a [HACS custom repository](https://www.hacs.xyz/docs/faq/custom_repositories/). Adding it to HACS does not sign you in to Xiaomi.

### Manual installation

Back up your Home Assistant configuration first. Extract the [installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.1.0b3/elma_xiaomi_camera-0.1.0b3.zip) to a temporary directory. Copy only its `custom_components/elma_xiaomi_camera` folder into your Home Assistant configuration directory under `custom_components`. Verify that `/config/custom_components/elma_xiaomi_camera/manifest.json` exists. Keep a copy of any older version outside the component directory. Restart Core when safe.

## Connect cameras

1. Go to **Settings → Devices & services → Add integration** and choose **ELMA-IoT Xiaomi Camera**.
2. Choose **Scan a Xiaomi QR code**. Select the region where your cameras appear in Xiaomi Home. The default is Singapore.
3. Scan the QR code with your phone's normal camera. Use the browser account that matches the Xiaomi Home owner. Check the Xiaomi Account page and approve only the expected sign-in. This can grant access across your Xiaomi account. Keep the QR code private. Return to Home Assistant and select **Submit**.
4. Select supported online cameras. You can also enter comma-separated private IPv4 addresses. A manual address still needs an owner match and a local device identity check. Up to 32 cameras can be enrolled per account.
5. Enable **Add newly verified cameras on future reloads** if you want eligible new devices to appear automatically. Reload the entry after adding cameras in Xiaomi Home. Use **Reconfigure** for intentionally excluded cameras or address changes.

**LAN diagnostics only** creates connection sensors without video. **Use a prepared local sign-in** is an advanced setup method for an existing local session. A fresh installation only needs the QR flow.

## Add live video to a dashboard

In the dashboard editor, add a **Picture entity** card, select your camera and choose **Live** for the camera view. For YAML, replace both example IDs with the actual camera entity ID from your device page.

```yaml
type: picture-entity
entity: camera.example
camera_image: camera.example
camera_view: live
show_name: true
show_state: false
aspect_ratio: "16:9"
```

Cameras start on demand. Multiple viewers share the same source. Automatic discovery adds devices and entities and leaves your dashboards unchanged. Start with one or two visible feeds and check CPU and network usage before displaying more.

## Lovelace camera controls

[CW700S YAML](#cw700s-live-view-and-controls) · [Mi 360 2K and C300 YAML](#mi-360-2k-and-c300-live-view-and-controls)

Use **Edit dashboard → Add card → Manual** and paste one complete YAML block below. Each example uses built-in Home Assistant cards. No extra frontend plugins are required.

1. Open **Settings → Devices & services → ELMA-IoT Xiaomi Camera** and check the entity IDs on your camera's device page.
2. Replace the example prefix (`camera_1` or `camera_3`) throughout the block. Check individual IDs if you renamed an entity or use a different language. Remove any row or tile missing from your device.
3. Keep `entity` and `camera_image` on the **same ELMA camera**. The first opens the popup and the second supplies the card image. If a popup stalls at *Connecting*, check that neither field still points to another integration's *Camera Control* entity.

| Feature | Available in this Beta |
| --- | --- |
| Pan, tilt and zoom (PTZ) | CW700S supports automatic cruise. All three models offer motion tracking. Manual direction buttons, zoom and preset selection are unavailable. |
| Alarm | The motion alert interval controls the delay between alerts. There is no siren or alarm trigger. |
| Detection | Configure motion detection and sensitivity. CW700S also exposes human and movement detection. The switches show whether detection is enabled. They do not report a current event. |
| Two-way communication | Microphone talkback is unavailable. For **listen-only** audio, enable audio in the integration's HLS options on a compatible client. MJPEG is silent. |

**Before using the controls**, check which camera you selected. Tracking and cruise can move it. Power, recording and privacy changes can affect coverage. The tiles for these settings open the details dialog first. The other settings in the lists can be changed directly. Reconnecting or changing stream quality affects all viewers of that camera.

These examples were checked against the registered entities and rendered in Home Assistant. Testing covered reading camera settings. Physical setting changes remain unverified.

### CW700S live view and controls

This example uses `camera_1`. Tap the image for a larger live view. Tap a tracking, cruise or coverage tile to review its setting before changing it.

```yaml
type: vertical-stack
cards:
  - type: picture-entity
    entity: camera.camera_1
    camera_image: camera.camera_1
    camera_view: live
    aspect_ratio: "16:9"
    show_name: true
    show_state: false
    tap_action: {action: more-info}

  - type: entities
    title: Stream
    show_header_toggle: false
    entities:
      - entity: binary_sensor.camera_1_lan_connectivity
        name: LAN connection
      - entity: sensor.camera_1_lan_response_time
        name: LAN response time
      - entity: button.camera_1_reconnect_stream
        name: Reconnect stream
      - entity: select.camera_1_stream_quality
        name: Stream quality

  - type: entities
    title: Detection and alerts
    show_header_toggle: false
    entities:
      - entity: switch.camera_1_motion_detection
        name: Motion detection
      - entity: switch.camera_1_human_detection
        name: Human detection
      - entity: switch.camera_1_movement_detection
        name: Movement detection
      - entity: select.camera_1_detection_sensitivity
        name: Sensitivity
      - entity: number.camera_1_motion_alert_interval
        name: Motion alert interval

  - type: entities
    title: Lighting and picture
    show_header_toggle: false
    entities:
      - entity: select.camera_1_night_vision
        name: Night vision
      - entity: switch.camera_1_spotlight
        name: Spotlight
      - entity: number.camera_1_spotlight_brightness
        name: Spotlight brightness
      - entity: switch.camera_1_ai_frame
        name: AI frame
      - entity: switch.camera_1_distortion_correction
        name: Distortion correction
      - entity: select.camera_1_image_rotation
        name: Image rotation
      - entity: switch.camera_1_time_watermark
        name: Time watermark
      - entity: switch.camera_1_status_indicator
        name: Status LED

  - type: grid
    columns: 2
    square: false
    cards:
      - type: tile
        entity: switch.camera_1_motion_tracking
        name: Motion tracking
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: switch.camera_1_human_tracking
        name: Human tracking
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: switch.camera_1_pan_and_tilt_cruise
        name: Pan and tilt cruise
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: select.camera_1_cruise_mode
        name: Cruise mode
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: number.camera_1_cruise_interval
        name: Cruise interval
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: switch.camera_1_privacy_area_masking
        name: Privacy masking
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: select.camera_1_recording_mode
        name: Recording mode
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: switch.camera_1_camera_enabled
        name: Camera power
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
```

### Mi 360 2K and C300 live view and controls

This example uses `camera_3`. It works for both indoor models. On a **Mi 360 2K**, uncomment the two stream quality lines if your device exposes the selector. Leave them commented for the **C300**, which has one verified profile.

```yaml
type: vertical-stack
cards:
  - type: picture-entity
    entity: camera.camera_3
    camera_image: camera.camera_3
    camera_view: live
    aspect_ratio: "16:9"
    show_name: true
    show_state: false
    tap_action: {action: more-info}

  - type: entities
    title: Stream
    show_header_toggle: false
    entities:
      - entity: binary_sensor.camera_3_lan_connectivity
        name: LAN connection
      - entity: sensor.camera_3_lan_response_time
        name: LAN response time
      - entity: button.camera_3_reconnect_stream
        name: Reconnect stream
      # - entity: select.camera_3_stream_quality
      #   name: Stream quality

  - type: entities
    title: Detection and alerts
    show_header_toggle: false
    entities:
      - entity: switch.camera_3_motion_detection
        name: Motion detection
      - entity: select.camera_3_detection_sensitivity
        name: Sensitivity
      - entity: number.camera_3_motion_alert_interval
        name: Motion alert interval

  - type: entities
    title: Picture
    show_header_toggle: false
    entities:
      - entity: select.camera_3_night_vision
        name: Night vision
      - entity: switch.camera_3_wide_dynamic_range
        name: Wide dynamic range
      - entity: switch.camera_3_low_light_color
        name: Low-light color
      - entity: select.camera_3_image_rotation
        name: Image rotation
      - entity: switch.camera_3_time_watermark
        name: Time watermark
      - entity: switch.camera_3_status_indicator
        name: Status LED

  - type: grid
    columns: 2
    square: false
    cards:
      - type: tile
        entity: switch.camera_3_motion_tracking
        name: Motion tracking
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: switch.camera_3_camera_enabled
        name: Camera power
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
      - type: tile
        entity: select.camera_3_recording_mode
        name: Recording mode
        tap_action: {action: more-info}
        icon_tap_action: {action: more-info}
```

## Viewing and controls

- The default is silent MJPEG with a target of eight frames per second and a 720p output limit. Chrome and Edge displayed live images in testing. The camera's input profile can be higher than this preview.
- Select **Configure** on the integration entry for discovery, preview rate, default CW700S quality and playback preferences. Optional HEVC/HLS and local H.264 conversion use the Linux Core media stack. Audio is opt-in for HLS. Verify client compatibility before relying on these modes.
- The stream quality selector appears on models with multiple verified profiles. Reconnect renews this camera's viewing session for all viewers. Saving entry options can interrupt current streams.
- Settings appear after successful property reads. They can include night vision, motion detection, human detection, tracking and spotlight controls. These show settings, not motion events. Changing power, tracking, privacy, recording or cruise settings can interrupt coverage or move the camera.
- Only the primary CW700S feed is verified. Independent lens selection, directional PTZ, optical zoom commands, presets, two-way audio and recording playback are unavailable. Intermittent video gaps can occur on weak links.

## Troubleshooting and removal

If no cameras appear, compare the Xiaomi account ID privately in the phone browser and Xiaomi Home and check the configured region. Use the browser QR sign-in instead of the app's device-pairing scanner. If a stream stops, check LAN reachability, then use the device's **Reconnect** button. Renew an expired account session with the original owner and region through Home Assistant.

To uninstall, remove the integration entry in Home Assistant, then remove the download in HACS or remove only the component directory for manual installations. Restart when safe. Remove any cards you created and review the Xiaomi account's authorized sessions. See [security guidance](SECURITY.md) before filing an issue.

## Acknowledgements

The integration uses Home Assistant's native camera and streaming interfaces. Xiaomi's [MIoT specifications](https://miot-spec.org/) and the [go2rtc Xiaomi protocol notes and model reports](https://github.com/AlexxIT/go2rtc/tree/master/pkg/xiaomi) informed interoperability testing. The implementation is Python and does not bundle or run go2rtc. Product names belong to their respective owners.
