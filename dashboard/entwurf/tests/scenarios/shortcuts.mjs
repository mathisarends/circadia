const pause = (ms) => new Promise((done) => setTimeout(done, ms));

export default {
  size: [1440, 900],
  async run(page, check) {
    const { js, device, floor, phase, shot } = page;
    const names = () => js("rooms.map((room) => room.name).join()");
    const control = { control: true };
    const isSpare = (id) => js(`spare.some((device) => device.id === "${id}")`);

    await page.click(await page.label("Arbeitszimmer"));
    check("Antippen macht den Namen änderbar", await js("isTyping() && isHome()"));
    await shot("1-tippen");
    await page.type("Büro");
    check("heißt Büro", (await names()).startsWith("Büro,"), await names());
    await page.click(await page.label("Schlafzimmer"));
    await page.click(await page.middleOf(`document.querySelector(".room-label:has(.typing) .bin")`));
    check(
      "Papierkorb am Schild entfernt den Raum",
      (await names()) === "Büro,Flur" && (await js("spare.length")) === 6,
    );
    await page.undo();
    check(
      "Zurück holt ihn mit Lampen",
      (await names()) === "Büro,Flur,Schlafzimmer" && (await js("room('schlafzimmer').lamps.length")) === 4,
    );

    await page.hover(await floor(1.2, 1), 80);
    await page.press("Delete");
    check("Entf entfernt den Raum unter der Maus", (await names()) === "Büro,Flur");
    await page.press("z", control);
    check("Strg+Z", (await names()) === "Büro,Flur,Schlafzimmer");
    await pause(1100);
    await page.hover(await device("b2"), 300);
    await page.press("Delete");
    check("Entf auf einer Lampe legt nur sie weg", (await js("rooms.length")) === 3 && (await isSpare("b2")));
    await page.press("z", control);
    await page.hover(await device("s3"));
    await page.press("Delete");
    check("Entf auf einem Sensor", (await js("rooms.length")) === 3 && (await isSpare("s3")));
    await page.press("z", control);
    await page.hover(await phase(1), 400);
    await page.press("Delete");
    check("Entf auf einem Abschnitt", await js("rooms.length === 3 && schedule.draft.length === 3"));
    await page.press("z", control);
    await page.hover(await phase(2, "time"), 400);
    await page.press("Delete");
    check(
      "Entf über der Zeitleiste entfernt keinen Raum",
      await js("rooms.length === 3 && schedule.draft.length === 4"),
    );

    await page.hover(await floor(1.2, 1), 80);
    await page.press("F2");
    await page.type("Schlafen");
    check("F2 benennt um", (await names()) === "Büro,Flur,Schlafen", await names());
    await page.hover(await floor(6.8, 1.6), 80);
    await page.press("n");
    await page.type("Bad");
    check(
      "N legt einen Raum an der Maus an",
      (await names()) === "Büro,Flur,Schlafen,Bad" && (await js("noOverlap() && doorsFit()")),
    );
    await pause(1100);
    await page.press("z");
    check("Z ohne Strg setzt nichts zurück", (await names()) === "Büro,Flur,Schlafen,Bad");

    await js("showRoom(rooms[0])");
    await pause(1300);
    await page.click(await page.middleOf(`byId("rename")`));
    await shot("2-stift");
    await page.type("Studio");
    check("Stift im Raum benennt um", (await names()).startsWith("Studio,"));
    await page.click(await page.middleOf(`byId("rename")`));
    await page.click(await page.middleOf(`byId("remove")`));
    await pause(1200);
    check(
      "Papierkorb im Raum, danach Übersicht",
      (await names()) === "Flur,Schlafen,Bad" && (await js("isHome() && hall().present")),
      await names(),
    );
    await js("for (let round = 0; round < 4; round++) removeRoom(rooms.at(-1))");
    check("der letzte Raum bleibt", (await js("rooms.length")) === 1);
    await pause(1100);
    await shot("3-einer");
  },
};
