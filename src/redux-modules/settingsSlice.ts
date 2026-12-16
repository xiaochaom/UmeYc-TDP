import { createSlice } from "@reduxjs/toolkit";
import type { PayloadAction } from "@reduxjs/toolkit";
import { get, merge, set } from "lodash";
import {
  AC_TDP_MAX,
  BATTERY_TDP_MAX,
  MIN_PROFILE_TDP,
  DEFAULT_POLL_RATE,
  DEFAULT_POWER_CONTROLS,
  DEFAULT_START_TDP,
  DEFAULT_MAX_TDP_FALLBACK,
  MIN_TDP_RANGE,
  STEAM_DECK_MAX_GPU_FREQ_MHZ,
  PowerControlsType,
} from "../utils/constants";
import { RootState } from "./store";
import {
  AdvancedOptionsEnum,
  GpuModes,
  logInfo,
  SteamDeckAdvancedOptions,
} from "../backend/utils";
import { isSteamDeck } from "../utils/selectors";


// ifFalsy / ifTruthy are lists of advanced option keys to check
export type AdvancedOptionCondition = {
  ifFalsy?: string[];
  ifTruthy?: string[];
  hideIfDisabled?: boolean;
};

export type AdvancedOption = {
  name: string;
  type: string;
  defaultValue: unknown;
  currentValue: unknown;
  statePath: string;
  description?: string;
  disabled?: AdvancedOptionCondition;
  uiShouldHideField?: AdvancedOptionCondition;
};

export interface RangedAdvancedOption extends AdvancedOption {
  range: [n1: number, n2: number];
  step: number;
  valueSuffix: string;
  showValue?: boolean;
  showName?: boolean;
  showDescription: boolean;
}

export interface TdpRangeState {
  minTdp: number;
  maxTdp: number;
}

export type TdpProfile = {
  tdp: number;
  acTdp?: number;
  acTdpEnabled?: boolean;
  tdpMode?: "manual" | "auto";
  autoTdp?: number;
  autoMinTdp?: number;
  autoMaxTdp?: number;
  autoTargetFps?: number;
  autoAcEnabled?: boolean;
  autoAcTdp?: number;
  autoAcMinTdp?: number;
  autoAcMaxTdp?: number;
  autoAcTargetFps?: number;
  cpuBoost: boolean;
  smt: boolean;
  minGpuFrequency?: number;
  maxGpuFrequency?: number;
  fixedGpuFrequency?: number;
  gpuMode: GpuModes;
  powerControls: PowerControlsType;
};

export type TdpProfiles = {
  [key: string]: TdpProfile;
};

export interface PollState {
  pollRate: number;
}

interface GpuState {
  minGpuFrequency?: number;
  maxGpuFrequency?: number;
}

export interface SettingsState extends TdpRangeState, PollState, GpuState {
  initialLoad: boolean;
  desktopTdp: number;
  desktopBounds: [number, number];
  tdpProfiles: TdpProfiles;
  previousGameId: string | undefined;
  currentGameId: string;
  gameDisplayNames: { [key: string]: string };
  enableTdpProfiles: boolean;
  advancedOptions: AdvancedOption[];
  advanced: Record<string, unknown>;
  pluginVersionNum: string;
  supportsCustomAcPowerManagement?: boolean;
  cpuVendor?: string;
  systemLanguage?: string;
}

export type InitialStateType = Partial<SettingsState>;

const initialState: SettingsState = {
  previousGameId: undefined,
  currentGameId: "default",
  gameDisplayNames: {
    default: "default",
  },
  advanced: {},
  advancedOptions: [],
  minTdp: MIN_TDP_RANGE,
  maxTdp: DEFAULT_MAX_TDP_FALLBACK,
  initialLoad: true,
  desktopTdp: 20,
  desktopBounds: [MIN_PROFILE_TDP, 40],
  enableTdpProfiles: false,
  tdpProfiles: {
    default: {
      tdp: DEFAULT_START_TDP,
      tdpMode: "auto",
      acTdpEnabled: true,
      autoAcEnabled: true,
      autoAcTargetFps: 120,
      cpuBoost: false,
      smt: true,
      gpuMode: GpuModes.BALANCE,
      minGpuFrequency: undefined,
      maxGpuFrequency: undefined,
      fixedGpuFrequency: undefined,
      powerControls: DEFAULT_POWER_CONTROLS,
    },
  },
  pollRate: DEFAULT_POLL_RATE, // milliseconds
  pluginVersionNum: "",
};

