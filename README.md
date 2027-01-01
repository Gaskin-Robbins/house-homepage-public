# Our house

A quiet, self-hosted place for everyday home controls and a welcoming guest guide. Six mock devices let you try the house before real hardware exists; you can opt in to Home Assistant when you’re ready. No cloud account, external fonts, or build toolchain required.

## Try it locally

Requires **Python 3.10+** with `venv` and `pip`, and internet access on the first run to install dependencies. From the repository directory in a macOS/Linux terminal or Windows Git Bash:

```sh
./start.sh
```

Once the script prints the server URL, leave the terminal running and open **http://127.0.0.1:8765** for the guest guide. If the browser can't connect and the script has exited, check the error in the terminal. Click **Owner space**, or open **http://127.0.0.1:8765/owner**, and sign in with **`welcome-home`**. To use a different port, run `PORT=9000 ./start.sh` (substituting any port from 1 to 65535). Use **Guest view** to preview the published guide, or sign out to end owner access. Stop with Ctrl+C; start with the same command again. If Python reports a missing `venv` module on Debian/Ubuntu, install your distribution's `python3-venv` package first.

The script creates `.venv`, installs pinned dependencies, and starts the Waitress server. You don't need to activate the virtual environment. The default demo binds **only to loopback** and refuses network binding. Device changes and checklist completion survive restarts in the ignored `data/` directory. The demo password and all sample house information are intentionally visible; don't use the demo as a deployed household system.

To run the same demo in Docker from a fresh checkout (no `.env` or custom files needed), stop the local server and run:

```sh
DEMO_MODE=true docker compose up --build
```

Open **http://127.0.0.1:8765** and use the same demo sign-in. Keep the demo on loopback. Stop it with Ctrl+C; run `docker compose down` to remove the demo container.

### Things to try

- Switch lights on/off and adjust brightness; filter by room.
- Dimming to 0% switches a light off; raising brightness switches it on. Power-on after 0% restores 100%. Off lights show their saved brightness for next time.
- Change the AC target (60–85°F) and mode, or fan power/speed.
- Apply Good morning, Cozy evening, or Heading out scenes.
- Complete owner-only maintenance tasks and refresh to see them saved.
- Add, edit, complete and remove your own house to-dos with optional notes and due dates. Due soon covers today and the next seven days in the house timezone. The three starting examples can be changed or removed; deletions stay deleted after restart.
- Repeat to-dos every 1–365 days, weeks, or months. A fixed schedule starts at the due date and skips missed dates when completed late; an after-completion schedule counts from the day you complete it. Monthly repeats use the last day of shorter months if needed. The checklist records the last completion and advances the due date without marking the to-do done. No automatic reminders are sent.
- While signed in as the owner, use **Download due to-dos (.ics)** when there are incomplete, dated tasks to import a snapshot into a calendar. The download requires the owner session and is not a public or subscribable calendar URL.
- Open the guest guide for upcoming trash pickup, house care, and contacts.
- In the owner workspace, open **House guide** to edit the guide JSON, see a live guest preview, and publish when it validates.
- Sign out: guest sessions cannot read or change device/checklist APIs.

Mock scenes are explicit presets, not schedules. Morning turns on indoor lights at 80%; evening turns on all lights at 45%; away turns all lights/fans off and sets climate to 78°F auto. Other scenes set climate to 72°F auto and turn the fan off. Mock temperature readings are fixed; changing a target doesn't simulate the physical room heating or cooling.

## House details

To customize the guide in this checkout, copy `config/house.example.json` to `config/house.json` and restart once to select the new file. Subsequent changes are picked up on refresh at **http://127.0.0.1:8765**. For a separate private folder, follow the workflow below instead. The guide is **guest-visible**: never put passwords, door codes, or private notes in it.

In **Owner space → House guide**, the editor checks your draft and shows a live guest preview without changing what guests see. **Publish guide** saves valid changes to `house.json`: in `CONFIG_DIR` when set, otherwise in the checkout configuration directory. It never modifies the bundled example. **Revision history** records each in-app publication and lets you load that version or the immediately preceding text into a draft; loading does not publish it. History lives in the app's SQLite data, not in the config file. **Export published JSON** downloads the current guide without calculated pickup dates; keep exports private and out of this public repository.

- Set `name`, `tagline`, and `welcome` for your house. Set `timezone` to an IANA timezone, for example `America/New_York`.
- In `pickup`, set `weekday` to a number from `0` (Monday) to `6` (Sunday); for example, Friday at 8 AM is `"weekday": 4, "time": "8:00 AM"`. Update `bins` and `instructions` too. Pickup is weekly in the house timezone and says Today for the whole collection day. Holidays, alternating recycling weeks, and live municipal schedules aren't implemented.
- Add, remove, or replace entries in `contacts` and `maintenance` using the sample entries as templates. Use `title` and `text` for guest-facing maintenance notes; these are separate from the owner-only House to-dos checklist. Contacts require `name`, `role`, and `detail`. Omit `phone` or leave it empty for no call link; otherwise use a number like `"+1 (202) 555-0148"`.

