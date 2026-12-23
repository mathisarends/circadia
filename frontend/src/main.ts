import { LiveLink } from "./api/live-link";
import { App } from "./components/app";
import { DemoLink } from "./demo/demo-link";
import { Studio } from "./studio/studio";

const isDemo = new URLSearchParams(location.search).has("demo");
const link = isDemo ? new DemoLink() : await new LiveLink().open();
document.body.replaceChildren(new App(new Studio(link)));
