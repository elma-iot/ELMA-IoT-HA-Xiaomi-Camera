# Privacy and security

Use this integration only for cameras you own and networks you are authorized to manage. Keep your Home Assistant instance and backups private. Do not expose camera ports on the public Internet.

## Data flow

- The Xiaomi Account sign-in page, service handoff and regional Xiaomi Home APIs use HTTPS. Check that the QR sign-in opens the expected Xiaomi account site (`account.xiaomi.com` or `sgp.account.xiaomi.com`). Never share sign-in codes, QR images or account identifiers.
- Xiaomi authorization can cover more than the selected cameras. Inventory and ownership are checked at setup and during opted-in discovery. Each new viewing session, reconnection and renewal needs a grant. Settings are read at initial setup and normally every five minutes. Camera setting changes are sent through the regional Xiaomi service when requested by a user.
- Discovery uses a directed local identity probe on UDP 54321. Media negotiation uses UDP 32108 and a negotiated TCP or UDP connection to the same device address. Encrypted media travels to Home Assistant over the LAN. Keep this network trusted. The camera protocol does not authenticate each individual encrypted media payload.
- Home Assistant delivers video to permitted viewers. Its existing access policy, remote access and authorized camera links apply. Treat temporary viewing URLs as credentials. The integration does not start a public media server, save footage or include developer telemetry. Camera firmware and any other apps or automations you use have their own behavior.
- The Xiaomi session is encrypted in Home Assistant storage. The key is stored separately on the same host. An administrator with access to the entire configuration or a complete backup may recover both. Restrict access and encrypt backups. Removing the integration entry removes the local session files. Review any remaining sessions in the Xiaomi account separately.

## Vehicle arrival privacy

- **Set fixed view** and confirmed activation of monitoring can disable Motion tracking, Human tracking, Pan and tilt cruise and AI frame on the selected CW700S. Review coverage first. The integration verifies each change and leaves disabled modes off, including after a partial failure. It never powers on a camera, changes recording or detection, or sends pan or tilt commands as part of this step. Status checks are read-only.
- The administrator panel is served from Home Assistant. Use HTTPS. The setup API checks the active administrator, login session and camera permissions. It does not accept a camera URL or file path. Capturing a still requests a temporary video-only reader. It sends no camera movement or audio commands.
- The selected still is processed in memory on the browser and Home Assistant. Uploaded photos are re-encoded before submission. The integration saves no calibration photos or recognized text. A selected still expires after three minutes. Capture retries use one silent reader for at most 15 seconds. A failed replacement capture preserves the previous still only until its existing expiry. Unfinished work expires after 15 minutes of inactivity. The original local file remains on your device.
- Finding a plate returns its outline for review. Confirmation applies only to the active camera draft and selected photo. An unconfirmed result expires with that photo. A plate search cannot start monitoring or generate an arrival.
- Saving stores the geometry, a fixed landmark signature and visual descriptors in Home Assistant private storage. These descriptors are sensitive identifiers. Protect access to the configuration and backups. Home Assistant event history and restore storage can include timestamps, numbered aliases and the matched side. Turn monitoring off before deleting a profile. Removing an integration entry clears its current cameras' profiles. Delete profiles first if excluding individual cameras or downgrading.
- A monitored camera uses the same viewing grants and LAN session as ordinary playback. Frame analysis runs in Home Assistant. No external OCR provider or developer service is contacted. The integration does not configure door actions. Use matches for experimental notifications only.

## Overlay and software updates

- The integration registers six versioned JavaScript files with Home Assistant. These static resources contain no private data. The card uses the existing camera player and authenticated Home Assistant services. Dashboard visibility controls are independent of access permissions.
- An administrator's manual release check or previous-version lookup can send a single anonymous HTTPS request to `api.github.com` for up to 20 public releases. GitHub sees normal network information such as the requester’s public IP address. No Home Assistant credentials, Xiaomi data, camera identifiers or installed version are sent in this request.
- Installation requires the HACS update entity for this specific repository. ELMA requests the reviewed tag through Home Assistant. HACS downloads the files using its own configured access. Installing code grants that version the integration's access. Only install versions you trust.
- The optional daily schedule uses existing HACS metadata. Consent and the approving administrator's Home Assistant user ID are stored locally in Home Assistant storage. Disabling the schedule or removing the final account clears that preference. Automatic installation needs an active administrator and an eligible stable release. A restart and backups remain your responsibility.
- To downgrade, disable the schedule, keep a private backup and check release compatibility first. Older versions may omit important security fixes. Other Home Assistant automations or HACS actions are separate and can still change the installed version.

## Experimental controls

- Physical motion, position recall, talk and siren require per-camera opt-in. Movement and talk use an existing authorized live session. Camera zoom, movement and position recall can change coverage. Neither directional stop requests nor software timers guarantee a physical stop.
- Saved-position recall and siren controls use the regional Xiaomi service. A connectivity or power failure may delay or prevent a siren stop. Restrict access to these entities. A dashboard confirmation does not protect calls made from another card or an automation.
- The optional talk card needs HTTPS, an administrator and control permission on an enrolled, streaming camera. Only allow microphone access on your own trusted Home Assistant origin. Alpha 4 uses a per-press binary handler on Home Assistant's authenticated, same-origin WebSocket. The browser confirms that the button is still held before starting the speaker. Home Assistant rechecks the user, camera and permissions for every audio upload. The card never resubscribes after reconnecting. Earlier cards can still use authenticated HTTPS uploads. A failed WebSocket press ends without switching transports. HA encodes and encrypts the audio for the selected camera on the LAN. Avoid logging request bodies at proxies. The integration has no external audio service and saves no recordings.
- A speaker session is bound to one login and press. Release, loss of focus, leaving the page or the 12-second UI limit ends capture. The server stops after 0.8 seconds of inactivity or 15 seconds overall. Unsent audio is discarded during teardown.
- Listening never starts microphone capture. The microphone can operate while listening, so use headphones to reduce feedback. The browser permits one upload at a time, retains up to two recent 80 ms blocks in memory and aborts a stalled upload after 480 ms. Home Assistant discards stale audio. No speech is replayed after release or reconnect.
- CW700S talk requires a separate selection. Speaker output is experimental and could be loud. Camera zoom and pan can change coverage for every viewer. Check existing pan automations after upgrading from Alpha 2.
- Files inside `/config/www/` can be served without authentication. Only the standalone talk card needs two static JavaScript files in that folder. Never place secrets, configuration archives, session files or media there.

## Reporting a problem

For ordinary bugs, include only your Home Assistant version, integration version, camera model and firmware, playback mode and the failing step. Omit addresses, full logs, session data, access tokens, keys, backups, private dashboard URLs, pictures, audio and videos.

For a suspected vulnerability, avoid posting exploit details or private information in a public issue. Use **Security → Report a vulnerability** if available, or ask the maintainers for a private contact channel without including sensitive details.