JSON uses double quotes for text and does not allow a comma after the last item. If the guide reports a configuration error, fix the indicated line or field, save, and select **Try again**.

The guest guide also supports optional `wifi` (`network` text, which may be empty, and non-empty `instructions`), `house_rules` (a list of `title`/`text` entries), and `address` (text, which may be empty). These fields can be omitted from older guides; guests will see clear prompts to ask their host instead. Publish only a guest network name and connection instructions, **not a Wi-Fi password**: share credentials privately. Add a house address only if you intend everyone who can reach the guide to see it. Replace the sample house rules with your actual arrangements. Missing contact numbers and address details are explicitly marked so guests know to obtain and save them before arrival.

The guide and **Printable arrival card** share four optional fields: `arrival`, `parking`, and `checkout` are non-empty text; `appliance_tips` is a list of `title` and `text` entries. Keep them brief so the card fits on one page. Open the card from the guide and choose **Print / Save as PDF**. Its QR code points to `/guest` on the address used to open the card by default. If that address is loopback-only or differs from the one guests use (for example, behind an HTTPS proxy), set `guest_url` to the complete guest guide URL. Use an absolute HTTP or HTTPS URL of at most 500 UTF-8 bytes, with no credentials. Guests must be able to reach the URL on their own devices.

Every supplied schedule, contact, and maintenance suggestion is a placeholder. Confirm them before relying on the guide. Set `demo_content` to `false` only after replacing the sample details. The guest guide is intentionally readable without a login by anyone who can reach this server. Owner access is password-protected on the server, not just hidden in navigation.

## Local weather (optional)

The owner overview and guest guide show current conditions, today's high and low, and a three-day outlook from [Open-Meteo](https://open-meteo.com/). No API key is needed. In your **private** `house.json` (or the owner's House guide JSON editor when writable), set both `weather.latitude` and `weather.longitude` to numeric coordinates for a nearby town center. Use `weather.location_name` for an optional guest-visible label and `weather.units` for `fahrenheit` (default, with mph wind) or `celsius` (with km/h wind). Forecast dates use the house's `timezone`. The bundled example uses null coordinates and a fictional label; leave either coordinate unset or null to hide weather.

Non-blank `WEATHER_LATITUDE`, `WEATHER_LONGITUDE`, `WEATHER_LOCATION_NAME`, and `WEATHER_UNITS` override the corresponding JSON values. Set them in a private Compose `.env` or the native service environment, and recreate or restart the service after changing environment variables. Remove or clear any coordinate overrides as well if disabling weather.

Only the server contacts Open-Meteo, sending the configured coordinates and timezone. Coordinates are not included in guest or weather API responses; use approximate area coordinates and never commit a real house location. The server caches results in memory for 15 minutes. The guide loads without waiting for a refresh; a cold cache briefly shows a loading state. If Open-Meteo fails, the widget shows the last available forecast or a temporary-unavailability message without blocking the guide.

## Home inventory (owner only)

Open **Inventory** from the owner sidebar to track belongings by room, category, or tag. Set the quantity and optional purchase price per unit (USD). The totals count matching records and sum known unit prices multiplied by quantity; items without a price add no value. **Expiring warranties** shows warranties due today or within the next 30 days.

Open an item to upload, preview, download, or remove receipts, manuals, and warranty documents. Supported files are PDF, PNG, JPEG, and WebP, up to 10 MiB each. An optional reverse proxy must allow at least 11 MiB per request for these uploads. The tab and all inventory APIs, including attachment URLs, require an owner session. Never add real documents in the public repository.

CSV and JSON downloads contain the matching inventory records and attachment metadata, not the files themselves. For a complete backup, stop the service and back up the private `data/` directory (or the Docker `house-data` volume mounted at `/data`); items and attachment contents are stored together in `house.sqlite3`. Restarts keep changes and uploads. Two fictional examples are added only when inventory is initialized, so deleting them does not bring them back on restart.

## Keep household configuration private

Keep one copy of the app code and a separate private folder or private repository for your household files and homelab overrides. Only the examples belong in this codebase. To start with a folder next to the app:

```sh
mkdir -p ../house-private
cp config/house.example.json ../house-private/house.json
cp config/devices.example.json ../house-private/devices.json
CONFIG_DIR="$(cd ../house-private && pwd)" ./start.sh
```

