# Circadia frontend

The flat as a 3D floor plan, with its light course over the day. Built with
[Lit](https://lit.dev/), TypeScript, Vite and Three.js, and ported from the
[draft](../dashboard/entwurf/).

Nothing is connected yet. Lamps, sensors and the live state are simulated, and changes are
kept in the browser.

```sh
npm install
npm run dev
```

## Where things live

| Folder           | Content                                                     |
| ---------------- | ----------------------------------------------------------- |
| `src/core`       | Time of day, colors, numbers and change notifications       |
| `src/home`       | Rooms, walls, doors and saving, without any drawing         |
| `src/light`      | The light at each time of day                               |
| `src/studio`     | The state of the app and everything a person can do with it |
| `src/gestures`   | Dragging, zooming and keyboard shortcuts                    |
| `src/scene`      | The 3D picture                                              |
| `src/day`        | Layout and painting of the light course at the bottom       |
| `src/components` | Lit elements, which show the state and pass gestures on     |

`home` and `light` need no browser. The person walking around and the sensor states come from
[simulation.ts](src/studio/simulation.ts), and [storage.ts](src/home/storage.ts) loads and saves
the home. These are the two places to connect to real data.

## Keyboard shortcuts

| Key            | Action                                         |
| -------------- | ---------------------------------------------- |
| Escape         | Step back                                      |
| Delete         | Remove what is under the mouse                 |
| F2             | Rename the room                                |
| N, T           | Add a room, add a door                         |
| Ctrl+C, Ctrl+V | Copy and paste a room                          |
| Ctrl+Z         | Undo                                           |
| Shift+Z        | Start over with the sample home                |
| B, V, A        | Simulate a visit, skip the wait, fail a sensor |

## Checks

```sh
npm run format:check
npm test
npm run test:browser
npm run build
```

The browser tests need Chrome and Windows, because they draw through Direct3D.
