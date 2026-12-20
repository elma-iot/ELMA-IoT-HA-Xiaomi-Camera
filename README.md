<img src="custom_components/elma_xiaomi_camera/brand/icon.png" width="88" alt="ELMA-IoT">

# ELMA-IoT Xiaomi Camera

View supported Xiaomi Home cameras in Home Assistant using a directly authorized owner account. Each camera has a native camera entity, connection status, response time and a reconnect button. Available settings depend on the camera model.

**Alpha · 0.2.0a1** · [Download the installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a1/elma_xiaomi_camera-0.2.0a1.zip) · [Release notes](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/tag/v0.2.0a1) · [Privacy and security](SECURITY.md)

[Update from Beta](#update-from-beta) · [PTZ, siren and talk examples](#experimental-controls) · [Optional dashboard files](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a1/elma_xiaomi_camera-dashboard-0.2.0a1.zip) · [Previous Beta](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/tag/v0.1.0b3)

Streaming requires a Xiaomi cloud grant. Home Assistant receives encrypted video directly from the camera over your LAN. No separate streaming service, developer account or vendor application binary is required. This is an independent community integration. Xiaomi can change or withdraw access to the consumer service.

## Compatibility

Video profiles were verified with the Beta on Home Assistant Core 2026.12.2, Raspberry Pi 5 and the Singapore service. The alpha adds controls tested separately in an isolated environment. Other regions and firmware versions may behave differently. Match the exact model identifier in Xiaomi Home.

| Camera | Model | Tested firmware | Verified video profiles |
| --- | --- | --- | --- |
| Xiaomi Outdoor Camera CW700S | `isa.camera.700sa` | `5.3.1_0081` | 1280 × 720 and 2560 × 1440 |
| Mi 360 Home Security Camera 2K | `chuangmi.camera.029a02` | `4.3.7_0428` | 640 × 360 and 2304 × 1296 |
| Xiaomi Smart Camera C300 | `xiaomi.camera.c01a01` | `5.1.6_1083` | 2304 × 1296 |

Use the Xiaomi account that **owns** the cameras. Shared devices are excluded. Connect Home Assistant and the cameras to the same trusted IPv4 LAN. Check that your network permits direct communication between them. New connections and reconnects require Internet access to Xiaomi.

## Install with HACS

1. In HACS, open the menu in the upper right and select **Custom repositories**.
2. Paste `https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera` and select **Integration** as the type. Choose **Add**.
3. Find **ELMA-IoT Xiaomi Camera** in HACS and select **Download**. Choose `v0.2.0a1` for the experimental controls. If HACS hides prereleases, see the update instructions below.
4. Restart Home Assistant Core when it is safe to interrupt your automations. Refresh the browser.

This is a [HACS custom repository](https://www.hacs.xyz/docs/faq/custom_repositories/). Adding it to HACS does not sign you in to Xiaomi.

### Update from Beta

1. Back up Home Assistant. Keep the existing integration entry and camera entities.
2. In HACS, open **ELMA-IoT Xiaomi Camera → ⋮ → Update information**. Select **Redownload → Need a different version?** and choose **v0.2.0a1**. If this is your first HACS download, select **Download**. If the tag is hidden, use the versioned manual ZIP below.
3. Restart Core when it is safe to interrupt automations. Check an existing live view before enabling new controls.
4. Open **Settings → Devices & services → ELMA-IoT Xiaomi Camera → Configure**. Select specific cameras for each feature. New controls start disabled, including on cameras added later. Saving the options reloads the integration and interrupts its current streams.

See [HACS version selection](https://www.hacs.xyz/docs/use/repositories/dashboard/#downloading-a-specific-version-of-a-repository). To roll back, remove the optional cards and their resource, restore the previous component version and restart Core when safe. Keep a backup in case you need to restore the configuration.

### Manual installation

Back up your Home Assistant configuration first. Extract the [installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a1/elma_xiaomi_camera-0.2.0a1.zip) to a temporary directory. Copy only its `custom_components/elma_xiaomi_camera` folder into your Home Assistant configuration directory under `custom_components`. Verify that `/config/custom_components/elma_xiaomi_camera/manifest.json` exists. Keep a copy of any older version outside the component directory. Restart Core when safe.

## Connect cameras

Skip this section if your existing integration is already set up.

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

Use **Edit dashboard → Add card → Manual** and paste one complete YAML block below. The only example that needs a custom frontend resource is [push-to-talk](#push-to-talk).

1. Open **Settings → Devices & services → ELMA-IoT Xiaomi Camera** and check the entity IDs on your camera's device page.
2. Replace the example prefix (`camera_1` or `camera_3`) throughout the block. Check individual IDs if you renamed an entity or use a different language. Remove any row or tile missing from your device.
3. Keep `entity` and `camera_image` on the **same ELMA camera**. The first opens the popup and the second supplies the card image. If a popup stalls at *Connecting*, check that neither field still points to another integration's *Camera Control* entity.

| Feature | CW700S | Mi 360 2K | C300 |
| --- | --- | --- | --- |
| Pan and tilt | Experimental | Experimental | Experimental |
| Zoom buttons and recall of existing positions | Experimental | Unavailable | Unavailable |
| Manual siren | Requires a successful status read | Unavailable | Unavailable |
| Hold to talk | Unavailable | Test tones heard over UDP | TCP output unconfirmed |
| Detection settings | Motion, human, movement and sensitivity | Motion and sensitivity | Motion and sensitivity |

See [experimental controls](#experimental-controls) for the new YAML. The built-in settings examples below also work with the previous Beta.

**Before using the controls**, check which camera you selected. Tracking and cruise can move it. Power, recording and privacy changes can affect coverage. The tiles for these settings open the details dialog first. The other settings in the lists can be changed directly. Reconnecting or changing stream quality affects all viewers of that camera.

The two settings examples below were checked against the registered Beta entities in Home Assistant. Testing covered reading camera settings. Detection switches show whether detection is enabled. They do not report current events.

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

## Experimental controls

Select cameras in **Configure** first. Copy one example at a time into **Add card → Manual**. Replace the example entity IDs with those on the same device page. The card and the popup should both point to the ELMA camera. Remove any controls your camera lacks.

### Pan, tilt and zoom

Open live video before pressing a direction. A tap requests one short step and an automatic stop. The **Stop** button targets this integration's current nudge. A connection failure can prevent the stop from reaching the device. Step size varies, so check the view after each tap. If horizontal movement is reversed, enable **Swap left and right** for that camera. The integration has no calibrated angles or learned travel limits.

Horizontal movement was observed on the CW700S and Mi 360 2K. The CW700S zoom levels are experimental. Tilt, zoom and C300 movement still need verification on hardware.

<details>
<summary>Mi 360 2K or C300 · live view and five movement buttons</summary>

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
  - type: grid
    columns: 5
    square: false
    cards:
      - type: button
        name: Left
        icon: mdi:arrow-left
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_3_pan_left}
        hold_action: {action: none}
      - type: button
        name: Up
        icon: mdi:arrow-up
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_3_tilt_up}
        hold_action: {action: none}
      - type: button
        name: Stop
        icon: mdi:stop-circle-outline
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_3_stop_nudge}
        hold_action: {action: none}
      - type: button
        name: Down
        icon: mdi:arrow-down
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_3_tilt_down}
        hold_action: {action: none}
      - type: button
        name: Right
        icon: mdi:arrow-right
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_3_pan_right}
        hold_action: {action: none}
