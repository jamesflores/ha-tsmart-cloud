"""Constants for the TSmart cloud integration."""
DOMAIN = "tsmart_cloud"

CONF_REFRESH_TOKEN = "refresh_token"
CONF_USER_ID = "user_id"
CONF_APP_ID = "app_id"
CONF_CLIENT_ID = "client_id"
CONF_THING_NAME = "thing_name"
CONF_IOT_HOST = "iot_host"

DEFAULT_CLIENT_ID = "83796488"
DEFAULT_THING_NAME = "DvizGwAAAAE"

ACCOUNT_BASE = "https://sg.hbr-cloud.com"
EDGE_BASE = "https://prod-edge-sgp.hbr-cloud.com"
REGION = "ap-southeast-1"
IOT_HOST = "a32nmtbulflf8i-ats.iot.ap-southeast-1.amazonaws.com"
APP_HEADERS = {"Content-Type": "application/json", "platform": "ios", "appVersion": "5.4.2"}

SCAN_INTERVAL_SECONDS = 60
ENERGY_SCAN_MINUTES = 15

# workMode values (PowerBay Gen III): 1 = ECO, 2 = Standard (the daily default),
# 3 = Turbo (from the manual's order; not yet seen). Others show as "mode_<n>".
WORK_MODES = {1: "eco", 2: "standard", 3: "turbo"}
