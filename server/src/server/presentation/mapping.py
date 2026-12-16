"""Translate between the domain and the contracts, so neither has to know the other."""

from circadia.status import RoomStatus
from server.application import home_view
from server.domain import floorplan, status
from server.presentation import contracts


def room_of(room: contracts.FloorplanRoom) -> floorplan.FloorplanRoom:
    return floorplan.FloorplanRoom(
        id=room.id,
        name=room.name,
        outline=tuple(floorplan.Point(point.x, point.y) for point in room.outline),
        devices=tuple(_device_of(device) for device in room.devices),
        corridor=room.corridor,
        extra=room.extra,
    )


def floorplan_room(room: floorplan.FloorplanRoom) -> contracts.FloorplanRoom:
    return contracts.FloorplanRoom(
        id=room.id,
        name=room.name,
        outline=[contracts.Point(x=point.x, y=point.y) for point in room.outline],
        devices=[_device(device) for device in room.devices],
        corridor=room.corridor,
        extra=room.extra,
    )


def snapshot(view: home_view.Snapshot) -> contracts.Snapshot:
    return contracts.Snapshot(
        seq=view.seq,
        rooms=[_room_view(room) for room in view.rooms],
        floorplan=[floorplan_room(room) for room in view.floorplan.rooms],
    )


def change(update: home_view.Change) -> contracts.Change:
    match update:
        case home_view.LampChanged(seq=seq, room=room, lamp=lamp, status=lamp_status):
            return contracts.LampChanged(
                seq=seq, room=room, lamp=lamp, status=_lamp_status(lamp_status)
            )
        case home_view.SensorChanged(seq=seq, room=room, sensor=sensor, status=sensor_status):
            return contracts.SensorChanged(
                seq=seq, room=room, sensor=sensor, status=_sensor_status(sensor_status)
            )
        case home_view.RoomChanged(seq=seq, room=room, status=room_status):
            return contracts.RoomChanged(seq=seq, room=room, status=_room_status(room_status))
        case home_view.FloorplanChanged(seq=seq, room=room):
            return contracts.FloorplanChanged(seq=seq, room=floorplan_room(room))
        case home_view.FloorplanRemoved(seq=seq, room=room):
            return contracts.FloorplanRemoved(seq=seq, room=room)


def _device_of(device: contracts.PlacedLamp | contracts.PlacedSensor) -> floorplan.PlacedDevice:
    if isinstance(device, contracts.PlacedLamp):
        return floorplan.PlacedLamp(
            device.id,
            device.x,
            device.y,
            device.z,
            facing=device.facing,
            fixture=device.fixture,
        )
    return floorplan.PlacedSensor(device.id, device.x, device.y, device.z, facing=device.facing)


def _device(device: floorplan.PlacedDevice) -> contracts.PlacedLamp | contracts.PlacedSensor:
    if isinstance(device, floorplan.PlacedLamp):
        return contracts.PlacedLamp(
            id=device.id,
            x=device.x,
            y=device.y,
            z=device.z,
            facing=device.facing,
            fixture=device.fixture,
        )
    return contracts.PlacedSensor(
        id=device.id, x=device.x, y=device.y, z=device.z, facing=device.facing
    )


def _room_view(room: home_view.RoomSnapshot) -> contracts.RoomView:
    info = room.info
    return contracts.RoomView(
        id=info.id,
        name=info.name,
        scenes=list(info.scenes),
        modes=list(info.modes),
        lamps=[
            contracts.LampView(id=lamp, status=_lamp_status(room.lamps[lamp]))
            for lamp in info.lamps
        ],
        sensors=[
            contracts.SensorView(
                id=sensor.id,
                detects=sensor.detects,
                status=_sensor_status(room.sensors[sensor.id]),
            )
            for sensor in info.sensors
        ],
        status=None if room.status is None else _room_status(room.status),
    )


def _lamp_status(lamp: status.LampStatus) -> contracts.LampStatus:
    return contracts.LampStatus(
        on=lamp.on,
        brightness=lamp.brightness,
        kelvin=lamp.kelvin,
        color=lamp.color,
        reachable=lamp.reachable,
    )


def _sensor_status(sensor: status.SensorStatus) -> contracts.SensorStatus:
    return contracts.SensorStatus(
        online=sensor.online,
        active=sensor.active,
        lux=sensor.lux,
        battery=sensor.battery,
        reported_at=sensor.reported_at,
    )


def _room_status(room: RoomStatus) -> contracts.RoomStatus:
    upcoming = room.next_change
    return contracts.RoomStatus(
        reason=room.reason,
        observed_at=room.observed_at,
        occupied=room.occupied,
        light_on=room.light_on,
        scene=room.scene,
        mode=room.mode,
        lux=room.lux,
        manual_override=room.manual_override,
        off_at=room.off_at,
        automatic_scenes_paused_until=room.automatic_scenes_paused_until,
        active_sensors=list(room.active_sensors),
        unreachable_lamps=sorted(room.unreachable_lamps),
        next_change=None
        if upcoming is None
        else contracts.ScheduledChange(at=upcoming.at, scene=upcoming.scene),
    )