For each file, the app looks first in `CONFIG_DIR`, then in the app checkout's `config/`, then uses its bundled example. A private directory may contain only one of the two files. An invalid file is reported rather than silently replaced by an example. Restart to select a newly added or removed file, or after changing the device inventory; edits to the selected house guide need only a refresh.

With Docker Compose, set `CONFIG_DIR` in your ignored `.env` to the **absolute host path** of the private folder. Compose mounts both the private folder and the checkout's `config/` read-only, so a missing private file still falls back to the checkout and then to the examples bundled in the image. The owner editor shows a read-only notice and still lets you export the guide. Edit the file on the host, then refresh; restart the app if you added a new override. Keep any additional homelab files in the private checkout and use them from your deployment tooling, not the app codebase. Keep `.env`, passwords, and session secrets out of both repositories.

### Replace the local owner password

Stop the server with Ctrl+C. In the repository directory, run the following in Bash (run `bash` first if you use another shell). It prompts without echoing your password or putting it in shell history:

```bash
(
  IFS= read -r -s -p 'New owner password: ' OWNER_PASSWORD
  printf '\n'
  [ -n "$OWNER_PASSWORD" ] || { echo 'Enter a non-empty password.'; exit 1; }
  export OWNER_PASSWORD
  ./start.sh
)
```

Choose a unique password, then sign out or open a private browser window and sign in at **http://127.0.0.1:8765/owner** to test it. Repeat the command at each restart: plain `./start.sh` without `OWNER_PASSWORD` restores the demo password, and the shell runner does not read `.env`. This is still the loopback-only demo with mock devices. Changing the password does not invalidate existing browser sessions; to revoke them on a local demo using the automatic session key, stop the server and remove `data/session.key` before restarting. Never put the password in `config/house.json`.

## Later: homelab / LAN / Tailscale

Do this **after** trying the local demo. Docker Engine with Compose is the easiest reproducible deployment:

1. Copy `.env.example` to `.env` and keep `DEMO_MODE=false`. Generate `SESSION_SECRET` with `openssl rand -hex 32` and keep it stable across restarts. Set a unique `OWNER_PASSWORD` (at least 12 characters, not the demo password) unless you want to use only Cloudflare Access as described below. If either value contains a dollar sign, single-quote the whole value (for example, `OWNER_PASSWORD='example-with-$dollar'`); Compose interpolates unquoted `$VAR` references. Compose loads `.env` automatically; keep it private and never commit it.
2. Set `CONFIG_DIR` to your private folder as described above. Keep `BIND_IP=127.0.0.1` (and optionally change `PORT` in `.env`, default `8765`). Run `docker compose up --build -d` and test on the host at `http://127.0.0.1:8765`. Containers run as an unprivileged user, restart automatically, and keep state in the `house-data` volume. Edit the mounted `house.json` and refresh without rebuilding, including after atomic editor saves. The container user (UID 10001) needs the directory to be searchable and both JSON files to be readable (normally modes 755 and 644 from git).
3. Before signing in from another device, use one of the HTTPS paths below. For either path, leave `BIND_IP=127.0.0.1`, set `COOKIE_SECURE=true` in `.env`, and apply it with `docker compose up -d`. Leave it false only for HTTP loopback testing. Some browsers treat `http://127.0.0.1` specially and accept Secure cookies there, so a working loopback sign-in does not mean LAN HTTP sign-in will work. Never send the owner password over plain LAN HTTP or expose the service directly to the public internet.

**LAN HTTPS:** Run Caddy on the same host as Docker. Example Caddyfile:

```caddyfile
house.home.arpa {
    tls internal
    reverse_proxy 127.0.0.1:8765
}
```

Point `house.home.arpa` at the host's LAN IP in local DNS (or in each client's hosts file). Install Caddy's local CA root certificate as a trusted certificate on each LAN device, then open `https://house.home.arpa`. Keep the proxy reachable only from your LAN.

**Tailscale Serve:** On a host already joined to your tailnet, run `tailscale serve --bg http://127.0.0.1:8765` and open the private HTTPS URL it prints. You may need to enable HTTPS for your tailnet. Restrict access with Tailscale policies; don't use Tailscale Funnel. If you set `PORT=8080`, run `tailscale serve --bg http://127.0.0.1:8080` instead (or use `127.0.0.1:8080` in the Caddyfile above).

For non-Docker deployment, set `DEMO_MODE=false`, `SESSION_SECRET`, and `OWNER_PASSWORD` or the Cloudflare Access settings below; optionally also set `CONFIG_DIR`, `PORT` (default 8765), and `DATA_DIR`. Then run `./start.sh` under your service manager. Keep the default loopback `HOST` and use the same HTTPS proxy/Serve approach above. The shell runner does **not** read `.env`; export those variables first. Network mode fails closed if credentials are missing. Device backend selection is independent of demo mode. Network access and homelab/Tailscale routing need verification on the actual host after the move.

