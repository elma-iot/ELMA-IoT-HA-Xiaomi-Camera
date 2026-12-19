"""Shared names for ELMA-IoT Xiaomi Camera."""

DOMAIN = "elma_xiaomi_camera"
MAX_CAMERAS = 32
DEFAULT_INTERVAL = 120
TITLE = "ELMA-IoT Xiaomi Camera"
DEFAULT_QUALITY = 2
VERIFIED_PROFILES = (2, 3)
MODEL_PROFILES = {
    "isa.camera.700sa": VERIFIED_PROFILES,
    "chuangmi.camera.029a02": (1, 2),
    "xiaomi.camera.c01a01": (3,),
}
DEFAULT_PLAYBACK = "mjpeg"
DEFAULT_AUDIO = False
DEFAULT_FPS = 8
