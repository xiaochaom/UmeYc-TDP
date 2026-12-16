import { useDispatch, useSelector } from "react-redux";
import { useEffect, useId, useRef, useState } from "react";
import { Focusable } from "@decky/ui";
import { getAutoTdpStatus } from "../../backend/utils";
import {
  activeTdpModeSelector, activeTdpProfileSelector, desktopBoundsSelector, desktopTdpSelector,
  getCurrentTdpInfoSelector, updateDesktopTdp, updateProfileTdp,
} from "../../redux-modules/settingsSlice";
import { AC_TDP_MAX, AUTO_AC_TDP_MAX, AUTO_BATTERY_TDP_MAX, BATTERY_TDP_MAX, MIN_PROFILE_TDP } from "../../utils/constants";
import ErrorBoundary from "../ErrorBoundary";
import { AutoTdpRangeSlider, type TdpRange } from "../atoms/AutoTdpRangeSlider";
import { DeckyField, DeckyRow, DeckySlider, DeckyToggle } from "../atoms/DeckyFrontendLib";
import t from '../../i18n/i18n';

const tdpModes = ["auto", "manual"] as const;
type TdpMode = typeof tdpModes[number];

export const TdpSlider = () => {
  const dispatch = useDispatch();
  const mode = useSelector(activeTdpModeSelector);
  const id = useId();
  const tabRefs = useRef<Partial<Record<TdpMode, HTMLDivElement | null>>>({});
  const selectMode = (tdpMode: TdpMode) => {
    if (tdpMode !== mode) dispatch(updateProfileTdp({ tdpMode }));
  };

  return (
    <ErrorBoundary title="TDP Sliders">
      <DeckyRow>
        <Focusable
          role="tablist"
          aria-label={t('TDP_MODE_LABEL', 'TDP mode')}
          flow-children="row"
          style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 4, padding: 4, background: "#18212c", borderRadius: 6 }}
        >
          {tdpModes.map((tab) => (
            <Focusable
              key={tab}
              ref={(element) => { tabRefs.current[tab] = element; }}
              id={`${id}-${tab}`}
              role="tab"
              tabIndex={mode === tab ? 0 : -1}
              aria-selected={mode === tab}
              aria-controls={`${id}-${tab}-panel`}
              onClick={() => selectMode(tab)}
              onOKButton={(event) => {
                event.stopPropagation();
                selectMode(tab);
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  selectMode(tab);
                  return;
                }
                const destinations: Record<string, TdpMode | undefined> = {
                  ArrowLeft: tab === "auto" ? "manual" : "auto",
                  ArrowRight: tab === "auto" ? "manual" : "auto",
                  Home: "auto",
                  End: "manual",
                };
                const next = destinations[event.key];
                if (!next) return;
                event.preventDefault();
                selectMode(next);
                tabRefs.current[next]?.focus();
              }}
              style={{
                textAlign: "center", padding: "9px 4px", borderRadius: 4, cursor: "pointer", fontWeight: 600,
                color: mode === tab ? "#15202d" : "#c8d4e2",
                background: mode === tab ? "#67d9fc" : "transparent",
              }}
            >
              {tab === "auto" ? t('TDP_MODE_AUTO', 'Automatic') : t('TDP_MODE_MANUAL', 'Manual')}
            </Focusable>
          ))}
        </Focusable>
      </DeckyRow>
      {tdpModes.map((tab) => (
        <div key={tab} id={`${id}-${tab}-panel`} role="tabpanel" aria-labelledby={`${id}-${tab}`} hidden={mode !== tab}>
          {mode === tab && (tab === "auto" ? <AutomaticTdp /> : <ManualTdp />)}
        </div>
      ))}
    </ErrorBoundary>
  );
};

export const DesktopTdpSlider = () => {
  const dispatch = useDispatch();
  const value = useSelector(desktopTdpSelector);
  const [min, max] = useSelector(desktopBoundsSelector);
  const label = t('DESKTOP_TDP_LABEL', 'Desktop TDP (W)');
  return (
    <DeckyRow>
      {min === max ? <DeckyField label={label}>{value}</DeckyField> : (
        <DeckySlider label={label} description={t('DESKTOP_TDP_DESC', 'Steam menu when no game is running')}
          min={min} max={max} step={1} value={value} showValue
          onChange={(watts) => dispatch(updateDesktopTdp(watts))} />
      )}
    </DeckyRow>
  );
};

const ManualTdp = () => {
  const dispatch = useDispatch();
  const { tdp, acTdp, acTdpEnabled } = useSelector(getCurrentTdpInfoSelector);

  return (
    <>
      <DeckyRow>
        <DeckySlider
          value={tdp}
          label={t('BATTERY_TDP_LABEL', 'Battery TDP (W)')}
          min={MIN_PROFILE_TDP}
          max={BATTERY_TDP_MAX}
          step={1}
          onChange={(tdp) => dispatch(updateProfileTdp({ tdp }))}
          showValue
        />
      </DeckyRow>
      <DeckyRow>
        <DeckyToggle
          label={t('AC_TDP_ENABLE', 'Enable separate plugged-in TDP')}
          description={t('AC_TDP_ENABLE_DESC', 'When off, plugged-in power follows the battery TDP.')}
          checked={acTdpEnabled}
          onChange={(enabled) => dispatch(updateProfileTdp({ acTdpEnabled: enabled, acTdp }))}
          highlightOnFocus
        />
      </DeckyRow>
      <DeckyRow>
        <DeckySlider
          value={acTdp}
          label={t('AC_TDP_LABEL', 'Plugged-in TDP (W)')}
          min={MIN_PROFILE_TDP}
          max={AC_TDP_MAX}
          step={1}
          disabled={!acTdpEnabled}
          onChange={(acTdp) => dispatch(updateProfileTdp({ acTdp }))}
          showValue
        />
      </DeckyRow>
    </>
  );
};