### Optional Cloudflare Access owner sign-in

1. In Cloudflare Zero Trust, create a self-hosted Access application for the owner hostname (for example, `https://house.example.com`) behind a Cloudflare Tunnel. Enable Google as a login method and restrict the Allow policy to the owners' Google email addresses. Protect the entire hostname, including the API and static assets; do not publish the origin directly.
2. In the private `.env` (or native service environment), set all three values below. Replace the fictional team URL with your actual Access team origin (`https://<team>.cloudflareaccess.com`, not the owner hostname), use the application's Audience tag, and list only your owners' emails.

   ```dotenv
   CF_ACCESS_TEAM_DOMAIN=https://access.example.com
   CF_ACCESS_AUD=your-access-application-audience-tag
   CF_ACCESS_OWNER_EMAILS=owner@example.com,co-owner@example.com
   COOKIE_SECURE=true
   ```

3. Recreate the service and open the Access-protected hostname. After Google sign-in, the app verifies the signed Access JWT on each owner request and shows the owner's email instead of prompting for a password. All three settings must be present; a blank allowlist authorizes nobody. Sign out clears the local browser session and opens Cloudflare Access logout on the same hostname.

Keep `OWNER_PASSWORD` set for emergency access over Tailscale Serve or localhost, or leave it blank to disable password sign-in. The owner browser still needs CSRF protection for changes; Shortcuts still uses its own bearer token and should use a private route rather than the Access-protected hostname.

### Guest invite codes and guest-only listener

To switch an existing deployment to invite-only access, set `GUEST_ACCESS_MODE=invite` and remove or clear `GUEST_PASSCODE` in the private Compose `.env`, then re-create the service with `docker compose up --build -d`. For native installs, set the same variables in the service environment and restart. This locks the guide immediately, even before the first invite exists. The existing SQLite database is upgraded in place. Keep the same `SESSION_SECRET` across restarts: rotating it invalidates guest cookies and makes existing invite codes unusable.

In **Owner space → Connections → Guest Invites**, create an invite with a label and expiry. Copy the code or link when it is shown; it won’t be shown again. Behind an HTTPS reverse proxy or on a separate guest hostname, set `GUEST_PUBLIC_URL=https://guest.example.com/guest` (using your guest-facing URL) in the private Compose `.env` or native service environment. Invite links use that URL first, then the private guide's `guest_url`, then the app's request address for local use. The app does not infer HTTPS from forwarded headers. A generated link carries its code in a URL fragment, which the unlock page removes before redeeming it by POST. Share links and codes privately; don’t put them in the guide, printable card or Git.

The guide at `/` and `/guest`, its `/api/guide` data, `GET /api/weather`, and the printable `/guest/card` require a guest unlock or an existing owner session. Guest access lasts up to 12 hours and ends as soon as an invite expires, is revoked, or is deleted; **Lock guest guide** clears the cookie on that browser. The owner and guest attempt limits are independent (10 attempts each per minute per process).

For legacy compatibility, leaving `GUEST_ACCESS_MODE` blank preserves the original behavior: the guide is open unless `GUEST_PASSCODE` is explicitly set. If you leave a passcode configured in invite mode, it remains a separate fallback that is not affected by invite revocation. Remove it to require invites exclusively. Changing or removing it and restarting invalidates passcode-based sessions.

For a separate guest-only LAN listener or Cloudflare Tunnel hostname, use HTTPS with `COOKIE_SECURE=true`. Route the public hostname through a guest-only reverse proxy, not directly to the app. Allow only:

| Method | Paths |
| --- | --- |
| GET, HEAD | `/`, `/guest`, `/guest/card`, `/api/guide`, `/api/session`, `/healthz`, `/static/*` |
| POST | `/api/guest/unlock`, `/api/guest/lock` |

`GET /api/session` lets the guide initialize; it is not a login endpoint. The widget uses the weather payload embedded in `/api/guide`, so existing nginx allowlists need no changes. If a guest-facing API client needs standalone weather, add only exact-path `GET` and `HEAD` access to `/api/weather` (the same guest gate still applies). Deny everything else (including `/owner`, `/api/login`, `/api/logout`, `/api/guest/invites` and its subpaths, and all other owner and Shortcuts APIs) with 403. Keep owner sign-in on a separate private Tailscale HTTPS or Access-protected hostname. Do not cache guest pages or API responses at the proxy or tunnel. Before sharing the URL, verify the invite prompt and one-tap link, and confirm owner routes are blocked on the guest hostname.

### Backups and operations

