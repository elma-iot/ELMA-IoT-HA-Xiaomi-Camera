<img src="custom_components/elma_xiaomi_camera/brand/icon.png" width="88" alt="ELMA-IoT">

# ELMA-IoT Xiaomi Camera

View supported Xiaomi Home cameras in Home Assistant using a directly authorized owner account. Each camera has a native camera entity, connection status, response time and a reconnect button. Available settings depend on the camera model.

**Alpha · 0.2.0a8** · [Download the installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a8/elma_xiaomi_camera-0.2.0a8.zip) · [Release notes](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/tag/v0.2.0a8) · [Privacy and security](SECURITY.md)

[Upgrade](#upgrade-to-alpha-8) · [Check, automate or roll back updates](#manage-versions) · [Vehicle arrivals](#vehicle-arrivals) · [Camera overlay and YAML](#camera-overlay) · [Standalone controls](#experimental-controls) · [Dashboard ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a8/elma_xiaomi_camera-dashboard-0.2.0a8.zip)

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
3. Find **ELMA-IoT Xiaomi Camera** in HACS and select **Download**. Choose `v0.2.0a8` for the experimental controls. If HACS hides prereleases, see the update instructions below.
4. Restart Home Assistant Core when it is safe to interrupt your automations. Refresh the browser.

This is a [HACS custom repository](https://www.hacs.xyz/docs/faq/custom_repositories/). Adding it to HACS does not sign you in to Xiaomi.

### Upgrade to Alpha 8

Alpha 8 simplifies [Vehicle arrivals](#vehicle-arrivals). Draw one broad arrival area and point the arrow along the car's path. ELMA places the zones and selects a visual landmark. **Find plate** detects the corners of an angled plate in a reference photo. Check the highlighted outline and confirm the vehicle and side. Existing saved calibrations still work with the original four-box layout.

Alpha 7 gives [Vehicle arrivals](#vehicle-arrivals) a full-width editor with **Expand** for precision drawing. You can adjust the last box by its corners, check the source pixel dimensions and get specific guidance if a reference fails. **Capture still** retries temporary frame errors on the same video reader. This update includes automatic fixed-view setup from Alpha 6.

Alpha 6 refreshes the fixed-view warning in [Vehicle arrivals](#vehicle-arrivals) and identifies the settings blocking setup. Confirming monitoring automatically disables active movement modes on the selected CW700S. To prepare it before calibration, use **Set fixed view**. Review coverage first. Disabled modes stay off. Installing the update alone makes no camera setting changes.

Since Alpha 4, push-to-talk sends microphone audio over Home Assistant's existing secure WebSocket. This keeps speech uploads out of the queue for video requests. The video player and your camera preferences stay the same. No new dashboard resource is needed for `custom:elma-camera`. After the upgrade, refresh each browser tab. If you use the separate `custom:elma-push-to-talk` card, update its two JavaScript files too. See [video delay and playback settings](#reducing-live-video-delay).

**Upgrading from Alpha 2 or earlier?** Check any automations using the left and right buttons. Alpha 3 swaps the original horizontal directions. Cameras already using the older swap keep their direction. The new default zoom can affect all viewers of a PTZ-enabled CW700S. Use `zoom: digital` to limit changes to the browser.

On Alpha 2 through 7, enable the [HACS prerelease switch](https://www.hacs.xyz/docs/use/entities/switch/) for this repository and refresh its information. Back up Home Assistant. Open the gear beside the ELMA hub and select **Check for updates**. Review **v0.2.0a8** and confirm. Automatic updates skip alpha releases. For a direct HACS upgrade, follow these steps.

1. Back up Home Assistant. Keep the existing integration entry and camera entities.
2. In HACS, open **ELMA-IoT Xiaomi Camera → ⋮ → Update information**. Select **Redownload → Need a different version?** and choose **v0.2.0a8**. If this is your first HACS download, select **Download**. If the tag is hidden, use the versioned manual ZIP below.
3. Restart Core when it is safe to interrupt automations and refresh the browser. Check an existing live view before enabling new controls.
4. Open **Settings → Devices & services → ELMA-IoT Xiaomi Camera → Configure → Camera preferences**. Select specific cameras for each feature. New controls start disabled, including on cameras added later. Saving the options reloads the integration and interrupts its current streams.

See [HACS version selection](https://www.hacs.xyz/docs/use/repositories/dashboard/#downloading-a-specific-version-of-a-repository). To roll back, remove the optional cards and their resource, restore the previous component version and restart Core when safe. Keep a backup in case you need to restore the configuration.

### Manual installation

Back up your Home Assistant configuration first. Extract the [installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a8/elma_xiaomi_camera-0.2.0a8.zip) to a temporary directory. Replace the old component folder with the ZIP's `custom_components/elma_xiaomi_camera` folder in your Home Assistant configuration directory under `custom_components`. Verify that `/config/custom_components/elma_xiaomi_camera/manifest.json` exists. Keep a copy of any older version outside the component directory. Restart Core when safe.

## Vehicle arrivals

**Experimental · CW700S only (`isa.camera.700sa`).** The integration update includes the setup panel and the local matcher. No separate install, dashboard resource, manual file transfer or cloud OCR account is needed. Monitoring starts off on every device.

ELMA compares a bright, single-row, seven-character Azerbaijani plate and nearby bodywork with enrolled front and rear photos. It reports a numbered vehicle slot and matching view. It cannot read an arbitrary plate number or find a vehicle from typed text. A copied plate, a similar vehicle, a replay or a mislabeled reference can lead to a false match. **Test with notifications only. Keep door, gate and lock controls independent.** The event path passed tests with synthetic video. Real-world accuracy and Raspberry Pi 5 performance remain unverified.

### Set up one camera

1. Install **v0.2.0a8** in HACS, restart Core when safe and refresh the browser. Keep your existing ELMA entry. Open Home Assistant over HTTPS as an administrator. Select **Vehicle arrivals** in the sidebar. A link also appears under **Settings → Devices & services → ELMA-IoT Xiaomi Camera → Configure → Vehicle arrivals (experimental)**.
2. Select the CW700S by its ELMA camera number. Check that it is on and aimed at the arrival lane. If the panel lists active movement modes, choose **Set fixed view** and confirm before marking the lane. ELMA turns off only active switches among **Motion tracking**, **Human tracking**, **Pan and tilt cruise** and **AI frame**. This can change coverage. Motion, human and movement detection can stay on. Check the framing again after setup.
3. Choose **Capture still** for a fresh image at the stream's native resolution or **Choose image** for a local JPEG or PNG. Keep the entire view without browser borders or cropping. Stills expire after three minutes. Inactive drafts expire after 15 minutes.
4. Draw **one broad rectangle** over the path where an arriving plate is visible before parking. Exclude the garage, parked vehicles and unrelated traffic. Use **Expand** for more drawing space. Set **Arrival** to the direction the plate moves across the picture as the car comes in. Check the arrow and select **Use area**. ELMA creates both zones and picks a landmark outside the rectangle.
5. In **Vehicle references**, choose a slot and **Front** or **Rear**. Load a full photo of that side. Choose **Find plate**. ELMA looks in the arrival area by default. If the car is parked outside it, use **Whole photo** or drag a broad box around the car. Check that all four highlighted corners follow the correct plate and select **Confirm front** or **Confirm rear**. If the outline is wrong, select **Adjust area**. Repeat for the other side. Both views are required even with front-only monitoring.
6. Repeat for additional vehicles, up to 16 per camera. Assign the same slot to the same vehicle across the account and keep different vehicles in different slots. Use **Test match** with a different image of the same lane. Check the reported slot and side. Also try a different car. A still cannot trigger an arrival. If references fail validation, try a sharper, better-lit view.
7. Select **Save calibration**, then **Open integration**. Select the gear beside the hub → **Vehicle arrivals (experimental)**. Choose the camera, the arriving side and the slots to monitor. For a car driving nose-first into a garage, select **Front reference view**. Confirm background monitoring and automatic movement shutdown, then submit. Saving options reloads the integration and briefly interrupts its streams. Repeat separately for a second camera.
8. Look for **Vehicle arrival** on that camera's device page. To edit or delete a saved calibration, choose **Off** in the same options first. Return to the sidebar panel and refresh the camera list. Stopping monitoring preserves the profile. **Delete saved calibration** removes the profile for that camera.

### Review the area

**Review arrival area** shows the planned zones and landmark on a still. The arrow should point from where the approaching plate appears toward its position just before parking. The first and last 40% of the area form the two zones. The middle 20% separates them. Keep both zones large enough to follow the moving plate. Check that the landmark falls on a stationary, textured feature such as brickwork. A single image cannot show which objects move over time.

If the camera cannot see the approach, choose a suitable view before calibrating. A parked car can provide a reference photo even if the parking space is outside the lane. For an unusual path or an unsuitable landmark, choose **Advanced · draw four rectangles** to mark the search area, far zone, near zone and landmark manually.

### If a capture or selection fails

- **No fresh frame** means the camera did not supply a usable still in time. ELMA tries up to three keyframes within 15 seconds on one silent video reader. It stops on camera movement or loss of access. When capture fails, the previous still and markings remain available until the original expiry. Check the connection and wait for the view to settle before trying again.
- **No clear plate** means the detector could not isolate a single usable plate. Keep the bumper and lights visible in the original photo. Include a single vehicle in the search area. Aim for a plate at least 96 × 20 source pixels, preferably 140 pixels wide or more. Smaller, angled plates can be detected but matching is less reliable, especially as a vehicle changes distance. Browser zoom only changes the display.

### Check the fixed view

**Fixed view ready** means the camera is on and all four automatic movement modes read as off. Check the image yourself to verify the angle. While the panel is visible, it checks Home Assistant's latest settings about every 10 seconds. If you changed settings in Xiaomi Home, use the refresh icon beside the camera selector to request a fresh reading without discarding the draft. Repeated clicks within 15 seconds share the last check. If a setting is unavailable, check connectivity and refresh before trying again.

Enabling monitoring also prepares the selected camera automatically, even if you skipped **Set fixed view**. ELMA checks the camera before making changes and verifies each change. If confirmation fails, new monitoring stays off. **Any modes already disabled stay off**, even after stopping monitoring. To restore them, stop monitoring for that camera and turn them back on in the camera settings. Opening the panel, refreshing it or restarting Home Assistant never switches them off automatically.

### What triggers an event

A vehicle must progress through the far zone and then the near zone with at least two advancing sightings in each. A parked vehicle, a departure, a change of side or an appearance only in the near zone cannot complete that sequence. The filter waits for two seconds without a confident match before arming after a reset. Each vehicle slot has a 30-second cooldown across cameras in the same account entry. Reloading clears the cooldown and requires a fresh clear interval.

Monitoring keeps local video running with the dashboard closed and uses CPU, memory and LAN bandwidth. The existing Xiaomi connection still needs viewing grants. ELMA blocks its automatic tracking controls for a monitored camera. An external app can still move it. View changes, poor visibility, glare, obstruction of the landmark, stream gaps, quick crossings and slow decoding can all prevent a match. An external settings change may take until the next property read to appear, normally five minutes. If the view changes permanently, turn the feature off and recalibrate.

### Example notification

Replace both example entity IDs with those on the selected device pages. Use a single ID for one camera. Home Assistant can retain the slot, event type and time in history. The event type is `front_arrival` or `rear_arrival` according to the matched reference, even when monitoring either view.

```yaml
alias: Notify on a known front arrival
triggers:
  - trigger: event.received
    target:
      entity_id:
        - event.camera_1_vehicle_arrival
        - event.camera_2_vehicle_arrival
    options:
      event_type:
        - front_arrival
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.vehicle in ['vehicle_1', 'vehicle_2'] }}"
actions:
  - action: persistent_notification.create
    data:
      title: Vehicle approaching
      message: "{{ trigger.to_state.attributes.vehicle }} approached on {{ trigger.entity_id }}."
mode: queued
```

## Manage versions

Starting with 0.2.0a2, administrators can open **Settings → Devices & services → ELMA-IoT Xiaomi Camera → gear beside the hub**. The three-dot menu belongs to Home Assistant. The gear opens these options for the integration.

- **Vehicle arrivals (experimental)** enables, filters or stops monitoring for one calibrated CW700S camera.
- **Camera preferences** selects the devices and controls to enable.
- **Check for updates** compares the running version with public GitHub releases. Review the offered version and confirm to install it through HACS. Checking alone leaves the installed files and streams unchanged.
- **Previous versions** lists older tags found in both the 20 most recent public releases and the HACS repository. Turn off automatic updates first. Choose a version, review it and confirm the downgrade. Back up Home Assistant before changing versions. Older releases can lack fixes, settings, controls or the overlay. Going back to 0.2.0a1 or earlier also removes this menu.
- **Automatic updates** is off by default. When enabled, ELMA checks the existing HACS update entity daily at **04:00 Home Assistant local time**. Only an available, compatible stable release can install. Prereleases, skipped updates, in-progress installs and updates pending restart are excluded. The approving administrator must retain access. A successful automatic installation creates a Home Assistant notification.

Version changes affect every ELMA camera hub. These options use Home Assistant's [update.install action](https://www.home-assistant.io/actions/update.install/) with the exact HACS version. HACS checks the selected release's requirements. ELMA never automatically backs up the system or restarts Core. Restart manually when it is safe to interrupt automations, then refresh your browser. Check the running version before making another change.

**If a version is missing**, check that HACS manages this repository and that its update entity is enabled. For alpha or beta releases, enable and turn on the repository's [HACS prerelease switch](https://www.hacs.xyz/docs/use/entities/switch/), then use **Update information** in HACS and check again. The switch may be disabled by default. Automatic updates still exclude prereleases. If HACS offers only a prerelease, the automatic check waits. For a manual installation, use the [release ZIPs](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases) or let HACS manage the integration first.

## Connect cameras

Skip this section if your existing integration is already set up.

1. Go to **Settings → Devices & services → Add integration** and choose **ELMA-IoT Xiaomi Camera**.
2. Choose **Scan a Xiaomi QR code**. Select the region where your cameras appear in Xiaomi Home. The default is Singapore.
3. Scan the QR code with your phone's normal camera. Use the browser account that matches the Xiaomi Home owner. Check the Xiaomi Account page and approve only the expected sign-in. This can grant access across your Xiaomi account. Keep the QR code private. Return to Home Assistant and select **Submit**.
4. Select supported online cameras. You can also enter comma-separated private IPv4 addresses. A manual address still needs an owner match and a local device identity check. Up to 32 cameras can be enrolled per account.
5. Enable **Add newly verified cameras on future reloads** if you want eligible new devices to appear automatically. Reload the entry after adding cameras in Xiaomi Home. Use **Reconfigure** for intentionally excluded cameras or address changes.

**LAN diagnostics only** creates connection sensors without video. **Use a prepared local sign-in** is an advanced setup method for an existing local session. A fresh installation only needs the QR flow.

## Camera overlay

After installing **0.2.0a8**, restart Core when safe and refresh the browser. In **Settings → Devices & services → ELMA-IoT Xiaomi Camera → gear beside the hub → Camera preferences**, select each camera for the controls you want. Movement, position recall, siren and talk require separate opt-in. Saving camera preferences briefly interrupts streams.

In **Edit dashboard → Add card → Manual**, paste this and replace the entity with the camera on the ELMA device page.

```yaml
type: custom:elma-camera
entity: camera.camera_1
```

Tap the video to expand the same player. Use the eye button to hide or restore controls. The integration registers this card automatically. The standard Home Assistant popup and Picture entity cards keep their existing layout.

### Movement and zoom

- **Pan and tilt** · Enable **Experimental pan and tilt, plus CW700S zoom**. Tap an arrow or drag at least 32 pixels and release for one physical nudge. The default grab gesture pulls the picture left to pan right. Use `drag_direction: follow` to follow the pointer.
- **Upgrading from Alpha 2** · Left and right are now swapped for buttons, gestures and automations. Cameras already using the earlier swap keep their direction. Choose **Original pan direction** for any camera that moved correctly with the original mapping. Check coverage after each movement.
- **Zoom** · Use +/−, the wheel or two fingers. **Camera** means the operation changes the feed for all viewers. **Digital** means magnification is local to this browser. Tap the magnification to request 1×. The display tracks requests and cannot measure the physical lens position.
- **CW700S** · With PTZ enabled, `zoom: auto` requests 1× wide, **2.8× telephoto**, 3×, 6× and 9× on the camera. [Xiaomi documents the native lens views at 1× and 2.8×](https://www.mi.com/global/support/faq/details/KA-488043/). Higher levels use digital magnification. Physical switching through ELMA is experimental.
- **Other cameras** · Auto uses local digital zoom up to 8× on the Mi 360 2K, C300 or when camera zoom is unavailable. Use `zoom: digital` to stay local, `zoom: camera` to require camera controls, or `zoom: "off"` to disable zoom. If you copied the earlier full YAML, replace `zoom: digital` with `zoom: auto` to use the telephoto lens.

### Listen and talk

1. **Speaker** · Choose **H.264 (HLS)** or **HEVC (HLS)** and **Enable audio monitoring in HLS playback** in Camera preferences. Tap the speaker to listen or mute. This action never requests your PC or phone microphone. MJPEG is silent.
2. **Microphone** · In Camera preferences, choose the camera under **Experimental Mi 360 2K and C300 push-to-talk** or **Experimental CW700S push-to-talk (unverified)**. A crossed-out microphone opens setup guidance. A camera selected for indoor talk grants no access to an outdoor speaker.
3. Open Home Assistant over **HTTPS** as an administrator on Windows or your phone. On live video, hold the microphone, grant permission if prompted and wait for **Microphone live**. If the first touch says **Release, then hold again**, or the permission prompt interrupts the press, release and hold again. Release to stop. Each press lasts at most 12 seconds.
4. To listen and talk together, turn on the speaker and hold the microphone. Use headphones to reduce echo. HLS may be delayed. Set `mute_while_talking: true` to mute listening during speech and tap the speaker to resume.

The Mi 360 2K played synthetic test tones. CW700S and C300 speaker output and live speech remain unverified on physical cameras. The camera controls its speaker volume. Test only when safe. The card tolerates short upload delays, discards stale speech and stops the mic on sustained network stalls. If you see **Network stalled**, release the mic, check the connection to Home Assistant and try again on the LAN.

### Reducing live video delay

Start with **one live card** on a separate view. Close other live camera tabs, then reload the view. Compare the camera clock to the same camera in Xiaomi Home. A clock offset on the camera can make a wall-clock comparison misleading.

[Home Assistant's low-latency HLS](https://www.home-assistant.io/integrations/stream/#ll-hls---low-latency-hls) needs several browser requests. On HTTP/1.1, the [2026.12 player](https://github.com/home-assistant/frontend/blob/20261125.5/src/components/ha-hls-player.ts#L340-L372) can switch to regular HLS above two simultaneous players on a page. Keep one or two live cards per view and use still previews or separate views for the rest.

| Goal | Camera preferences |
| --- | --- |
| Live video with listening | Keep **HEVC (HLS)** if the browser plays it smoothly. Enable audio monitoring. The MJPEG FPS slider has no effect on HEVC passthrough. |
| Faster feedback while aiming | Try **MJPEG (silent)** at **6–8 fps**. Listening is unavailable. Hold-to-talk remains separate. MJPEG can use more bandwidth per viewer. |
| Browser has HEVC playback problems | Try **H.264 (HLS)**. Converting HEVC uses extra CPU and keeps the HLS buffer. |

The playback option affects the entire hub. Saving camera preferences briefly interrupts its streams. The default profile selector applies to CW700S. Mi 360 and C300 use their own profiles.

### Lighting and siren

The light bulb opens available night vision modes, spotlight power and brightness, and enabled saved positions. Night vision and the CW700S spotlight are separate. Recall requires confirmation. The CW700S siren requires a successful status read, opt-in and confirmation of a 1–5 second pulse. A network failure may prevent a stop. Check Xiaomi Home immediately if you are unsure.

**Optional YAML settings** · [Download example](dashboard/elma-camera.yaml)

These are the defaults. Set individual controls or gestures to `false` to disable them on this card. Optional `name` overrides the displayed label. YAML cannot grant access to the device.

```yaml
type: custom:elma-camera
entity: camera.camera_1
zoom: auto
mute_while_talking: false
drag_direction: grab
tap_to_expand: true
alarm_duration: 3
controls:
  ptz: true
  speaker: true
  microphone: true
  alarm: true
  spotlight: true
  night_vision: true
  presets: true
gestures:
  drag: true
  wheel: true
  pinch: true
```

For a view-only card, disable motion, presets, microphone, alarm, spotlight and night vision, and keep zoom digital. Hiding controls only changes this card. Use Home Assistant permissions to restrict who can operate devices. Keep the dashboard open only where live viewing is appropriate.

If the card is missing, verify the running integration version and reload the browser after the Core restart. If video stalls, use **Retry video**. If controls are absent, check the camera's model, permissions, per-camera options and available entities. See the model table below for physical testing limits.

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
| Hold to talk | Separate experimental opt-in, output unconfirmed | Test tones heard over UDP | TCP output unconfirmed |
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

Select cameras in **Configure → Camera preferences** first. Copy one example at a time into **Add card → Manual**. Replace the example entity IDs with those on the same device page. The card and the popup should both point to the ELMA camera. Remove any controls your camera lacks.

### Pan, tilt and zoom

Open live video before pressing a direction. A tap requests one short step and an automatic stop. The **Stop** button targets this integration's current nudge. A connection failure can prevent the stop from reaching the device. Step size varies, so check the view after each tap. If horizontal movement is reversed, enable **Original pan direction** for that camera. The integration has no calibrated angles or learned travel limits.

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

CW700S only. Save a position in Xiaomi Home, enable saved positions in **Configure → Camera preferences** and reload the integration. Use a button only if it appears on the device page. The integration rechecks the saved point before requesting a move. It never edits the saved list. Physical recall is unverified.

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

For microphone controls over the video, use the [camera overlay](#camera-overlay). The instructions below are only for a separate microphone card.

The Mi 360 2K played synthetic test tones. CW700S and C300 speaker output and live microphone speech still need verification. The default MJPEG preview is silent. For camera audio, use compatible HLS playback and enable audio separately. HLS delay can make conversation difficult. If you installed an older standalone microphone card, replace both of its JavaScript files with this release's versions.

1. Enable talk for the selected camera in **Configure → Camera preferences**. Download the [dashboard ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a8/elma_xiaomi_camera-dashboard-0.2.0a8.zip). HACS installs the integration separately.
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
- Select **Configure → Camera preferences** on the integration entry for discovery, preview rate, default CW700S quality and playback preferences. Optional HEVC/HLS and local H.264 conversion use the Linux Core media stack. Audio is opt-in for HLS. Verify client compatibility before relying on these modes.
- The stream quality selector appears on models with multiple verified profiles. Reconnect renews this camera's viewing session for all viewers. Saving entry options can interrupt current streams.
- Settings appear after successful property reads. They can include night vision, motion detection, human detection, tracking and spotlight controls. These show settings, not motion events. Changing power, tracking, privacy, recording or cruise settings can interrupt coverage or move the camera.
- Only the primary CW700S feed is verified. Independent lens selection and recording playback remain unavailable. Intermittent video gaps can occur on weak links.

## Troubleshooting and removal

If no cameras appear, compare the Xiaomi account ID privately in the phone browser and Xiaomi Home and check the configured region. Use the browser QR sign-in instead of the app's device-pairing scanner. If a stream stops, check LAN reachability, then use the device's **Reconnect** button. Renew an expired account session with the original owner and region through Home Assistant.

To uninstall, remove the integration entry in Home Assistant, then remove the download in HACS or remove only the component directory for manual installations. Restart when safe. Remove any cards you created and review the Xiaomi account's authorized sessions. See [security guidance](SECURITY.md) before filing an issue.

## Acknowledgements

The integration uses Home Assistant's native camera and streaming interfaces. Xiaomi's [MIoT specifications](https://miot-spec.org/) and the [go2rtc Xiaomi protocol notes and model reports](https://github.com/AlexxIT/go2rtc/tree/master/pkg/xiaomi) informed interoperability testing. The implementation is Python and does not bundle or run go2rtc. Product names belong to their respective owners.