export const settingsSlice = createSlice({
  name: "settings",
  initialState,
  reducers: {
    updateDesktopTdp: (state, action: PayloadAction<number>) => {
      state.desktopTdp = action.payload;
    },
    updateProfileTdp: (
      state,
      action: PayloadAction<Partial<Pick<TdpProfile,
        "tdp" | "acTdp" | "acTdpEnabled" | "tdpMode" | "autoTdp" | "autoMinTdp" | "autoMaxTdp" |
        "autoTargetFps" | "autoAcEnabled" | "autoAcTdp" | "autoAcMinTdp" | "autoAcMaxTdp" | "autoAcTargetFps"
      >>>,
    ) => {
      const id = state.enableTdpProfiles ? state.currentGameId : "default";
      const profile = state.tdpProfiles[id];
      // Snapshot inherited AC values before the first battery edit.
      if (action.payload.tdp !== undefined && profile.acTdpEnabled !== false) {
        profile.acTdp ??= profile.tdp ?? state.tdpProfiles.default.tdp;
      }
      if (action.payload.autoTdp !== undefined && profile.autoAcEnabled !== false) {
        profile.autoAcTdp ??= profile.autoTdp ?? 25;
      }
      Object.assign(profile, action.payload);
    },
    updateMinTdp: (state, action: PayloadAction<number>) => {
      state.minTdp = action.payload;
    },
    updateMaxTdp: (state, action: PayloadAction<number>) => {
      state.maxTdp = action.payload;
    },
    updateAdvancedOption: (
      state,
      action: PayloadAction<{
        statePath: string;
        value: boolean | number | string;
        deviceName: string;
      }>,
    ) => {
      const { statePath, value, deviceName } = action.payload;

      set(state, `advanced.${statePath}`, value);

      handleAdvancedOptionsEdgeCases(state, statePath, value, deviceName);
    },
    updatePowerGovernor: (
      state,
      action: PayloadAction<{ powerGovernor: string; scalingDriver: string }>,
    ) => {
      const { powerGovernor, scalingDriver } = action.payload;
      const { currentGameId, enableTdpProfiles } = state;

      if (enableTdpProfiles) {
        set(
          state.tdpProfiles,
          `${currentGameId}.powerControls.${scalingDriver}.powerGovernor`,
          powerGovernor,
        );
      } else {
        set(
          state.tdpProfiles,
          `default.powerControls.${scalingDriver}.powerGovernor`,
          powerGovernor,
        );
      }
    },
    updateEpp: (
      state,
      action: PayloadAction<{ epp: string; scalingDriver: string }>,
    ) => {
      const { epp, scalingDriver } = action.payload;
      const { currentGameId, enableTdpProfiles } = state;

      if (enableTdpProfiles) {
        set(
          state.tdpProfiles,
          `${currentGameId}.powerControls.${scalingDriver}.epp`,
          epp,
        );
      } else {
        set(
          state.tdpProfiles,
          `default.powerControls.${scalingDriver}.epp`,
          epp,
        );
      }
    },
    updateInitialLoad: (state, action: PayloadAction<InitialStateType>) => {
      const {
        minGpuFrequency,
        maxGpuFrequency,
        advancedOptions,
        pluginVersionNum,
        supportsCustomAcPowerManagement,
        cpuVendor,
        systemLanguage,
        advanced,
      } = action.payload;
      state.initialLoad = false;
      state.desktopBounds = action.payload.desktopBounds ?? initialState.desktopBounds;
      const [desktopMin, desktopMax] = state.desktopBounds;
      state.desktopTdp = Math.max(desktopMin, Math.min(desktopMax, action.payload.desktopTdp ?? initialState.desktopTdp));
      state.cpuVendor = cpuVendor;
      state.systemLanguage = systemLanguage;
      if (advanced) {
        Object.assign(state.advanced, advanced);
      }
      state.supportsCustomAcPowerManagement = supportsCustomAcPowerManagement;
      state.minTdp = action.payload.minTdp || MIN_TDP_RANGE;
      state.maxTdp = action.payload.maxTdp || DEFAULT_MAX_TDP_FALLBACK;
      state.enableTdpProfiles = action.payload.enableTdpProfiles || false;
      state.pollRate = action.payload.pollRate || DEFAULT_POLL_RATE;
      if (action.payload.tdpProfiles) {
        merge(state.tdpProfiles, action.payload.tdpProfiles);
      }
      if (pluginVersionNum) {
        state.pluginVersionNum = pluginVersionNum;
      }
      if (advancedOptions) {
        state.advancedOptions = advancedOptions;
        advancedOptions.forEach((option) => {
          set(state, `advanced.${option.statePath}`, option.currentValue);
        });
      }
      state.minGpuFrequency = minGpuFrequency;
      state.maxGpuFrequency = maxGpuFrequency;
      // set default min/max gpu frequency if not set
      if (!state.tdpProfiles.default.minGpuFrequency && minGpuFrequency) {
        state.tdpProfiles.default.minGpuFrequency = minGpuFrequency;
      }
      if (!state.tdpProfiles.default.maxGpuFrequency && maxGpuFrequency) {
        state.tdpProfiles.default.maxGpuFrequency = maxGpuFrequency;
      }
      if (
        !state.tdpProfiles.default.fixedGpuFrequency &&
        minGpuFrequency &&
        maxGpuFrequency
      ) {
        state.tdpProfiles.default.fixedGpuFrequency = Math.floor(
          (minGpuFrequency + maxGpuFrequency) / 2,
        );
      }
    },
    updateTdpProfiles: (state, action: PayloadAction<TdpProfiles>) => {
      merge(state.tdpProfiles, action.payload);
    },
    updatePollRate: (state, action: PayloadAction<number>) => {
      state.pollRate = action.payload;
    },
    setCpuBoost: (state, action: PayloadAction<boolean>) => {
      const cpuBoost = action.payload;
      const { currentGameId, enableTdpProfiles } = state;

      if (enableTdpProfiles) {
        set(state.tdpProfiles, `${currentGameId}.cpuBoost`, cpuBoost);
      } else {
        set(state.tdpProfiles, `default.cpuBoost`, cpuBoost);
      }
    },
    setGpuFrequency: (
      state,
      action: PayloadAction<{ min?: number; max?: number }>,
    ) => {
      const { min, max } = action.payload;

      const { currentGameId, enableTdpProfiles } = state;

      if (min) {
        // set min value
        if (enableTdpProfiles) {
          state.tdpProfiles[currentGameId].minGpuFrequency = min;
        } else {
          state.tdpProfiles.default.minGpuFrequency = min;
        }
      }
      if (max) {
        // set max value
        if (enableTdpProfiles) {
          state.tdpProfiles[currentGameId].maxGpuFrequency = max;
        } else {
          state.tdpProfiles.default.maxGpuFrequency = max;
        }
      }
    },
    setFixedGpuFrequency: (state, action: PayloadAction<number>) => {
      const fixedFreq = action.payload;

      const { currentGameId, enableTdpProfiles } = state;

      if (enableTdpProfiles) {
        state.tdpProfiles[currentGameId].fixedGpuFrequency = fixedFreq;
      } else {
        state.tdpProfiles.default.fixedGpuFrequency = fixedFreq;
      }
    },
    setGpuMode: (state, action: PayloadAction<GpuModes>) => {
      const newGpuMode = action.payload;
      const { currentGameId, enableTdpProfiles } = state;

      if (enableTdpProfiles) {
        set(state.tdpProfiles, `${currentGameId}.gpuMode`, newGpuMode);
        // for users on older version of plugin, gpu freq might not be populated. Populate it here
        if (!state.tdpProfiles[currentGameId].minGpuFrequency) {
          state.tdpProfiles[currentGameId].minGpuFrequency =
            state.tdpProfiles.default.minGpuFrequency;
        }
        if (!state.tdpProfiles[currentGameId].maxGpuFrequency) {
          state.tdpProfiles[currentGameId].maxGpuFrequency =
            state.tdpProfiles.default.maxGpuFrequency;
        }
        if (!state.tdpProfiles[currentGameId].fixedGpuFrequency) {
          state.tdpProfiles[currentGameId].fixedGpuFrequency =
            state.tdpProfiles.default.fixedGpuFrequency;
        }
      } else {
        set(state.tdpProfiles, `default.gpuMode`, newGpuMode);
      }
    },
    setSmt: (state, action: PayloadAction<boolean>) => {
      const smt = action.payload;
      const { currentGameId, enableTdpProfiles } = state;

      if (enableTdpProfiles) {
        set(state.tdpProfiles, `${currentGameId}.smt`, smt);
      } else {
        set(state.tdpProfiles, `default.smt`, smt);
      }
    },
    setEnableTdpProfiles: (state, action: PayloadAction<boolean>) => {
      state.enableTdpProfiles = action.payload;
      if (state.enableTdpProfiles) {
        state.tdpProfiles[state.currentGameId] ??= { ...state.tdpProfiles.default };
      }
    },
    setCurrentGameInfo: (
      state,
      action: PayloadAction<{ id: string; displayName: string }>,
    ) => {
      const { id, displayName } = action.payload;

      state.previousGameId = state.currentGameId;
      state.currentGameId = id;
      state.gameDisplayNames[id] = displayName;
      if (state.enableTdpProfiles) {
        state.tdpProfiles[id] ??= { ...state.tdpProfiles.default };
      }
    },
  },
});

