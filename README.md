# TSmart Hot Water (cloud) — Home Assistant integration

Unofficial integration for **PowerBay** heat pump water heaters (and possibly other heaters) controlled with the **TSmart** app.
It **reads** the heater from the TSmart cloud every 60 seconds (the app runs on TCL's IoT platform, which is why `hbr-cloud.com` and `tclid_` appear in the traffic). It is **read-only**: it never changes any setting on the heater (use the TSmart app for that).

> **Tested hardware:** so far this has only been tested on a **PowerBay 320L GEN III** heat pump
> water heater. Other heaters that use the TSmart app may work, but their modes and readings may
> differ. If you try it on another model, please open an issue saying which model and whether it worked.

It needs three things from your TSmart account, which you capture once from the app's own login using **Proxyman** on a Mac:

| What | Where it comes from |
|---|---|
| Account email | Your TSmart login |
| Refresh token | `refreshtoken` in the **account/login** response |
| App ID | `appId` in the **/v3/auth/refresh_tokens** request |

After setup, Home Assistant renews the tokens by itself. The refresh token lasts about a year and is replaced with a fresh one each time HA renews it.

---

## 1. Before you start: give your TSmart account a password

If you signed up to TSmart with **Google, Apple or Facebook**, add a password to the account first. Look in the app's account or profile settings for an option like "Set password" or "Change password". The wording varies between app versions.

- Your account then has a normal **email + password** login. Use that email in the Home Assistant form.
- If the social login ever stops working, or you need to log in again to capture a new refresh token, you can still get in with email and password.

The integration itself has been tested with an account that signed in with Google. The email in the form must be the **email on your TSmart account** (shown in the app's profile).

---

## 2. Install the TSmart app on your Mac

Proxyman can't see inside an app on your phone without extra setup, so the easiest way is to run the iPhone app **on the Mac**.

1. You need a Mac with Apple silicon (M1 or later).
2. Open the **App Store** on the Mac and search for **TSmart**.
3. Click the **iPhone & iPad Apps** tab in the results and install it.
4. Open it once, but **don't log in yet**. If it's already logged in, log out from its profile page.

(If TSmart doesn't appear under iPhone & iPad Apps on your Mac, you'll need to capture from an iPhone instead. Proxyman has an "iOS device" guide under **Certificate → Install Certificate on iOS**.)

---

## 3. Set up Proxyman

1. Download **Proxyman** from <https://proxyman.com> (the free version is enough) and open it.
2. Install its certificate: **Certificate → Install Certificate on this Mac…** → follow the prompts. Choose the automatic option and enter your Mac password when asked.
3. Make sure Proxyman is capturing. The top bar should show it is recording, and that the macOS proxy is on.
4. Turn on HTTPS decryption for TSmart's servers:
   - **Tools → SSL Proxying List…** → **+** → add `*.hbr-cloud.com`

---

## 4. Capture the login

1. In Proxyman, type `hbr-cloud` in the filter box so you only see TSmart traffic.
2. In the TSmart app, **log in** (email + password, or your social login).
3. Wait until the app shows your heater.

### Refresh token
- In Proxyman, find **`sg.hbr-cloud.com/account/login`** (a **POST**).
- Click it → **Response** → **Body**.
- Copy the value of **`refreshtoken`**: the long string between the quotes, without the quotes.
- (`token` is right next to it. You don't need it.)

### App ID
- Find **`/v3/auth/refresh_tokens`** (a POST to `prod-edge-sgp.hbr-cloud.com`).
- Click it → **Request** → **Body**.
- Copy the value of **`appId`**.

### Device ID (only if Home Assistant asks)
Usually the heater is found automatically. If Home Assistant asks for a **Device ID**, the easiest place to find it is the TSmart app itself:

- Open your **water heater** in the app → **More device information** → **Device ID** (for example `DvizGwAAAAE`).

Or from Proxyman: find **`prod-edge-sgp.hbr-cloud.com/v3/user/get_things`** (a POST) → **Response** → **Body**, and copy **`deviceId`** for your heater. If you have several devices, pick the one whose name matches the heater in the app.

### Then
- **Quit the TSmart app** (⌘Q) once you've copied the values, and don't log in or out of it again before setting up Home Assistant. A fresh login replaces the refresh token you just copied.
- Turn Proxyman off, or quit it. Leaving it on routes all your Mac's traffic through it.

> Not affiliated with PowerBay, TSmart or TCL. Use at your own risk.
>
> Treat the refresh token like a password: anyone who has it can sign in to your TSmart account and control your heater.
> Paste it only into Home Assistant.

---

## 5. Install the integration in Home Assistant

**With HACS (recommended)**
1. HACS → ⋮ (top right) → **Custom repositories**.
2. Repository: `https://github.com/jamesflores/ha-tsmart-cloud`, type **Integration** → Add.
3. Search HACS for **TSmart Hot Water (cloud)** → Download → restart Home Assistant.

**Manually**

**With File editor + Terminal & SSH add-ons**
1. File editor → folder icon → go to `/homeassistant` → upload icon → upload `tsmart_cloud.zip`.
2. Terminal:
   ```
   cd /homeassistant
   unzip -o tsmart_cloud.zip 'custom_components/*'
   rm tsmart_cloud.zip
   ```

**Or with the Samba share add-on:** copy the `custom_components/tsmart_cloud` folder into `config/custom_components/`.

Then restart Home Assistant (**Settings → System → ⋮ → Restart Home Assistant**).

---

## 6. Add it

**Settings → Devices & services → Add integration → "TSmart Hot Water (cloud)"**

1. Enter your **email**, the **refresh token** and the **App ID** → Submit.
2. If you have one heater, it's found automatically. If you're asked for a **Device ID**, copy it from the TSmart app: water heater → **More device information** → **Device ID**.

You get one device, **Hot Water Heat Pump**, with:

- **Water heater (display only):** tank temperature, setpoint, on/off, mode (*Eco*, *Standard*, *Turbo*; anything else shows as `mode_N`)
- **Set temperature**
- **Hot water remaining:** the app's hot water gauge as 0–100 %, with a battery-style icon (the raw 0–5 value is a diagnostic sensor)
- **Heating schedule:** the app's daily timer, e.g. `10:00–15:00`, or `Off` (attributes give start/end)
- **Energy today** and **Energy yesterday** (kWh): the heater's own figures from TSmart, updated every 15 minutes. *Energy today* can be added to Home Assistant's **Energy dashboard** as an individual device. Attribute `hourly_kwh` has the hour-by-hour figures.
- **Temperatures:** tank, tank top, tank bottom, air, evaporator fin, compressor exhaust, return air
- **Running states:** compressor, fan, electric booster, defrost, disinfect cycle, holiday mode, child lock, fault
- **Diagnostics:** Wi-Fi signal, expansion valve steps, raw mode number, error codes, electricity price stage

---

## Good to know

- **Don't reuse the same refresh token elsewhere.** Every renewal replaces it, so whichever program renews last "owns" it. Don't run the probe script (below) after setting up Home Assistant.
- **If TSmart stops accepting the token**, Home Assistant shows a **Re-authenticate** prompt. Repeat step 4 and paste the new refresh token.
- **Read-only by design.** The integration only reads the heater's cloud state; it has no code that writes to it.
- **Daily mode reset:** PowerBay Gen III heaters return to *Standard* mode after 24 hours in Eco or Turbo (per the manual), so expect the mode to change by itself.

---

## Power and energy data

**Without a plug:** the integration provides *Energy today* / *Energy yesterday*, the heater's own kWh figures (the same numbers the TSmart app shows). Add *Energy today* to the Energy dashboard for daily, monthly and yearly totals. These are hourly-resolution figures from the cloud, not live watts.

**With a plug (recommended if you want live watts or exact costs):** put an **energy-monitoring smart plug** on the heater's power supply (the author uses a Meross plug). Choose one rated for the heater's draw (check the label for the booster element's wattage), or use a monitoring device on the circuit instead. Never overload a plug.

On the author's heater the TSmart figures read about **25 % lower** than the plug: the plug measures everything at the wall (including ~2.5 W standby around the clock), while the heater appears to count only its own heating. Use the plug for cost, and the TSmart figure for comparison.

The plug gives you live **watts** and cumulative **kWh** in Home Assistant, and you can marry them up with this integration's data on a dashboard. For example:

- **Tank temperature vs heating power:** tank top/bottom from this integration, plus the plug's watts on a second axis. You can see the tank heat up while it draws power, and drop when hot water is used.
- **Status:** combine the integration's *Compressor*, *Electric booster* and *Defrosting* sensors with the plug's watts to show what it's doing and what it's costing.
- **Energy per day vs outside temperature:** the plug's kWh, compared with overnight lows.
- **Stored heat estimate:** from tank top and bottom temperatures and your tank size, an estimate of the heat in the tank (kWh), which you can compare with the plug's kWh.

The plug's kWh sensor can also be added to Home Assistant's **Energy dashboard** as an individual device.

---

## Optional: test from the Mac first (`tools/tsmart_probe.py`)

Use this script to check your values outside Home Assistant.

```
python3 -m venv ~/tsmart && source ~/tsmart/bin/activate
pip install requests boto3
python3 tools/tsmart_probe.py          # first run creates tsmart_config.json
```

1. Fill in `username` (email), `user_id` (the 15-digit `username` value in the login response), `app_id`, and `thing_name` (the `deviceId`).
2. Run it again and paste the refresh token when asked.

It prints the heater's readings and saves the **renewed** refresh token in `tsmart_config.json`. If you then set up Home Assistant, use that **new** token. The one you captured has been replaced.