```

</details>

<details>
<summary>CW700S · live view, movement, zoom, detection and lighting</summary>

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
  - type: grid
    columns: 3
    square: false
    cards:
      - type: button
        name: 1×
        icon: mdi:magnify
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_zoom_1x}
        hold_action: {action: none}
      - type: button
        name: Up
        icon: mdi:arrow-up
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_tilt_up}
        hold_action: {action: none}
      - type: button
        name: 3×
        icon: mdi:magnify
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_zoom_3x}
        hold_action: {action: none}
      - type: button
        name: Left
        icon: mdi:arrow-left
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_pan_left}
        hold_action: {action: none}
      - type: button
        name: Stop
        icon: mdi:stop-circle-outline
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_stop_nudge}
        hold_action: {action: none}
      - type: button
        name: Right
        icon: mdi:arrow-right
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_pan_right}
        hold_action: {action: none}
      - type: button
        name: 6×
        icon: mdi:magnify
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_zoom_6x}
        hold_action: {action: none}
      - type: button
        name: Down
        icon: mdi:arrow-down
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_tilt_down}
        hold_action: {action: none}
      - type: button
        name: 9×
        icon: mdi:magnify
        tap_action:
          action: perform-action
          perform_action: button.press
          target: {entity_id: button.camera_1_zoom_9x}
        hold_action: {action: none}
  - type: entities
    title: Detection and lighting
    show_header_toggle: false
    entities:
      - switch.camera_1_motion_detection
      - switch.camera_1_human_detection
      - switch.camera_1_movement_detection
      - select.camera_1_detection_sensitivity
      - number.camera_1_motion_alert_interval
      - select.camera_1_night_vision
      - switch.camera_1_spotlight
      - number.camera_1_spotlight_brightness
```

</details>

### Saved positions

CW700S only. Save a position in Xiaomi Home, enable saved positions in **Configure** and reload the integration. Use a button only if it appears on the device page. The integration rechecks the saved point before requesting a move. It never edits the saved list. Physical recall is unverified.

