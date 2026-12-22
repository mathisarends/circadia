function syncLamps() {
  for (const [lamp, { room }] of [...lampModels])
    if (roomOf(lamp) !== room) {
      removeLampModel(lamp);
      removeLampMark(lamp);
    }
  for (const room of rooms)
    for (const lamp of room.lamps) {
      if (lampModels.has(lamp)) seatLamp(lamp);
      else {
        addLampModel(room, lamp);
        addLampMark(lamp);
      }
    }
}

function syncSensors() {
  for (const [sensor, { room }] of [...sensorModels])
    if (roomOf(sensor) !== room) {
      removeSensorModel(sensor);
      removeSensorMark(sensor);
    }
  for (const room of rooms)
    for (const sensor of room.sensors) {
      if (sensorModels.has(sensor)) seatSensor(sensor);
      else {
        addSensorModel(room, sensor);
        addSensorMark(sensor);
      }
    }
}

function syncDoors() {
  for (const door of [...doorModels.keys()])
    if (!doors.includes(door)) {
      removeDoorModel(door);
      removeDoorMark(door);
    }
  for (const door of doors) {
    if (doorModels.has(door)) seatDoor(door);
    else {
      addDoorModel(door);
      addDoorMark(door);
    }
  }
}

function syncScene() {
  for (const room of [...roomModels.keys()]) if (!rooms.includes(room)) removeRoomModel(room);
  for (const room of rooms) if (!roomModels.has(room)) createRoomModel(room);
  syncLamps();
  syncDoors();
  shapeAllRooms();
  syncSensors();
  for (const person of [resident, visitor]) keepPersonInRoom(person);
  updateSensorFields();
  wakeScene();
}
