# Ubiquiti mFi in-wall dimmer for Home Assistant

Controls the discontinued Ubiquiti mFi in-wall switch/dimmer (mFi-LD) from Home
Assistant, over your own network. It works with the switch's original firmware.
Nothing is installed on the switch, and the old mFi controller software isn't needed.

You get:

- A light, with a brightness slider while the switch is in dimmer mode.
- A power sensor, in watts.
- A **Mode** setting on the device page, to change between dimming and plain on/off.

Turning the light on or off outside Home Assistant shows up within a second or two.
A brightness change can take about ten seconds.

## Install

You need Home Assistant 2026.10 or newer, and a switch that is already on your Wi-Fi.

[![Open this repository in Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=brettfire&repository=ha-mfi-dimmer&category=integration)

Or add it by hand. On Home Assistant 2026.11 and newer:

1. Go to **Settings > Marketplace** and select **Add from link**.
2. Enter `https://github.com/brettfire/ha-mfi-dimmer` and select **Add**. Home Assistant
   asks you to connect a GitHub account if you haven't already.
3. Open the repository's page there and install it. Restart if Home Assistant asks.

On 2026.10 with HACS, add the same link under **Custom repositories** with the type
**Integration**.

Then go to **Settings > Devices & services > Add integration**, search for "mFi", and
enter the switch's address and login. The username is normally `ubnt`.

## Good to know

- Only use dimmer mode with a light that can be dimmed. Use on/off mode for anything
  else, such as a fan or an outlet. Changing the mode makes the light blink.
- Give the switch a fixed address in your router. If the address or password changes,
  use **Reconfigure** on the integration.
- Home Assistant stores the switch's password in its own configuration, so its backups
  contain it.
- The switch only supports old, weak encryption. Keep it on a network you trust, and
  don't expose it to the internet.
- The switch's own software occasionally undoes a change right after it is made. The
  integration checks each of its commands 0.3 seconds later and repeats it if needed.

## Tested with

One mFi-LD on firmware 2.1.8. Other mFi devices, such as the mPower strips and mFi
outlets, are not supported; setup refuses devices without a dimmer.

## Development

```bash
uv venv --python 3.14
uv pip install -r requirements_test.txt
.venv/bin/python -m pytest
```

The tests run against a simulated switch, so no hardware is needed.

This project is not affiliated with or endorsed by Ubiquiti.
