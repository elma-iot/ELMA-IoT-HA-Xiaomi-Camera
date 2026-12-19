"""Group camera and diagnostic entities by stable physical device identity."""

from typing import Self

from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ElmaConfigEntry, ElmaCoordinator


def camera_device(camera) -> DeviceInfo:
    """Use identical registry metadata across all account-backed platforms."""
    return DeviceInfo(
        identifiers={(DOMAIN, camera.identity)},
        name=camera.name,
        manufacturer="Xiaomi",
        model=camera.peer.model,
        sw_version=camera.peer.firmware,
    )


class ElmaEntity(CoordinatorEntity[ElmaCoordinator]):
    """Use only the stable, hashed identity for registry identifiers."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_has_entity_name = True

    @classmethod
    def for_entry(cls, entry: ElmaConfigEntry) -> list[Self]:
        """One per enrolled camera, preserving earlier single-camera entries."""
        if "account" in entry.data:
            return [
                cls(camera.coordinator, camera.identity, camera_device(camera))
                for camera in entry.runtime_data.cameras
            ]
        identity = entry.unique_id
        if not identity:
            raise ValueError("Missing device identity")
        device = DeviceInfo(identifiers={(DOMAIN, identity)}, name=entry.data["name"])
        return [cls(entry.runtime_data, identity, device)]

    def __init__(
        self, coordinator: ElmaCoordinator, identity: str, device: DeviceInfo
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{identity}_{self._attr_translation_key}"
        self._attr_device_info = device