export const allStateSelector = (state: RootState) => state;
export const initialLoadSelector = (state: RootState) =>
  state.settings.initialLoad;

export const tdpControlEnabledSelector = (state: RootState) => {
  const { advancedState } = getAdvancedOptionsInfoSelector(state);

  return Boolean(advancedState[AdvancedOptionsEnum.ENABLE_TDP_CONTROL]);
};

export const gpuControlEnabledSelector = (state: RootState) => {
  const { advancedState } = getAdvancedOptionsInfoSelector(state);

  return Boolean(advancedState[AdvancedOptionsEnum.ENABLE_GPU_CONTROL]);
};

// tdp range selectors
export const desktopTdpSelector = (state: RootState) => state.settings.desktopTdp;
export const desktopBoundsSelector = (state: RootState) => state.settings.desktopBounds;
export const minTdpSelector = (state: RootState) => state.settings.minTdp;
export const maxTdpSelector = (state: RootState) => state.settings.maxTdp;
export const tdpRangeSelector = (state: RootState) => [
  state.settings.minTdp,
  state.settings.maxTdp,
];

// tdp profile selectors
export const defaultTdpSelector = (state: RootState) =>
  state.settings.tdpProfiles.default.tdp;

// poll rate selectors
export const pollRateSelector = (state: RootState) => state.settings.pollRate;
export const pollEnabledSelector = (state: RootState) => {
  const { advancedState } = getAdvancedOptionsInfoSelector(state);

  const pollingEnabled = Boolean(
    advancedState[AdvancedOptionsEnum.ENABLE_BACKGROUND_POLLING],
  );

  return pollingEnabled;
};