**Upgrade:** Back up first. From the checkout, run `git pull && docker compose up --build -d`. Compose names the volume `<project>_house-data`, using the checkout directory name by default. Renaming the directory without setting `COMPOSE_PROJECT_NAME` attaches a new empty volume. If you move or rename an existing checkout on the same host, set `COMPOSE_PROJECT_NAME` in `.env` to the existing project's name before starting it. `docker compose down` keeps the volume; `docker compose down -v` deletes it.

**Back up:** Run from the checkout. Set `active_config_dir` to the host directory named by your Compose `CONFIG_DIR`, or leave it as `./config` if unset. For each JSON file, the backup copies the private override if present, otherwise the checkout override if present. This stops the app before reading SQLite, saves the volume and deployment files outside the checkout, and attempts to restart the app even if the backup fails. Only use the backup if the commands succeed. Keep it private: it contains `.env` credentials.

```sh
backup_dir="$HOME/house-backup-$(date +%Y%m%d-%H%M%S)"
active_config_dir=./config
(
  set -eu
  umask 077
  mkdir "$backup_dir"
  docker compose stop house
  trap 'docker compose start house' EXIT
  cp .env "$backup_dir/"
  for file in house.json devices.json; do
    if [ -f "$active_config_dir/$file" ]; then
      cp "$active_config_dir/$file" "$backup_dir/"
    elif [ -f "./config/$file" ]; then
      cp "./config/$file" "$backup_dir/"
    fi
  done
  docker compose run --rm --no-deps -T --user 0:0 --entrypoint tar house \
    --numeric-owner -czf - -C /data . > "$backup_dir/house-data.tar.gz"
)
```

**Restore:** Use a fresh checkout with an empty Compose volume. Replace the backup path below with the directory from the backup step and set `active_config_dir` to match the restored `.env` (update `CONFIG_DIR` there if the host path changed). Both backed-up overrides are restored into that directory, even if one originally came from the checkout. The restored JSON files are owner-only. The ownership command assumes a native Linux Docker Engine without UID remapping; on other Docker setups, use the equivalent host ownership or file-sharing permissions for the container user. On Linux, editing or backing up those files afterward requires access as their owner or an administrator. Volume extraction preserves numeric ownership and permissions and refuses to overwrite a non-empty volume.

```sh
backup_dir="$HOME/house-backup-YYYYMMDD-HHMMSS"
active_config_dir=./config
(
  set -eu
  umask 077
  cp "$backup_dir/.env" .env
  chmod 600 .env
  mkdir -p -m 755 "$active_config_dir"
  for file in house.json devices.json; do
    if [ -f "$backup_dir/$file" ]; then
      cp "$backup_dir/$file" "$active_config_dir/$file"
      chmod 600 "$active_config_dir/$file"
      sudo chown 10001 "$active_config_dir/$file"
    fi
  done
  docker compose run --build --rm --no-deps -T --user 0:0 --entrypoint sh house -ec '
    if [ -n "$(ls -A /data)" ]; then
      echo "Restore requires an empty house-data volume." >&2
      exit 1
    fi
    exec tar --numeric-owner -xzpf - -C /data
  ' < "$backup_dir/house-data.tar.gz"
  docker compose up -d
)
```

For a non-Docker deployment, stop the service before backing up the data directory, deployment environment secrets, and your custom configuration files.

Changing the session secret invalidates password and guest sessions, which expire after 12 hours. It does not revoke Cloudflare Access JWTs; manage Access sessions and revoke credentials in Cloudflare. `/healthz` is available for local monitoring. Owner login attempts are globally limited to 10 per minute per process, so this small single-owner app should run as one process; a burst of incorrect owner passwords can temporarily delay sign-in. Owner passwords are hashed in process memory. Cookies are signed, HTTP-only, and SameSite Strict; owner browser writes require a session-bound CSRF token. Guest preview does not sign out the owner. Local sign-out clears the current browser's cookie; it is not server-side revocation of a copied/stolen cookie. If a local app cookie is compromised, rotate `SESSION_SECRET` and restart the service.

## Customize the mock devices

To try the controls with your own device names and rooms, copy the example from the repository directory:

```sh
cp config/devices.example.json config/devices.json
```

Edit `config/devices.json` to add, remove, reorder, or rename devices. Each entry needs a unique `id` (lowercase letters, digits, and hyphens, for example `hall-lamp`), a display `name`, a `room`, and a `kind` of `light`, `climate`, or `fan`. Use the room name `Outside` for lights the Good morning scene should leave off. Keep the same ID and kind when renaming or moving a device to keep its saved settings.

Unlike the guest guide, the device list is read at startup. Save the file, stop the server with Ctrl+C, then restart it as before and refresh **Owner space**. If startup reports a device configuration error, fix the indicated entry and restart again. Remove `config/devices.json` to go back to the default inventory. Back up your custom file if you want to keep it. Optional Home Assistant entity mappings are ignored in mock mode; no hardware credentials or addresses go in this file.

