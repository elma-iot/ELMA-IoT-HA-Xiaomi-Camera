<img src="custom_components/elma_xiaomi_camera/brand/icon.png" width="88" alt="ELMA-IoT">

# ELMA-IoT Xiaomi Camera

View supported Xiaomi Home cameras in Home Assistant using a directly authorized owner account. Each camera has a native camera entity, connection status, response time and a reconnect button. Available settings depend on the camera model.

**Alpha · 0.2.0a12** · [Download the installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a12/elma_xiaomi_camera-0.2.0a12.zip) · [Release notes](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/tag/v0.2.0a12) · [Privacy and security](SECURITY.md)

[Upgrade](#upgrade-to-alpha-12) · [Check, automate or roll back updates](#manage-versions) · [Vehicle arrivals](#vehicle-arrivals) · [Camera overlay and YAML](#camera-overlay) · [Standalone controls](#experimental-controls) · [Dashboard ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a12/elma_xiaomi_camera-dashboard-0.2.0a12.zip)

Streaming requires a Xiaomi cloud grant. Home Assistant receives encrypted video directly from the camera over your LAN. No separate streaming service, developer account or vendor application binary is required. This is an independent community integration. Xiaomi can change or withdraw access to the consumer service.

## Compatibility

Video profiles were verified with the Beta on Home Assistant Core 2026.12.2, Raspberry Pi 5 and the Singapore service. The alpha adds controls tested separately in an isolated environment. Other regions and firmware versions may behave differently. Match the exact model identifier in Xiaomi Home.

| Camera | Model | Tested firmware | Verified video profiles |
| --- | --- | --- | --- |
| Xiaomi Outdoor Camera CW700S | `isa.camera.700sa` | `5.3.1_0081` | 1280 × 720 and 2560 × 1440 |
| Mi 360 Home Security Camera 2K | `chuangmi.camera.029a02` | `4.3.7_0428` | 640 × 360 and 2304 × 1296 |
| Xiaomi Smart Camera C300 | `xiaomi.camera.c01a01` | `5.1.6_1083` | 2304 × 1296 |

Use the Xiaomi account that **owns** the cameras. Shared devices are excluded. Connect Home Assistant and the cameras to the same trusted IPv4 LAN. Check that your network permits direct communication between them. New connections and reconnects require Internet access to Xiaomi.

## Install with Home Assistant Marketplace

If you already use HACS, follow [Install with HACS](#install-with-hacs) instead. Use one manager for this repository.

1. In [Marketplace](https://www.home-assistant.io/integrations/marketplace/), open **ELMA-IoT Xiaomi Camera**. If needed, add `https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera` as a custom integration repository.
2. For an existing installation, go to **Settings → Devices & services → Marketplace**. Open the repository device, enable the **Pre-release** entity and turn its switch on. The repository may need to refresh before the release appears.
3. Back up Home Assistant. On the repository page, select **⋮ → Install another version** and choose **v0.2.0a12**. If your current version looks like a short commit hash, this step moves you to a named release.
4. Restart Core when safe, then refresh the browser. Confirm the running ELMA integration shows **0.2.0a12**. [Automatic updates](#manage-versions) are optional.

## Install with HACS

1. In HACS, open the menu in the upper right and select **Custom repositories**.
2. Paste `https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera` and select **Integration** as the type. Choose **Add**.
3. Find **ELMA-IoT Xiaomi Camera** in HACS and select **Download**. Choose `v0.2.0a12` for the experimental controls. If HACS hides prereleases, see the update instructions below.
4. Restart Home Assistant Core when it is safe to interrupt your automations. Refresh the browser.

This is a [HACS custom repository](https://www.hacs.xyz/docs/faq/custom_repositories/). Adding it to HACS does not sign you in to Xiaomi.

### Upgrade to Alpha 12

For **Marketplace**, follow the [Marketplace instructions](#install-with-home-assistant-marketplace). For **HACS**, use the steps below. After the update, ELMA can install future named releases from either provider. Alpha releases require a separate opt-in.

Vehicle arrivals now keeps the Home Assistant sensor state visible while preview frames are delayed. You can turn off assisted lighting without recapturing the vehicle. Shaded cars get a second local classification check when the first pass ranks a car first but the score is marginal.

[Vehicle arrivals](#vehicle-arrivals) suggests a free slot when the live preview finds an unregistered plate. For a saved vehicle, copy the Home Assistant entity ID or a ready-to-paste YAML state trigger from [Automation trigger](#use-the-sensor). You can register up to 20 vehicles per camera. Each sensor requires a matching number, a car in view and similar bodywork and color. The models run locally. Installation alone does not register vehicles or change camera settings. Existing advanced profiles remain available.

Since Alpha 4, push-to-talk sends microphone audio over Home Assistant's existing secure WebSocket. This keeps speech uploads out of the queue for video requests. The video player and your camera preferences stay the same. No new dashboard resource is needed for `custom:elma-camera`. After the upgrade, refresh each browser tab. If you use the separate `custom:elma-push-to-talk` card, update its two JavaScript files too. See [video delay and playback settings](#reducing-live-video-delay).

**Upgrading from Alpha 2 or earlier?** Check any automations using the left and right buttons. Alpha 3 swaps the original horizontal directions. Cameras already using the older swap keep their direction. The new default zoom can affect all viewers of a PTZ-enabled CW700S. Use `zoom: digital` to limit changes to the browser.

On Alpha 2 through 11 using HACS, enable the [HACS prerelease switch](https://www.hacs.xyz/docs/use/entities/switch/) for this repository and refresh its information. Back up Home Assistant. Open the gear beside the ELMA hub and select **Check for updates**. Review **v0.2.0a12** and confirm. Earlier automatic update schedules skip alpha releases. For a direct HACS upgrade, follow these steps.

1. Back up Home Assistant. Keep the existing integration entry and camera entities.
2. In HACS, open **ELMA-IoT Xiaomi Camera → ⋮ → Update information**. Select **Redownload → Need a different version?** and choose **v0.2.0a12**. If this is your first HACS download, select **Download**. If the tag is hidden, use the versioned manual ZIP below.
3. Restart Core when it is safe to interrupt automations and refresh the browser. Check an existing live view before enabling new controls.
4. Open **Settings → Devices & services → ELMA-IoT Xiaomi Camera → Configure → Camera preferences**. Select specific cameras for each feature. New controls start disabled, including on cameras added later. Saving the options reloads the integration and interrupts its current streams.

See [HACS version selection](https://www.hacs.xyz/docs/use/repositories/dashboard/#downloading-a-specific-version-of-a-repository). To roll back, remove the optional cards and their resource, restore the previous component version and restart Core when safe. Keep a backup in case you need to restore the configuration.

### Manual installation

Back up your Home Assistant configuration first. Extract the [installable ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a12/elma_xiaomi_camera-0.2.0a12.zip) to a temporary directory. Replace the old component folder with the ZIP's `custom_components/elma_xiaomi_camera` folder in your Home Assistant configuration directory under `custom_components`. Verify that `/config/custom_components/elma_xiaomi_camera/manifest.json` exists. Keep a copy of any older version outside the component directory. Restart Core when safe.

## Vehicle arrivals

**Experimental on CW700S (`isa.camera.700sa`).** Use the numbered sensors for notifications. A parked vehicle can match, and similar cars, a photograph or a replay can fool a camera. **Keep gate, garage and lock authorization independent.** A number above the preview is only a reading. It cannot turn a sensor on by itself.

### Register a vehicle

1. Update to **v0.2.0a12**, restart Home Assistant Core when safe and refresh the browser. Open **Vehicle arrivals** in the sidebar as an administrator over HTTPS. Keep the existing integration entry. No extra app, OCR account, dashboard resource or model download is needed.
2. Select a camera. The silent preview starts automatically. Park the vehicle in the intended view, with its plate, bumper and body visible in good color lighting. Use a fixed view. There is no lane or front/rear step for this sensor.
3. The whole picture is searched by default. Optionally drag **one rectangle** on the live image where the plate should appear. Keep unrelated traffic and parking spaces outside. A smaller area reduces processing. The detector uses surrounding pixels in the full frame to check the car. Use **Expand** for precision.
4. Check the reading above the video against the actual plate. The reader supports bright, single-row plates with **5–8 characters**, A–Z and 0–9, including at least one digit. The entry keeps your spaces and hyphens while this slot is selected. ELMA ignores them when matching and saves the number without separators. Leading zeroes are kept. Expect mistakes with closely shaped letters and digits. If it is unclear, try a larger, sharper view with just one plate.
5. After two matching live readings, choose **Register as Vehicle N** beside the number. ELMA uses the selected slot if empty, otherwise the lowest available number from 1 to 20. Review the plate, camera and slot before confirming. **Cancel** keeps the entry editable so you can correct it or enable the optional spotlight. You can also select a slot, type the number and choose **Register**. For dim scenes see [Check color in low light](#check-color-in-low-light) before registering. Confirm only while the intended car is visible. Standard registration checks up to three fresh frames. The panel explains whether the reading is missing, differs from the entry or lacks vehicle or color evidence. If confirmed, fixed-view setup can turn off Motion tracking, Human tracking, Pan and tilt cruise and AI frame on this camera. These changes stay off even after removal or a partial failure. Review coverage first.
6. Successful registration starts monitoring on that camera, even when the panel is closed. **Update** replaces the selected reference. The last saved search rectangle applies to all slots on the same camera. Register separately for each camera angle. **Remove** deletes the selected registration and its sensor. Remove all slots to stop this monitoring.

For an existing plate, **View Vehicle N** selects its saved registration. If all 20 slots are occupied, review the list before removing any vehicle. A suggestion cannot overwrite a slot claimed by another session. If the list has changed, reopen the camera.

### Check color in low light

**Use spotlight for color** is off by default for each slot. A car can be approaching or already parked. It must stay nearly still during the check. Enable this only where a brief visible light is appropriate.

1. On the camera, turn **Night vision** and **Spotlight** off. Leave spotlight brightness above zero. Confirm **Fixed view ready** in Vehicle arrivals.
2. Select the vehicle, enter its plate, check **Use spotlight for color** and confirm **Register** or **Update**. Keep the car in place until the result appears. If the existing light is sufficient, ELMA can use a normal frame.
3. In dim conditions ELMA first looks for the exact number and a car in two unlit views. It briefly switches the spotlight on to check the body and paint, verifies that the light is back off, then waits for two matching plate and car readings. A washed-out plate during illumination is expected. If the plate cannot be read at all with the light off, the check cannot start.

The check also runs with the panel closed. ELMA leaves night mode and brightness alone. It waits at least one minute between attempts on a camera and suppresses repeated checks for the same slot until 30 seconds of fresh video without a match. These limits reset on integration reload. If restoration cannot be confirmed, check the light in Xiaomi Home before reloading the integration. To stop future spotlight checks for this vehicle, leave its number and search area unchanged, clear **Use spotlight for color** and confirm **Save without spotlight**. This keeps the saved reference and works with the preview paused. If you also changed the plate or area, undo those edits first or use **Update** to verify the new registration.

**Experimental.** Exposure recovery can take several seconds. A vehicle that moves, an unclear color, a mismatch or an interrupted stream can prevent confirmation. A camera or network failure could leave the light on. Test with notifications before relying on the sensor.

### Use the sensor

On the camera device page, find **Vehicle 1 detected** (or the selected slot). The panel turns green after a confirmed match across fresh observations. Confirmation requires an exact normalized plate read, a car classification, matching visual features around the masked plate and similar color across several body panels. In assisted mode the color check comes from the illuminated view. For a car in shadow, ELMA can retry classification once with stronger contrast on the same crop. It keeps the original appearance and color measurements. A readable plate with an unclear car or unreliable paint color is insufficient. Infrared and low light can prevent a match. The result is a visual estimate and cannot establish unique vehicle identity.

| Panel | Home Assistant state | Meaning |
| --- | --- | --- |
| Detected | `on` | The slot has a confirmed recent match. |
| Clear | `off` | No confirmed match, or about four seconds of fresh video without another hit. |
| Unavailable | `unavailable` | Monitoring has no reliable data, for example while reconnecting or when the fixed view is unverified. |

Select a registered vehicle and find **Automation trigger** below its controls. **Copy entity ID** copies the current binary sensor ID from Home Assistant, including any rename. **Copy trigger** copies one YAML list item for the automation’s `triggers` section. If the browser blocks clipboard access, copy the selected text manually. The panel uses the sensor state even when the preview is delayed or paused. **Checking** means verification is using the camera. **Resuming** waits for a new preview frame. If the panel reports that the integration returned no sensor IDs after an update, restart Core when safe and refresh the page. If a sensor is disabled, enable it under **Settings → Devices & services → Entities**.

Replace the example entity ID below with the one shown for your vehicle. This example only sends a notification after a transition from Clear to Detected. A parked car may be detected again after a missed reading. Test day and night, and confirm different vehicles stay clear.

```yaml
alias: Vehicle 1 notification
triggers:
  - trigger: state
    entity_id: binary_sensor.camera_1_vehicle_1_detected
    from: "off"
    to: "on"
actions:
  - action: persistent_notification.create
    data:
      title: Vehicle detected
      message: Vehicle 1 was detected by the driveway camera.
mode: single
```

### Processing and privacy

The integration runs a compact character classifier and a converted [MobileNet v1 model](https://www.kaggle.com/models/tensorflow/mobilenet-v1/tfLite/0-50-160) locally using NumPy. The reader samples frames, so the preview is slower than normal playback. Continuous monitoring uses camera bandwidth and host CPU. Start with one camera and a small search area. Raspberry Pi 5 throughput and accuracy on moving cars have not been measured.

Preview frames and readings are temporary. Entered numbers are stored as **plain text** in private Home Assistant storage with the camera's search area and visual features. Treat backups as sensitive. The integration publishes only numbered vehicle states. It sends no frames to an OCR provider. Opening video still requires the usual Xiaomi viewing grant.

### Existing advanced profiles

**Advanced setup** keeps the earlier, separate direction-based event workflow. It can use one view or existing paired references. Its seven-character visual templates and approach zones are independent of registered vehicle sensors. Existing advanced monitoring stays configured. Disable it under **Configure → Vehicle arrivals** before editing its calibration. Remove spotlight-assisted registrations before downgrading to Alpha 9. Remove all registrations before downgrading to a version without registration controls.

## Manage versions

Starting with 0.2.0a2, administrators can open **Settings → Devices & services → ELMA-IoT Xiaomi Camera → gear beside the hub**. The three-dot menu belongs to Home Assistant. The gear opens these options for the integration.

- **Vehicle arrivals (experimental)** enables, filters or stops monitoring for one calibrated CW700S camera.
- **Camera preferences** selects the devices and controls to enable.
- **Check for updates** compares the running version with public GitHub releases. Review the offered version and confirm to install it through Marketplace or HACS. Checking alone leaves the installed files and streams unchanged.
- **Previous versions** lists older tags found in both the 20 most recent public releases and your provider's repository. Turn off automatic updates first. Choose a version, review it and confirm the downgrade. Back up Home Assistant before changing versions. Older releases can lack fixes, settings, controls or the overlay. Going back to 0.2.0a1 or earlier also removes this menu.
- **Automatic updates** is off by default. It checks the existing Marketplace or HACS update entity daily at **04:00 Home Assistant local time**. A successful installation creates a notification. Backups and Core restarts stay manual.

### Enable automatic updates

1. Start with a named release installed through Marketplace or HACS. After any pending update, restart Core when safe and refresh the browser. For Marketplace, the approving administrator must have accepted its warning. [Connect GitHub in Marketplace](https://www.home-assistant.io/integrations/marketplace/#connecting-github) for background checks of custom repositories. Marketplace refreshes these repositories every 48 hours, so a release may take more than a day to appear.
2. For alpha, beta or release candidate updates, enable and turn on the repository's **Pre-release** switch under [Marketplace](https://www.home-assistant.io/integrations/marketplace/#keeping-installations-up-to-date) or [HACS](https://www.hacs.xyz/docs/use/entities/switch/). Allow time for the provider to refresh.
3. In **Settings → Devices & services → ELMA-IoT Xiaomi Camera → gear beside the hub → Automatic updates**, select **Automatically install stable releases**. Also select **Include prereleases** to receive experimental releases such as this one. Save the form. Existing schedules stay stable-only until you opt in.
4. After an installation, restart Core manually when it is safe to interrupt automations and refresh the browser. The running integration can be older than the files on disk until that restart.

The schedule affects every ELMA camera hub. It uses Home Assistant's [update.install action](https://www.home-assistant.io/integrations/update/#action-updateinstall) with the exact compatible tag offered by the provider. Skipped releases, branch builds, commit hashes, concurrent installations and pending restarts block automatic updates. The approving administrator must retain access. If only a prerelease is offered, a stable-only schedule waits.

**If a version is missing**, verify that a single manager handles this repository, the update entity is enabled and the installed version is a tag. Check the provider's prerelease switch and refresh its repository information. Manual [release ZIPs](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases) alone do not provide automatic updates.

## Connect cameras

Skip this section if your existing integration is already set up.

1. Go to **Settings → Devices & services → Add integration** and choose **ELMA-IoT Xiaomi Camera**.
2. Choose **Scan a Xiaomi QR code**. Select the region where your cameras appear in Xiaomi Home. The default is Singapore.
3. Scan the QR code with your phone's normal camera. Use the browser account that matches the Xiaomi Home owner. Check the Xiaomi Account page and approve only the expected sign-in. This can grant access across your Xiaomi account. Keep the QR code private. Return to Home Assistant and select **Submit**.
4. Select supported online cameras. You can also enter comma-separated private IPv4 addresses. A manual address still needs an owner match and a local device identity check. Up to 32 cameras can be enrolled per account.
5. Enable **Add newly verified cameras on future reloads** if you want eligible new devices to appear automatically. Reload the entry after adding cameras in Xiaomi Home. Use **Reconfigure** for intentionally excluded cameras or address changes.

**LAN diagnostics only** creates connection sensors without video. **Use a prepared local sign-in** is an advanced setup method for an existing local session. A fresh installation only needs the QR flow.

## Camera overlay

After installing **0.2.0a12**, restart Core when safe and refresh the browser. In **Settings → Devices & services → ELMA-IoT Xiaomi Camera → gear beside the hub → Camera preferences**, select each camera for the controls you want. Movement, position recall, siren and talk require separate opt-in. Saving camera preferences briefly interrupts streams.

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

1. Enable talk for the selected camera in **Configure → Camera preferences**. Download the [dashboard ZIP](https://github.com/elma-iot/ELMA-IoT-HA-Xiaomi-Camera/releases/download/v0.2.0a12/elma_xiaomi_camera-dashboard-0.2.0a12.zip). HACS installs the integration separately.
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

The [TensorFlow MobileNet v1 0.50 160 checkpoint](https://github.com/tensorflow/models/blob/master/research/slim/nets/mobilenet_v1.md) was converted to mixed-precision weights. The [model module](custom_components/elma_xiaomi_camera/vehicle_weights.py) includes attribution, source digest and the Apache 2.0 license. The character model was trained on synthetic text.
