import { Dispatch } from "redux";
import {
  activeGameIdSelector,
  setCurrentGameInfo,
  setEnableTdpProfiles,
  setFixedGpuFrequency,
  setGpuFrequency,
  setGpuMode,
  updateDesktopTdp,
  updateProfileTdp,
  updateAdvancedOption,
  updateInitialLoad,
  updatePollRate,
  updateTdpProfiles,
} from "./settingsSlice";
import {
  setSetting,
  setPollTdp,
  saveTdpProfiles,
} from "../backend/utils";
import { PayloadAction } from "@reduxjs/toolkit";
import { cleanupAction, resumeAction } from "./extraActions";
import { debounce } from "lodash";
import { clearPollingInterval, setPolling } from "./pollingMiddleware";
import { PERSIST_DEBOUNCE_MS } from "../utils/constants";
import type { RootState } from "./store";

const resetTdpActionTypes = [
  setEnableTdpProfiles.type,
  updateTdpProfiles.type,
  setCurrentGameInfo.type,
  updateInitialLoad.type,
] as string[];

const saveSettings = (getState: () => RootState) => {
  const state = getState();
  return saveTdpProfiles({
    tdpProfiles: state.settings.tdpProfiles,
    currentGameId: activeGameIdSelector(state),
    runningAppId: state.settings.currentGameId,
    advanced: state.settings.advanced,
    enableTdpProfiles: state.settings.enableTdpProfiles,
    desktopTdp: state.settings.desktopTdp,
  });
};

const debouncedSaveSettings = debounce(saveSettings, PERSIST_DEBOUNCE_MS);

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const settingsMiddleware =
  (store: { getState: () => any }) =>
  (dispatch: Dispatch) =>
  (action: PayloadAction<unknown>) => {
    const result = dispatch(action);

    const state = store.getState();

    const activeGameId = activeGameIdSelector(state);

    if (action.type === resumeAction.type) {
      // pollTdp simply tells backend to set TDP according to settings.json
      setPollTdp({ currentGameId: activeGameId });
    }

    if (
      action.type === setGpuMode.type ||
      action.type === setGpuFrequency.type ||
      action.type === setFixedGpuFrequency.type ||
      updateDesktopTdp.match(action) ||
      updateProfileTdp.match(action)
    ) {
      if (updateProfileTdp.match(action) && (
        action.payload.acTdpEnabled !== undefined || action.payload.autoAcEnabled !== undefined || action.payload.tdpMode !== undefined
      )) {
        debouncedSaveSettings.cancel();
        saveSettings(store.getState);
      } else {
        debouncedSaveSettings(store.getState);
      }
    }

    if (action.type === updatePollRate.type) {
      // action.type == number (rate in ms)
      setSetting({
        name: "pollRate",
        value: action.payload,
      });
      setPolling();
    }

    if (action.type === updateAdvancedOption.type) {
      setPolling();
    }

    if (resetTdpActionTypes.includes(action.type)) {
      debouncedSaveSettings.cancel();
      saveSettings(store.getState);
      setPolling();
    }

    if (action.type === cleanupAction.type) {
      debouncedSaveSettings.flush();
      clearPollingInterval();
    }

    return result;
  };
