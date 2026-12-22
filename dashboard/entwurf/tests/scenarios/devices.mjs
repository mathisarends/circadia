const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [1280, 800],
  async run(page, check) {
    const { js, device, floor, shot } = page;
    const roomIdOf = (id) => js(`roomOf(deviceById("${id}"))?.id`);
    const firstChip = () => page.middleOf(`tray.querySelector(".pill")`);
    await page.click(await firstChip());
    check("Antippen stellt die Lampe hinein", (await roomIdOf("n1")) && (await js("spare.length")) === 1);
    await page.dragTo(await firstChip(), await js("projectToStage(0, 1.45, 1.8)"), () => shot("1-sensor"));
    check("Sensor hängt an der Wand", (await roomIdOf("n2")) === "schlafzimmer", await roomIdOf("n2"));

    const before = await js("pick(deviceById('s3'), ['x', 'z'])");
    await page.drag(await device("s3"), [90, 10]);
    const after = await js("pick(deviceById('s3'), ['x', 'z'])");
    check("Sensor in der Übersicht bewegt", Math.hypot(after.x - before.x, after.z - before.z) > 0.1);
    await page.dragTo(await device("n1"), await page.middleOf("tray"));
    check("Weglegen", await js("spare.some((device) => device.id === 'n1')"));
    await page.undo();
    check("Zurück holt sie wieder", await js("!spare.some((device) => device.id === 'n1')"));

    const [lampX, lampY] = await device("b4");
    const [footX, footY] = await js("anchorOf(deviceById('b4'))");
    const [goalX, goalY] = await floor(2.2, 7.4);
    await page.drag([lampX, lampY], [goalX - footX, goalY - footY]);
    check("Lampe in anderen Raum gezogen", (await roomIdOf("b4")) === "arbeitszimmer");
    await page.undo();
    check("und zurück", (await roomIdOf("b4")) === "schlafzimmer");

    await js("simulateDeadDoorSensor()");
    await page.enter("flur");
    await shot("2-ausfall");
    await page.click(await page.middleOf("markOf(deviceById('s2')).querySelector('.card button')"));
    check("wartet auf Bewegung", (await js("simulation.fault")) === "waiting");
    await js("simulateVisit()");
    await pause(3000);
    check("Sensor wieder da", ["fixed", "ok"].includes(await js("simulation.fault")));
    await page.click(await device("f1"));
    await page.click(await page.middleOf("lampMarks.get(view.lamp).kindButton"));
    check("Lampenart wechselt", (await js("view.lamp.kind")) === "table");
  },
};
