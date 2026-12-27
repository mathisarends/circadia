# Circadia frontend

The flat as a 3D floor plan, with its light course over the day. Built with
[Lit](https://lit.dev/), TypeScript, Vite and Three.js.

Run these commands in this folder, in separate terminals. The [backend](../backend/README.md)
restarts when Python files change.

```sh
npm run dev:backend
```

```sh
npm install
npm run dev
```

Open `http://localhost:5173`. The dev server passes `/api` on to port 8000, or to the address in
`CIRCADIA_BACKEND`. `http://localhost:5173/?demo` needs no backend and keeps changes in the browser.

## Where things live

| Folder           | Content                                                     |
| ---------------- | ----------------------------------------------------------- |
| `src/core`       | Time of day, colors, numbers and change notifications       |
| `src/home`       | Rooms, walls and doors, without any drawing                 |
| `src/api`        | The connection to the backend, with its generated client    |
| `src/demo`       | The sample home that needs no backend                       |
| `src/light`      | The light at each time of day                               |
| `src/studio`     | The state of the app and everything a person can do with it |
| `src/gestures`   | Dragging, zooming and keyboard shortcuts                    |
| `src/scene`      | The 3D picture                                              |
| `src/day`        | Layout and painting of the light course at the bottom       |
| `src/components` | Lit elements, which show the state and pass gestures on     |

`home` and `light` need no browser. The studio reaches the outside through a
[HomeLink](src/studio/home-link.ts): [live-link.ts](src/api/live-link.ts) talks to the backend and
[demo-link.ts](src/demo/demo-link.ts) replaces it. `src/api/generated` comes from
`fastapi-canon generate`, so change the backend instead of editing it.

## How it stays in step

- The app sends only the rooms, phases and doors that changed. Light and phases are sent with
  _Übernehmen_.
- A change from elsewhere appears at once, but not during a drag. Light that is not applied yet
  stays.
- If the backend refuses a change, the app says why and shows the saved home again.
- While _Live_ is on, the lamps of the room show the edited light.

## Keyboard shortcuts

| Key            | Action                               |
| -------------- | ------------------------------------ |
| Escape         | Step back                            |
| Delete         | Remove what is under the mouse       |
| F2             | Rename the room                      |
| N, T           | Add a room, add a door               |
| Ctrl+C, Ctrl+V | Copy and paste a room                |
| Ctrl+Z         | Undo                                 |
| Shift+Z        | Start over, only in the demo         |
| B, V           | Simulate a visit, empty the corridor |
| A              | Fail a sensor, only in the demo      |

## Checks

```sh
npm run format:check
npm test
npm run test:browser
npm run build
```

The browser tests need Chrome and Windows, because they draw through Direct3D. They start a backend
with its own temporary home. Stop `npm run dev` first, because Vite runs only once per project.
