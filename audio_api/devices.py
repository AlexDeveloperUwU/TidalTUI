import logging
import sys
from typing import Any

import vlc

logger = logging.getLogger(__name__)


def list_output_devices(vlc_player: Any) -> list[tuple[str, str]]:
    """Return [(device_id, label), ...] for the platform's selectable outputs.

    Windows uses the MMDevice API because VLC's own enumeration hangs or
    crashes on many Windows systems. macOS and Linux use VLC's enumeration,
    which may be empty or partial depending on the audio output module.
    """
    if sys.platform == "win32":
        from audio_api.win32_devices import enumerate_audio_endpoints

        return enumerate_audio_endpoints()
    return _vlc_devices(vlc_player)


def _vlc_devices(vlc_player: Any) -> list[tuple[str, str]]:
    head = None
    try:
        head = vlc_player.audio_output_device_enum()
        devices: list[tuple[str, str]] = []
        node = head
        while node:
            entry = node.contents
            if entry.device:
                device_id = entry.device.decode("utf-8", "replace")
                label = (entry.description or entry.device).decode("utf-8", "replace")
                devices.append((device_id, label))
            node = entry.next
        return devices
    except Exception as e:
        logger.warning(f"VLC audio device enumeration failed: {e}")
        return []
    finally:
        if head:
            vlc.libvlc_audio_output_device_list_release(head)
