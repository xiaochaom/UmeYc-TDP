import {
  extractCurrentGameInfo,
  GAME_INFO_POLL_INTERVAL_MS,
  TEMP_MAX_TDP_DEBOUNCE_MS,
  RESUME_INITIAL_DELAY_MS,
  RESUME_TDP_RESTORE_DELAY_MS,
  RESUME_TDP_RESTORE_MAX_DELAY_MS,
} from "./utils/constants";
import { store } from "./redux-modules/store";
import {
  getAdvancedOptionsInfoSelector,
  setCurrentGameInfo,
  activeGameIdSelector,
} from "./redux-modules/settingsSlice";
import { resumeAction, suspendAction } from "./redux-modules/extraActions";
import {
  AdvancedOptionsEnum,
  logInfo,
  onResume as backendOnResume,
  setMaxTdp,
  setPollTdp,
} from "./backend/utils";
import { getSuspendResumeObservable } from "./suspendResumeObservable/suspendResumeObservables";
import {
  clearPollingInterval,
  setPolling,
} from "./redux-modules/pollingMiddleware";

let currentGameInfoListenerIntervalId: undefined | number;
let tempMaxTdpTimeoutId: number | undefined;

export const currentGameInfoListener = () => {
  currentGameInfoListenerIntervalId = window.setInterval(() => {
    const results = extractCurrentGameInfo();

    const { settings } = store.getState();

    if (!settings.initialLoad && settings.currentGameId !== results.id) {
      store.dispatch(setCurrentGameInfo(results));
      handleTempMaxTdpProfile(results.id, settings.advanced);
    }
  }, GAME_INFO_POLL_INTERVAL_MS);

  return () => {
    if (currentGameInfoListenerIntervalId) {
      clearInterval(currentGameInfoListenerIntervalId);
    }
  };
};

function handleTempMaxTdpProfile(compareId: string, advanced: Record<string, unknown>) {
  if (tempMaxTdpTimeoutId !== undefined) {
    clearTimeout(tempMaxTdpTimeoutId);
    tempMaxTdpTimeoutId = undefined;
  }

  const tempMaxTdpProfileDuration =
    advanced[AdvancedOptionsEnum.MAX_TDP_ON_GAME_PROFILE_CHANGE] as number | undefined;

  if (tempMaxTdpProfileDuration !== undefined && tempMaxTdpProfileDuration > 0 && !compareId.includes("default")) {
    tempMaxTdpTimeoutId = window.setTimeout(() => {
      clearPollingInterval();
      setMaxTdp();

      tempMaxTdpTimeoutId = window.setTimeout(() => {
        const activeGameId = activeGameIdSelector(store.getState());
        setPollTdp({ currentGameId: activeGameId });
        setPolling();
      }, tempMaxTdpProfileDuration * 1000);
    }, TEMP_MAX_TDP_DEBOUNCE_MS);
  }
}

const onSuspend = () => {
  const state = store.getState();

  const { advancedState } = getAdvancedOptionsInfoSelector(state);

  if (!advancedState[AdvancedOptionsEnum.FORCE_DISABLE_SUSPEND_ACTIONS]) {
    store.dispatch(suspendAction());
  }
};

export const suspendEventListener = () => {
  try {
    const unregister =
      SteamClient.System.RegisterForOnSuspendRequest(onSuspend).unregister;
    return unregister;
  } catch (e) {
    console.log(e);
  }

  // try mobx suspend observable
  try {
    const suspendObservable = getSuspendResumeObservable();

    if (suspendObservable) {
      const unregister = suspendObservable.observe_((change) => {
        // Note: If newValue is TRUE then it's suspending, otherwise it's resuming.
        const { newValue } = change;

        logInfo({ info: `mobX suspend triggered with ${newValue}` });

        if (!newValue) {
          return;
        }

        onSuspend();
      });
      if (unregister) return unregister;
    }
  } catch (e) {
    console.error(e);
  }

  // fallback to a different path for suspend if SteamClient.System option not available
  try {
    const unregisterOnSuspend =
      SteamClient.User.RegisterForPrepareForSystemSuspendProgress(
        onSuspend,
      ).unregister;
    return unregisterOnSuspend;
  } catch (e) {
    console.error(e);
  }

  return undefined;
};
const onResume = async () => {
  try {
    await backendOnResume();
  } catch (e) {
    logInfo({ info: `backend onResume error: ${e}` });
  }

  setTimeout(() => {
    const state = store.getState();

    const { advancedState } = getAdvancedOptionsInfoSelector(state);

    if (advancedState[AdvancedOptionsEnum.FORCE_DISABLE_TDP_ON_RESUME]) {
      return;
    }

    if (advancedState[AdvancedOptionsEnum.MAX_TDP_ON_RESUME]) {
      clearPollingInterval();
      setMaxTdp();
    } else {
      store.dispatch(resumeAction());
    }
  }, RESUME_INITIAL_DELAY_MS);

  const state = store.getState();

  const { advancedState } = getAdvancedOptionsInfoSelector(state);

  if (advancedState[AdvancedOptionsEnum.FORCE_DISABLE_TDP_ON_RESUME]) {
    return;
  }

  let resumeDelay = RESUME_TDP_RESTORE_DELAY_MS;

  if (advancedState[AdvancedOptionsEnum.MAX_TDP_ON_RESUME]) {
    resumeDelay = RESUME_TDP_RESTORE_MAX_DELAY_MS;
  }

  // sets TDP, etc, to default expected values
  setTimeout(() => {
    if (advancedState[AdvancedOptionsEnum.MAX_TDP_ON_RESUME]) {
      setPolling();
    }
    store.dispatch(resumeAction());
  }, resumeDelay);
};

export const resumeFromSuspendEventListener = () => {
  try {
    const unregister =
      SteamClient.System.RegisterForOnResumeFromSuspend(onResume).unregister;
    return unregister;
  } catch (e) {
    console.log(e);
  }

  // try mobx resume observable
  try {
    const resumeObservable = getSuspendResumeObservable();

    if (resumeObservable) {
      const unregister = resumeObservable.observe_((change) => {
        // Note: If newValue is TRUE then it's suspending, otherwise it's resuming.
        const { newValue } = change;
        logInfo({ info: `mobX resume triggered with ${newValue}` });

        if (newValue) {
          return;
        }

        onResume();
      });
      if (unregister) return unregister;
    }
  } catch (e) {
    console.error(e);
  }

  // fallback to a different path for resume if SteamClient.System option not available
  try {
    const unregisterOnResume =
      SteamClient.User.RegisterForResumeSuspendedGamesProgress(
        onResume,
      ).unregister;
    return unregisterOnResume;
  } catch (e) {
    console.error(e);
  }

  return undefined;
};
