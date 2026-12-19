# Privacy and security

Use this integration only for cameras you own and networks you are authorized to manage. Keep your Home Assistant instance and backups private. Do not expose camera ports on the public Internet.

## Data flow

- The Xiaomi Account sign-in page, service handoff and regional Xiaomi Home APIs use HTTPS. Check that the QR sign-in opens the expected Xiaomi account site (`account.xiaomi.com` or `sgp.account.xiaomi.com`). Never share sign-in codes, QR images or account identifiers.
- Xiaomi authorization can cover more than the selected cameras. Inventory and ownership are checked at setup and during opted-in discovery. Each new viewing session, reconnection and renewal needs a grant. Settings are read at initial setup and normally every five minutes. Camera setting changes are sent through the regional Xiaomi service when requested by a user.
- Discovery uses a directed local identity probe on UDP 54321. Media negotiation uses UDP 32108 and a negotiated TCP or UDP connection to the same device address. Encrypted media travels to Home Assistant over the LAN. Keep this network trusted. The camera protocol does not authenticate each individual encrypted media payload.
- Home Assistant delivers video to permitted viewers. Its existing access policy, remote access and authorized camera links apply. Treat temporary viewing URLs as credentials. The integration does not start a public media server, save footage or include developer telemetry. Camera firmware and any other apps or automations you use have their own behavior.
- The Xiaomi session is encrypted in Home Assistant storage. The key is stored separately on the same host. An administrator with access to the entire configuration or a complete backup may recover both. Restrict access and encrypt backups. Removing the integration entry removes the local session files. Review any remaining sessions in the Xiaomi account separately.

## Reporting a problem

For ordinary bugs, include only your Home Assistant version, integration version, camera model and firmware, playback mode and the failing step. Omit addresses, full logs, session data, access tokens, keys, backups, private dashboard URLs, pictures, audio and videos.

For a suspected vulnerability, avoid posting exploit details or private information in a public issue. Use **Security → Report a vulnerability** if available, or ask the maintainers for a private contact channel without including sensitive details.