// enableTdpProfiles selectors
export const tdpProfilesEnabled = (state: RootState) =>
  state.settings.enableTdpProfiles;

export const activeGameIdSelector = (state: RootState) => {
  const { settings } = state;
  const activeGameId = state.settings.currentGameId;

  if (settings.enableTdpProfiles) {
    return activeGameId;
  } else {
    return "default";
  }
};

export const activeTdpProfileSelector = (state: RootState) => {
  const { settings } = state;
  const activeGameId = state.settings.currentGameId;

  if (settings.enableTdpProfiles) {
    const tdpProfile = settings.tdpProfiles[activeGameId];
    return { activeGameId, tdpProfile };
  } else {
    // tdp from default profile
    return {
      activeGameId: "default",
      tdpProfile: settings.tdpProfiles.default,
    };
  }
};

export const getCurrentCpuBoostSelector = (state: RootState) => {
  const { tdpProfile: activeTdpProfile } = activeTdpProfileSelector(state);

  return Boolean(activeTdpProfile.cpuBoost);
};

export const getCurrentSmtSelector = (state: RootState) => {
  const { tdpProfile: activeTdpProfile } = activeTdpProfileSelector(state);

  return Boolean(activeTdpProfile.smt);
};

export const activeTdpModeSelector = (state: RootState) =>
  activeTdpProfileSelector(state).tdpProfile?.tdpMode === "manual" ? "manual" : "auto";

