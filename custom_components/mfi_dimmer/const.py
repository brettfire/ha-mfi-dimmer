"""Constants for the mFi in-wall dimmer integration."""

from datetime import timedelta

DOMAIN = "mfi_dimmer"
CONF_HOST_KEY = "host_key"
DEFAULT_USERNAME = "ubnt"

# Presses on the wall switch are only visible by polling. One read is a single
# `cat` over an already-open connection.
SCAN_INTERVAL = timedelta(seconds=1)
RETRY_AFTER_SECONDS = 10

# The switch sometimes undoes a change within about 0.15 s. Checking this soon
# afterwards catches that without fighting someone at the wall switch.
CONFIRM_DELAY_SECONDS = 0.3
CONFIRM_ATTEMPTS = 3
