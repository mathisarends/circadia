const SENSOR_HELPERS = `
  window.inspect = (id) => {
    const sensor = deviceById(id);
    const room = roomOf(sensor);
    const { field, wallPiece } = sensorModels.get(sensor);
    const lens = lensOf(sensor);
    const numbers = field.geometry.attributes.position.array;
    const points = Array.from({ length: numbers.length / 3 }, (_, index) => [...numbers.slice(index * 3, index * 3 + 3)]);
    const floorPoints = points.filter(([, y]) => y < 0.05);
    const distances = floorPoints.map(([x, , z]) => Math.hypot(x - lens[0], z - lens[2]));
    const top = points.reduce((a, b) => (b[1] > a[1] ? b : a));
    return {
      height: sensor.y,
      nx: sensor.nx,
      lensGap: Math.hypot(top[0] - lens[0], top[1] - lens[1], top[2] - lens[2]),
      nearest: Math.min(...distances),
      farthest: Math.max(...distances),
      staysInside: floorPoints.length > 0 && points.every(([x, , z]) => contains(room, x, z)),
      hasWallPiece: wallPiece.visible,
      isShown: field.visible,
    };
  };
  1`;

export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, device, shot } = page;
    await js(SENSOR_HELPERS);
    const inspect = (id) => js(`inspect("${id}")`);
    const offsets = [];
    const dragSensor = async (id, goal, label) => {
      await page.dragTo(await device(id), goal, async () => {
        const [x, y] = await device(id);
        offsets.push(Math.round(Math.hypot(x - goal[0], y - goal[1])));
        await shot(label);
      });
    };
    check("vorn: Wandstück hinter dem Sensor", (await inspect("s1")).hasWallPiece);
    check("Feld sonst unsichtbar", !(await inspect("s1")).isShown);
    await page.hover(await device("s1"), 300);
    await shot("1-vorn");
    const start = await inspect("s1");
    check("Feld sichtbar beim Zeigen", start.isShown);
    check("beginnt an der Linse und bleibt im Raum", start.lensGap < 0.005 && start.staysInside, start);

    const [x, y] = await device("s1");
    await dragSensor("s1", [x + 4, y + 45], "2-tiefer");
    const lower = await inspect("s1");
    check("tiefer gehängt: Höhe ändert sich", lower.height < start.height - 0.2);
    check(
      "tiefer sieht er näher heran",
      lower.nearest < start.nearest - 0.1 && lower.farthest >= start.farthest - 0.01,
      lower,
    );
    await dragSensor("s1", await js("projectToStage(0.12, 1.1, 7.4)"), "3-rueckwand");
    const back = await inspect("s1");
    check(
      "an der hinteren Wand, Höhe wie gezeigt",
      back.nx === 1 && Math.abs(back.height - 1.1) < 0.06 && !back.hasWallPiece,
      back,
    );
    await dragSensor("s1", await js("projectToStage(2.98, 1.2, 6.8)"), "4-vordere-wand");
    const front = await inspect("s1");
    check(
      "an der vorderen Wand, Höhe wie gezeigt",
      front.nx === -1 && Math.abs(front.height - 1.2) < 0.06 && front.hasWallPiece,
      front,
    );
    check(
      "Sensor bleibt unter dem Zeiger",
      offsets.every((offset) => offset <= 4),
      offsets,
    );
    for (let step = 0; step < 3; step++) await page.undo();
    check("alles zurück", (await inspect("s1")).height === start.height);

    for (const id of ["s2", "s3"]) {
      await page.hover(await device(id), 300);
      await shot(`5-${id}`);
      const seen = await inspect(id);
      check(`${id}: Feld im Raum`, seen.staysInside && seen.lensGap < 0.005, seen);
    }
    const misplaced = await js(`(() => {
      const sensor = deviceById("s3");
      const undo = undoForDevice(sensor);
      const wrong = [];
      for (const room of rooms)
        for (const side of wallSidesOf(room))
          for (const height of [0.2, 0.8, 1.6])
            for (const share of [0.1, 0.5, 0.9]) {
              putIntoRoom(sensor, room, sensorPlaceOn(side, side.length * share, height));
              const seen = inspect("s3");
              if (!seen.staysInside || seen.lensGap > 0.005) wrong.push([room.id, side.index, height, share]);
            }
      undo();
      return wrong;
    })()`);
    check("jede Wand, jede Höhe: an der Linse, im Raum", !misplaced.length, misplaced);
    await page.enter("arbeitszimmer");
    await page.hover(await device("s1"), 300);
    await shot("6-im-raum");
  },
};