## Connect Home Assistant

1. In Home Assistant, create a **Long-Lived Access Token** in your user profile. Set `HA_URL` to the Home Assistant base URL (for example, `https://ha.example.org`, without `/api`) and `HA_TOKEN` to that token. Both must be set to enable the integration. Use a trusted HTTPS endpoint where possible and a unique homepage owner password before connecting real hardware. The homepage server/container must be able to reach this URL; to use the quick link, the owner’s browser needs to be able to reach it too.
2. For Compose, set the variables in your untracked `.env` and re-create the container with `docker compose up --build -d`. For native installs, set them in your service manager or export them in the shell before running `./start.sh` (including Git Bash on Windows). Never put the token in JSON, the browser, screenshots, or Git.
3. Copy `config/devices.example.json` to `devices.json` in your private `CONFIG_DIR` (or to the ignored `config/devices.json`). Replace the example `entity_id` values with your own from **Developer tools → States**. Only explicitly mapped entries appear in the Home Assistant dashboard; the bundled example is never used to control hardware. Restart after changing mappings.

| Entry kind | Home Assistant entity | Controls |
| --- | --- | --- |
| `light` | `light.*` | On/off and brightness if supported |
| `climate` | `climate.*` | Supported HVAC modes and a single target where supported, in Home Assistant’s temperature unit |
| `fan` | `fan.*` or `switch.*` | On/off, plus speed for variable-speed fans |
| `plug` | `switch.*` | On/off only; also supports the per-device toggle in iOS Shortcuts |
| `scene` | `scene.*` | Assign the ID `morning`, `evening`, or `away` to map the corresponding Quick Scene button; its behavior comes from Home Assistant |

For example, map `switch.example_smart_plug` as kind `plug`. With no Home Assistant connection configured, plug entries in your private devices file are simulated locally.

In **Owner space → Connections**, check the active backend, recheck its connection, or open Home Assistant. An unavailable Home Assistant pauses live controls without falling back to mock data. If only a mapped device is missing or unavailable, its card has no controls. Guest sessions cannot read backend details or control devices. To go back to independent mock devices, remove either HA environment variable and restart.

## Run automations from iOS Shortcuts

The Shortcuts API is off by default. To enable it, generate a unique token with `openssl rand -hex 32`. Set `API_TOKEN` in your private Compose `.env` and re-create the container (`docker compose up --build -d`), or export it in the native service environment and restart. Do not reuse your owner password or Home Assistant token. Keep the token out of Git, URLs, screenshots, and shared Shortcuts. To revoke access, remove or replace the token and restart.

Use the private Tailscale HTTPS URL on your iPhone, with Tailscale connected. Keep the guest-facing LAN listener configured to block `/api/*` owner and Shortcuts routes, and do not publish these routes to the Internet. Open **Owner space → Connections → iOS Shortcuts** through that same HTTPS URL. The setup card shows whether the token is configured and lets you copy URLs and example bodies based on the current origin; it never displays the token.

1. Create a shortcut in Apple Shortcuts and add **Get Contents of URL**. Paste a URL from the card.
2. Set the method to **POST** and add an **Authorization** header with `Bearer YOUR_API_TOKEN`, replacing the fictional placeholder with your own token. Select **JSON** for the request body and add the fields shown in the example. A scene needs no body. To get a notification, extract the response’s `message` and pass it to **Show Notification**.
3. Add a **Shortcuts** widget on the Home Screen, or add a Shortcuts control to the Lock Screen where supported, and select the shortcut you created.

| Method and path | Request body |
| --- | --- |
| `GET /api/shortcuts/status` | None; lists room names, their light IDs, device IDs, and scene IDs |
| `POST /api/shortcuts/rooms/Living%20room/lights` | `{"action":"toggle"}`; use the URL-encoded room name or copy the room URL from the card |
| `POST /api/shortcuts/devices/living-lamp` | `{"action":"on","brightness":50}` |
| `POST /api/shortcuts/scenes/evening` | None (or `{}`) |

For example, using a fictional host and a token already set in your shell:

```sh
curl 'https://house.example.org/api/shortcuts/rooms/Living%20room/lights' \
  -H "Authorization: Bearer $API_TOKEN" \
  -H 'Content-Type: application/json' \
  --data '{"action":"off"}'
```

Device and room actions accept `on`, `off`, and `toggle`. Room toggle switches all the room’s lights off if any are on, or turns them all on otherwise. Optional brightness is a whole number from 0 to 100 (0 turns off; positive values apply to dimmable lights when turning on). For a thermostat, optional `target` uses the backend’s temperature unit and supported range. Commands use the same mock or mapped Home Assistant devices as the owner workspace. Every Shortcuts route requires the bearer token even when an owner is signed in; missing, invalid, or disabled credentials return HTTP 401. Browser writes still require the session’s CSRF token.