<details>
<summary>CW700S · confirm before recalling position 1</summary>

```yaml
type: button
name: Recall position 1
icon: mdi:map-marker
tap_action:
  action: perform-action
  perform_action: button.press
  target: {entity_id: button.camera_1_recall_position_1}
  confirmation:
    text: Move the camera to saved position 1?
hold_action: {action: none}
```

</details>

### Manual siren

CW700S only. The model and Boolean status checks must pass before the entity appears. **Physical activation and shutdown are unverified.** The example requires a hold and confirmation. The separate stop button targets an alarm started by this integration. The duration of 1–5 seconds is a software timer. Xiaomi cloud failures can delay or prevent a stop. Keep Xiaomi Home available for manual intervention. The confirmation applies only to this card. The motion alert interval is a separate setting.

<details>
<summary>CW700S · hold to request a three-second siren and tap to stop</summary>

```yaml
type: horizontal-stack
cards:
  - type: button
    name: Hold for siren
    icon: mdi:bullhorn
    tap_action: {action: none}
    hold_action:
      action: perform-action
      perform_action: siren.turn_on
      target: {entity_id: siren.camera_1_audible_alarm}
      data: {duration: 3}
      confirmation:
        text: Sound the camera siren? A connection failure can prevent it from stopping.
  - type: button
    name: Stop siren
    icon: mdi:bullhorn-outline
    tap_action:
      action: perform-action
      perform_action: siren.turn_off
      target: {entity_id: siren.camera_1_audible_alarm}
    hold_action: {action: none}
```

</details>

### Push-to-talk

The Mi 360 2K played synthetic test tones. C300 speaker output and live microphone speech still need verification. The default MJPEG preview is silent. For camera audio, use compatible HLS playback and enable audio separately. Full-duplex calling is unverified.

1. Enable talk for the selected camera in **Configure**. Download the [dashboard ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a1/elma_xiaomi_camera-dashboard-0.2.0a1.zip). HACS installs the integration separately.
2. Copy only `elma-push-to-talk.js` and `elma-voice-processor.js` together into `/config/www/elma/`. Register **only** `/local/elma/elma-push-to-talk.js` as a JavaScript module in dashboard resources. Reload the browser.
3. Open Home Assistant over **HTTPS** as an administrator. Wait for the selected camera to stream. Hold the button, grant microphone access if prompted, and wait for **Microphone live**. Release to mute. A press ends after 12 seconds at most.

<details>
<summary>Mi 360 2K or C300 · live view and hold-to-talk card</summary>

```yaml
type: vertical-stack
cards:
  - type: picture-entity
    entity: camera.camera_3
    camera_image: camera.camera_3
    camera_view: live
    show_state: false
    show_name: true
    aspect_ratio: "16:9"
  - type: custom:elma-push-to-talk
    entity: camera.camera_3
```

</details>

## Viewing and controls

- The default is silent MJPEG with a target of eight frames per second and a 720p output limit. Chrome and Edge displayed live images in testing. The camera's input profile can be higher than this preview.
- Select **Configure** on the integration entry for discovery, preview rate, default CW700S quality and playback preferences. Optional HEVC/HLS and local H.264 conversion use the Linux Core media stack. Audio is opt-in for HLS. Verify client compatibility before relying on these modes.
- The stream quality selector appears on models with multiple verified profiles. Reconnect renews this camera's viewing session for all viewers. Saving entry options can interrupt current streams.
- Settings appear after successful property reads. They can include night vision, motion detection, human detection, tracking and spotlight controls. These show settings, not motion events. Changing power, tracking, privacy, recording or cruise settings can interrupt coverage or move the camera.
- Only the primary CW700S feed is verified. Independent lens selection and recording playback remain unavailable. Intermittent video gaps can occur on weak links.

## Troubleshooting and removal

If no cameras appear, compare the Xiaomi account ID privately in the phone browser and Xiaomi Home and check the configured region. Use the browser QR sign-in instead of the app's device-pairing scanner. If a stream stops, check LAN reachability, then use the device's **Reconnect** button. Renew an expired account session with the original owner and region through Home Assistant.

To uninstall, remove the integration entry in Home Assistant, then remove the download in HACS or remove only the component directory for manual installations. Restart when safe. Remove any cards you created and review the Xiaomi account's authorized sessions. See [security guidance](SECURITY.md) before filing an issue.

## Acknowledgements

The integration uses Home Assistant's native camera and streaming interfaces. Xiaomi's [MIoT specifications](https://miot-spec.org/) and the [go2rtc Xiaomi protocol notes and model reports](https://github.com/AlexxIT/go2rtc/tree/master/pkg/xiaomi) informed interoperability testing. The implementation is Python and does not bundle or run go2rtc. Product names belong to their respective owners.