export const getCurrentTdpInfoSelector = (state: RootState) => {
  const { settings } = state;
  const { activeGameId, tdpProfile: activeTdpProfile } =
    activeTdpProfileSelector(state);
  const validWatts = (value: unknown): value is number =>
    typeof value === "number" && Number.isFinite(value) && value > 0;
  const savedBatteryTdp = [activeTdpProfile.tdp, settings.tdpProfiles.default.tdp]
    .find(validWatts) ?? DEFAULT_START_TDP;
  const tdp = Math.max(MIN_PROFILE_TDP, Math.min(BATTERY_TDP_MAX, Math.round(savedBatteryTdp)));
  const savedAcTdp = activeTdpProfile.acTdp;
  const acTdp = validWatts(savedAcTdp)
    ? Math.max(MIN_PROFILE_TDP, Math.min(AC_TDP_MAX, Math.round(savedAcTdp)))
    : tdp;
  const displayName = settings.gameDisplayNames[activeGameId] ?? "";
  return { id: activeGameId, tdp, acTdp, acTdpEnabled: activeTdpProfile.acTdpEnabled ?? true, displayName };
};

// GPU selectors

export const getCurrentGpuFrequencySelector = (state: RootState) => {
  const activeGameId = activeGameIdSelector(state);

  return {
    currentMin: Number(
      state.settings.tdpProfiles[activeGameId].minGpuFrequency,
    ),
    currentMax: Number(
      state.settings.tdpProfiles[activeGameId].maxGpuFrequency,
    ),
  };
};

export const getCurrentFixedGpuFrequencySelector = (state: RootState) => {
  const activeGameId = activeGameIdSelector(state);

  return Number(state.settings.tdpProfiles[activeGameId].fixedGpuFrequency);
};

export const getGpuFrequencyRangeSelector = (state: RootState) => {
  return {
    min: state.settings.minGpuFrequency,
    max: state.settings.maxGpuFrequency,
  };
};

export const getGpuModeSelector = (state: RootState) => {
  const {
    activeGameId,
    tdpProfile: { gpuMode },
  } = activeTdpProfileSelector(state);

  return { activeGameId, gpuMode };
};

export const getAdvancedOptionsInfoSelector = (state: RootState) => {
  const { advanced, advancedOptions } = state.settings;

  return { advancedState: advanced, advancedOptions };
};

export const getInstalledVersionNumSelector = (state: RootState) => {
  const { pluginVersionNum } = state.settings;

  return pluginVersionNum;
};

export const getSystemLangSelector = (state: RootState) => {
  const { systemLanguage } = state.settings;

  return systemLanguage;
};

export const getPowerControlInfoSelector =
  (scalingDriver?: string) => (state: RootState) => {
    const {
      tdpProfile: { powerControls },
    } = activeTdpProfileSelector(state);
    if (!scalingDriver) {
      return {};
    }
    const { epp, powerGovernor } = powerControls?.[scalingDriver] ?? {};

    return { epp, powerGovernor };
  };

export const cpuVendorSelector = (state: RootState) => state.settings.cpuVendor;

export const supportsCustomAcPowerSelector = (state: RootState) =>
  state.settings.supportsCustomAcPowerManagement;

