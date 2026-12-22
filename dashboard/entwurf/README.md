# Draft: the flat and its light course

A clickable draft of a Circadia frontend. Open `index.html` in a browser, there is nothing to
install or build. Only Three.js is loaded from the network. Lamps, sensors and the live state are
simulated, and the draft does not talk to the engine yet. Changes are kept in the browser.

| Folder     | Content                                                                |
| ---------- | ---------------------------------------------------------------------- |
| `js/core`  | Time of day, colors, icons, dragging with mouse and finger             |
| `js/home`  | Rooms, walls, doors and saving, without any drawing                    |
| `js/light` | The light at each time of day, changing it, and the light ring         |
| `js/day`   | The light course over the day at the bottom                            |
| `js/scene` | The 3D picture and everything that can be grabbed in it                |
| `js/app`   | State, buttons, keyboard shortcuts, tray and start                     |
| `css`      | One file per area                                                      |
| `tests`    | `geometry.test.mjs` checks rooms and doors, `scenarios` operate Chrome |

```sh
node --test tests/geometry.test.mjs
node tests/run.mjs            # all scenarios
node tests/run.mjs doors ring # only some
node bundle.mjs               # everything in one file: wohnung.html
```

The scenarios expect Chrome in its default Windows folder. Set `CHROME` to use another path.
