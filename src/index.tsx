import { definePlugin } from "@decky/api";
import { BsCpuFill } from "react-icons/bs";
import { getSettings, logInfo } from "./backend/utils";
import { store } from "./redux-modules/store";
import {
  currentGameInfoListener,
  resumeFromSuspendEventListener,
  suspendEventListener,
} from "./steamListeners";
import { updateInitialLoad } from "./redux-modules/settingsSlice";

import { cleanupAction } from "./redux-modules/extraActions";

import { fetchPowerControlInfo } from "./redux-modules/thunks";
import AppContainer from "./App";
import { initializePollingStore } from "./redux-modules/pollingMiddleware";

export default definePlugin(() => {
  initializePollingStore(store);

  // fetch settings from backend, send into redux state
  getSettings().then((result) => {
    if (result == null) {
      throw new Error("UmeYc-TDP settings could not be loaded");
    }
    store.dispatch(updateInitialLoad(result));
    store.dispatch(fetchPowerControlInfo());
  }).catch((error) => logInfo({ info: error }));

  const unregisterCurrentGameListener = currentGameInfoListener();
  const unregisterResumeListener = resumeFromSuspendEventListener();
  const unregisterSuspendListener = suspendEventListener();

  return {
    name: "UmeYc-TDP",
    content: <AppContainer />,
    icon: <BsCpuFill />,
    onDismount: () => {
      try {
        store.dispatch(cleanupAction());
        // if (unpatch) unpatch();
        if (unregisterCurrentGameListener) unregisterCurrentGameListener();
        if (
          unregisterSuspendListener &&
          typeof unregisterSuspendListener === "function"
        )
          unregisterSuspendListener();
        if (
          unregisterResumeListener &&
          typeof unregisterResumeListener === "function"
        )
          unregisterResumeListener();
      } catch (e) {
        console.error(e);
      }
    },
  };
});