function handleAdvancedOptionsEdgeCases(
  state: SettingsState,
  statePath: string,
  value: boolean | number | string,
  deviceName: string,
) {
  try {
    handleSteamDeckAdvancedOptions(state, statePath, value, deviceName);

    if (statePath === AdvancedOptionsEnum.USE_PLATFORM_PROFILE && value) {
      set(
        state,
        `advanced.${AdvancedOptionsEnum.ENABLE_BACKGROUND_POLLING}`,
        false,
      );
    }
    // if (statePath === AdvancedOptionsEnum.ENABLE_BACKGROUND_POLLING && value) {
    //   if (typeof state?.advanced?.platformProfile === "boolean") {
    //     set(
    //       state,
    //       `advanced.${AdvancedOptionsEnum.USE_PLATFORM_PROFILE}`,
    //       false,
    //     );
    //   }
    // }
    if (
      statePath === AdvancedOptionsEnum.FORCE_DISABLE_TDP_ON_RESUME &&
      value === true
    ) {
      set(state, `advanced.${AdvancedOptionsEnum.MAX_TDP_ON_RESUME}`, false);
    }

    if (statePath === AdvancedOptionsEnum.MAX_TDP_ON_RESUME && value === true) {
      set(
        state,
        `advanced.${AdvancedOptionsEnum.FORCE_DISABLE_TDP_ON_RESUME}`,
        false,
      );
    }
  } catch (err) {
    logInfo({ info: err });
  }
}

function handleSteamDeckAdvancedOptions(
  state: SettingsState,
  statePath: string,
  value: boolean | number | string,
  deviceName: string,
) {
  const steamDeck = isSteamDeck(deviceName);

  const disableCustomGpuLimit = () => {
    set(
      state,
      `advanced.${SteamDeckAdvancedOptions.DECK_CUSTOM_GPU_MAX_ENABLED}`,
      false,
    );
    // reset maxGpuFrequency to the Steam Deck hardware ceiling (1600 MHz)
    set(state, "settings.maxGpuFrequency", STEAM_DECK_MAX_GPU_FREQ_MHZ);
  };

  if (steamDeck) {
    if (
      (statePath == SteamDeckAdvancedOptions.DECK_CUSTOM_TDP_LIMITS ||
        statePath == SteamDeckAdvancedOptions.DECK_CUSTOM_GPU_MAX_ENABLED) &&
      Boolean(value) == true
    ) {
      // polling must be forced on when using custom TDP limits on deck
      set(
        state,
        `advanced.${AdvancedOptionsEnum.ENABLE_BACKGROUND_POLLING}`,
        true,
      );
    }
    if (
      statePath == AdvancedOptionsEnum.ENABLE_BACKGROUND_POLLING &&
      Boolean(value) == false
    ) {
      // turn off custom TDP and GPU limits if background polling turned off
      set(
        state,
        `advanced.${SteamDeckAdvancedOptions.DECK_CUSTOM_TDP_LIMITS}`,
        false,
      );
      disableCustomGpuLimit();
    }

    if (
      statePath == SteamDeckAdvancedOptions.DECK_CUSTOM_GPU_MAX_ENABLED &&
      Boolean(value) == false
    ) {
      disableCustomGpuLimit();
    } else {
      const newMax = get(
        state,
        `advanced.${SteamDeckAdvancedOptions.DECK_CUSTOM_GPU_MAX}`,
        STEAM_DECK_MAX_GPU_FREQ_MHZ,
      );

      set(state, "settings.maxGpuFrequency", newMax || STEAM_DECK_MAX_GPU_FREQ_MHZ);
    }
  } // end ifSteamDeck
}

// Action creators are generated for each case reducer function
export const {
  updateDesktopTdp,
  updateMinTdp,
  updateMaxTdp,
  updateInitialLoad,
  updateTdpProfiles,
  updatePollRate,
  setCurrentGameInfo,
  setEnableTdpProfiles,
  setCpuBoost,
  setSmt,
  setGpuMode,
  setGpuFrequency,
  setFixedGpuFrequency,
  updateAdvancedOption,
  updatePowerGovernor,
  updateProfileTdp,
  updateEpp,
} = settingsSlice.actions;

export default settingsSlice.reducer;
