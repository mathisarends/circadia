import { DeviceDrag, nudgeDevice } from "../gestures/device-drag";
import type { GrabOptions } from "../gestures/grabbable";
import { isLamp, type Device } from "../home/types";
import type { Projection } from "../scene/projection";
import { lightStepFor } from "../studio/light-editor";
import type { Studio } from "../studio/studio";

interface DeviceGestures {
  press: GrabOptions["press"];
  tap(): void;
}

export const deviceGestures = (
  studio: Studio,
  projection: Projection,
  device: Device,
  { press, tap }: DeviceGestures,
): GrabOptions => ({
  press,
  begin: (start) => studio.begin(new DeviceDrag(studio, projection, device, start)),
  tap,
});

export function handleDeviceKey(studio: Studio, device: Device, event: KeyboardEvent, tap: () => void) {
  const step = lightStepFor(event.key);
  if (event.key === "Enter" || event.key === " ") tap();
  else if (step && isLamp(device) && !event.shiftKey)
    studio.lightEditor.stepBy(device, studio.shownPhaseIndex, step);
  else if (step) nudgeDevice(studio, device, event.key);
  else return;
  event.preventDefault();
}