const bounded = (value: number | undefined, fallback: number, min: number, max: number) =>
  Math.max(min, Math.min(max, typeof value === "number" && Number.isFinite(value) ? Math.round(value) : fallback));

const tdpRange = (
  minTdp: number | undefined, startTdp: number | undefined, maxTdp: number | undefined, limit: number, fallback: number,
): TdpRange => {
  const max = bounded(maxTdp, limit, MIN_PROFILE_TDP, limit);
  const min = bounded(minTdp, MIN_PROFILE_TDP, MIN_PROFILE_TDP, max);
  return [min, bounded(startTdp, fallback, min, max), max];
};

const AutomaticTdp = () => {
  const dispatch = useDispatch();
  const { activeGameId, tdpProfile } = useSelector(activeTdpProfileSelector);
  const battery = tdpRange(tdpProfile.autoMinTdp, tdpProfile.autoTdp, tdpProfile.autoMaxTdp, AUTO_BATTERY_TDP_MAX, 25);
  const batteryFps = bounded(tdpProfile.autoTargetFps, 60, 30, 120);
  const ac = tdpRange(tdpProfile.autoAcMinTdp, tdpProfile.autoAcTdp, tdpProfile.autoAcMaxTdp, AUTO_AC_TDP_MAX, battery[1]);
  const acFps = bounded(tdpProfile.autoAcTargetFps, 120, 30, 120);
  const acEnabled = tdpProfile.autoAcEnabled ?? true;
  const [status, setStatus] = useState<Awaited<ReturnType<typeof getAutoTdpStatus>>>();

  useEffect(() => {
    let mounted = true;
    let timeout: number | undefined;
    const refresh = async () => {
      try {
        const result = await getAutoTdpStatus();
        if (mounted) setStatus(result);
      } catch {
        if (mounted) setStatus(undefined);
      } finally {
        if (mounted) timeout = window.setTimeout(refresh, 2000);
      }
    };
    void refresh();
    return () => {
      mounted = false;
      window.clearTimeout(timeout);
    };
  }, []);

  return (
    <>
      <AutoTdpRangeSlider key={activeGameId} label={t('AUTO_TDP_BATTERY_RANGE', 'Battery TDP range')}
        min={MIN_PROFILE_TDP} max={AUTO_BATTERY_TDP_MAX} values={battery}
        onChange={([autoMinTdp, autoTdp, autoMaxTdp]) => dispatch(updateProfileTdp({ autoMinTdp, autoTdp, autoMaxTdp }))} />
      <DeckyRow>
        <DeckySlider label={t('AUTO_TDP_BATTERY_FPS', 'Battery target FPS')}
          min={30} max={120} step={1} value={batteryFps} showValue
          onChange={(autoTargetFps) => dispatch(updateProfileTdp({ autoTargetFps }))} />
      </DeckyRow>
      <DeckyRow>
        <DeckyToggle label={t('AC_TDP_ENABLE', 'Enable separate plugged-in TDP')}
          checked={acEnabled} highlightOnFocus
          onChange={(autoAcEnabled) => dispatch(updateProfileTdp({ autoAcEnabled, autoAcTdp: ac[1], autoAcTargetFps: acFps }))} />
      </DeckyRow>
      {acEnabled && <>
        <AutoTdpRangeSlider key={activeGameId} label={t('AUTO_TDP_AC_RANGE', 'Plugged-in TDP range')}
          min={MIN_PROFILE_TDP} max={AUTO_AC_TDP_MAX} values={ac}
          onChange={([autoAcMinTdp, autoAcTdp, autoAcMaxTdp]) => dispatch(updateProfileTdp({ autoAcMinTdp, autoAcTdp, autoAcMaxTdp }))} />
        <DeckyRow>
          <DeckySlider label={t('AUTO_TDP_AC_FPS', 'Plugged-in target FPS')}
            min={30} max={120} step={1} value={acFps} showValue
            onChange={(autoAcTargetFps) => dispatch(updateProfileTdp({ autoAcTargetFps }))} />
        </DeckyRow>
      </>}
      <DeckyRow>
        <DeckyField label={t('AUTO_TDP_STATUS', 'Automatic TDP status')} description={
          status?.appId === "default"
            ? t('AUTO_TDP_DESKTOP', 'Steam menu · Fixed desktop TDP')
            : status?.fps != null ? `Gamescope · ${status.fps} FPS` : t('AUTO_TDP_WAITING', 'Waiting for game frames from Gamescope')
        }>
          {status?.watts == null ? "—" : `${status.watts} W`}
        </DeckyField>
      </DeckyRow>
    </>
  );
};