## Connect Homelab Vantage

The owner-only **Homelab** tab shows Raspberry Pi system stats, hosted services, Docker containers, Tailscale peers and Serve routes, backups, and alerts from [Homelab Vantage](https://github.com/Gaskin-Robbins/homelab-vantage). **Connections** shows its availability. Open either tab to read the latest snapshot and use **Refresh** on the Homelab tab to check again.

- Set `VANTAGE_URL` to an HTTP(S) base URL the homepage server or Docker container can reach, for example `http://vantage-backend.example.com:8095`. Do not include `/api/summary` in the URL.
- Optionally set `VANTAGE_PUBLIC_URL` to the address the owner's browser can reach, for example `https://vantage.example.com`. **Open Homelab Vantage** falls back to `VANTAGE_URL` if this setting is omitted.
- In Compose, put actual addresses in your ignored local `.env` and re-create the container. On native installs, export the variables or set them in your service manager before restarting. Keep private addresses out of Git and keep Vantage on a trusted private network.

Leave `VANTAGE_URL` unset to keep the integration disconnected. Flask makes read-only requests to `GET /api/summary` and, if needed, `GET /api/alerts`; it does not need or send a Vantage token. A slow or unavailable endpoint does not block the rest of the owner workspace. Guests cannot see the tab or access its data.

## Connect Healthchecks and ntfy

The optional **Healthchecks & Alerts** section in **Homelab** shows check states and up to 10 recent ntfy messages from the past 72 hours. **Connections** shows each integration’s status. Both tabs and `GET /api/monitoring/status` are owner-only, whether the owner signs in locally or through Cloudflare Access; no monitoring data is included in the guest guide.

| Environment variable | Purpose |
| --- | --- |
| `HEALTHCHECKS_URL` | Server-reachable base URL, e.g. `https://checks-backend.example.com`. |
| `HEALTHCHECKS_API_KEY` | Optional read-only Healthchecks API key. With a base URL and key, the server reads `/api/v3/checks/`. |
| `HEALTHCHECKS_PUBLIC_URL` | Browser-reachable link override, e.g. `https://checks.example.com`. A public URL alone, or a base URL without a key, shows a link without check data. |
| `NTFY_URL` | Server-reachable base URL, e.g. `https://notify-backend.example.com`. |
| `NTFY_TOPIC` | Topic to poll, e.g. `example-alerts`. Set both the URL and topic to show messages. |
| `NTFY_TOKEN` | Optional bearer token with permission to read the monitoring topic and publish to the reminder topic if using reminders. |
| `NTFY_PUBLIC_URL` | Browser-reachable link override, e.g. `https://notify.example.com`. If omitted, the link uses `NTFY_URL`. |

Put actual settings in your ignored local `.env` and re-create the Compose container, or export them before restarting a native install. Keep private URLs, topics, and credentials out of Git. The server sends credentials only to the configured upstream, uses short timeouts, and caches each result in memory for 30 seconds. Unavailable services are reported separately. Leave the URLs unset to keep the section hidden in Homelab.

### Get push reminders for House to-dos

Add a due date to a **House to-do** (for example, replacing your HVAC or water filter), then subscribe to the reminder topic in your ntfy app. Use a private, access-controlled topic: reminders include the to-do title, due date, and any notes. The owner-only **House to-dos** page shows reminder status and has a **Send test alert** button to verify delivery.

Reminders reuse `NTFY_URL` and, if needed, `NTFY_TOKEN` with publish permission. With a valid URL and topic, automatic checks run at startup and then at the configured interval. They use the house's local date and alert only for open items due today or earlier. A successful alert is recorded in SQLite for that to-do and due date, so later checks don't repeat it. Failed sends are retried on the next check while the to-do is still due and open. Completing a repeating to-do advances its due date, which can trigger a new alert when that cycle comes due.

| Environment variable | Purpose |
| --- | --- |
| `NTFY_REMINDERS_TOPIC` | Optional separate topic, e.g. `example-house-reminders`. Falls back to `NTFY_TOPIC` when unset. Use 1–64 letters, digits, underscores, or hyphens. |
| `NTFY_REMINDERS_ENABLED` | Defaults to `true`. Set to `false`, `0`, or `no` to stop automatic checks without disabling test alerts or manual checks. |
| `NTFY_REMINDERS_INTERVAL_MINUTES` | Time between checks, default `60`; values are limited to 5–1440 minutes. |

With no valid URL and topic, no reminder is sent. Set actual values in your ignored local `.env` for Compose, or export them for a native install, then restart or re-create the app.

## Connect HortusFox

The optional **Plant care** card on the owner dashboard shows up to 10 open HortusFox tasks, with their descriptions and due dates when available. **Connections** shows the integration’s status. Leave both URLs unset to hide it.

| Environment variable | Purpose |
| --- | --- |
| `HORTUSFOX_URL` | Server-reachable HTTP(S) base URL, e.g. `https://plants-backend.example.com`. Do not include the API path or query. |
| `HORTUSFOX_API_KEY` | Optional HortusFox API key. Use a non-admin key and keep it in an ignored local `.env`. Without it, or if HortusFox is unavailable, the card still shows the link. |
| `HORTUSFOX_PUBLIC_URL` | Browser-reachable link, e.g. `https://plants.example.com`. On the owner dashboard it defaults to `HORTUSFOX_URL`; the guest guide never uses the backend URL as a fallback. |
| `HORTUSFOX_GUEST_ENABLED` | Defaults to `false`. Set to `true` to share the read-only **Plant-sitter care** section with everyone who can open the guest guide. |

Flask reads `GET /api/tasks/fetch` and caches the result for 30 seconds. HortusFox requires the key in the server-to-server query string; avoid logging those query strings on the HortusFox server or proxy. The homepage never sends the key to browsers or offers controls to change or complete tasks. Review task titles and descriptions before enabling guest sharing; they are visible as care notes. The guest section uses the existing `/api/guide` response, so the guest proxy allowlist needs no changes. Do not expose the owner-only `/api/hortusfox/status` through the guest proxy. Restart the app or recreate the Compose container after changing settings.

## Connect Baby Buddy

The optional **Baby Buddy** section on the owner dashboard shows the three most recent feedings, sleep entries, and diaper changes, plus up to 20 active timers. **Connections** shows its status. The summary and links are owner-only and are never included in the guest guide.

| Environment variable | Purpose |
| --- | --- |
| `BABYBUDDY_URL` | Server-reachable base URL, e.g. `https://babybuddy-backend.example.com`, without the trailing `/api/`. |
| `BABYBUDDY_API_KEY` | Optional Baby Buddy API token. Use an account with only the permissions needed to view children, feedings, sleep, changes, and timers. |
| `BABYBUDDY_PUBLIC_URL` | Browser-reachable address for **Open Baby Buddy**, e.g. `https://babybuddy.example.com`. Defaults to `BABYBUDDY_URL`. |

Set these in the ignored local `.env` and re-create the Compose container, or export them before restarting a native install. Keep actual addresses, tokens, and child data out of Git. The server makes read-only requests to Baby Buddy with `Authorization: Token <key>` and caches the result in memory for 30 seconds. Without a key or when the service is unavailable, the dashboard and Connections still offer an **Open Baby Buddy** link. Leave both URLs unset to hide the integration.

## Add owner service links

The owner dashboard's **Homelab → Services** section links to apps the owner's browser can reach. Configure any of these optional variables:

| Environment variable | Example |
| --- | --- |
| `NUTRITRACE_PUBLIC_URL` | `https://nutrition.example.com` |
| `WGER_PUBLIC_URL` | `https://fitness.example.com` |
| `CRONICLE_PUBLIC_URL` | `https://jobs.example.com` |
| `MEALIE_PUBLIC_URL` | `https://meals.example.com` |

To add other links, put an optional `owner_services` list alongside the existing fields in your private `house.json`:

```json
{
  "owner_services": [
    {"name": "Example service", "url": "https://service.example.com", "description": "An optional note."}
  ]
}
```

Custom links appear after the configured environment links, in list order. Each entry requires a non-empty name and an absolute HTTP(S) URL without credentials; invalid entries and URLs are skipped. With no valid links, the entire section is hidden. Links are never sent to the guest guide or `/api/guide`, even when an owner previews the guest view. The homepage does not contact these services; each service still needs its own access controls.

Keep real URLs in your ignored local `.env` or private configuration directory, not in Git. Re-create the Compose container after changing environment variables; on a native install, export the variables before restarting. Refresh Homelab after editing an existing private `house.json`.

### Development and checks

After the first startup installs dependencies:

```sh
.venv/bin/python -m unittest discover -s tests -v
# Optional JavaScript syntax check, requires Node:
node --check static/app.js
```

On Windows Git Bash, replace `.venv/bin/python` with `.venv/Scripts/python.exe`.

Tests cover guest/owner permissions, login/CSRF/logout, input validation, persistence across app instances, scene behavior, rate limiting, and production configuration. GitHub Actions repeats tests and JavaScript syntax checks and checks for private config files, likely personal details, and secrets. Pattern checks do not detect all personal information (including arbitrary names); review diffs before committing and use a GitHub noreply email for public commits. The UI uses plain HTML/CSS/JavaScript; Flask serves a same-origin JSON API through Waitress. No pre-commit hooks are configured.
