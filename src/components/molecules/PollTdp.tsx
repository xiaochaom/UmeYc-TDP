import { usePollInfo, useSetPollRate } from "../../hooks/usePollState";
import { useSelector } from "react-redux";
import { activeTdpProfileSelector } from "../../redux-modules/settingsSlice";
import type { RootState } from "../../redux-modules/store";
import ErrorBoundary from "../ErrorBoundary";
import { DeckyField, DeckyRow, DeckySection, DeckySlider } from "../atoms/DeckyFrontendLib";
import t from '../../i18n/i18n';
import { POLL_RATE_MIN_SEC, POLL_RATE_MAX_SEC } from "../../utils/constants";

export function PollTdp() {
  const { enabled, pollRate } = usePollInfo();
  const setPollRate = useSetPollRate();
  const automatic = useSelector(
    (state: RootState) => activeTdpProfileSelector(state).tdpProfile?.tdpMode === "auto",
  );

  if (automatic) {
    return (
      <DeckySection title={t('AUTO_TDP_SAMPLE_TITLE', 'Automatic TDP sampling')}>
        <DeckyRow>
          <DeckyField label={t('AUTO_TDP_SAMPLE_INTERVAL', 'Frame sampling interval')}>
            {t('AUTO_TDP_SAMPLE_INTERVAL_VALUE', '1 second')}
          </DeckyField>
        </DeckyRow>
      </DeckySection>
    );
  }

  if (!enabled) {
    return null;
  }

  return (
    <DeckySection title={t('POLL_TDP_TITLE', 'Poll TDP')}>
      <ErrorBoundary title="Poll TDP">
        <DeckyRow>
          <DeckySlider
            label={t('POLL_TDP_RATE_LABEL', 'Poll Rate')}
            description={`${t('POLL_TDP_RATE_DESC_PREFIX', 'Set TDP every')} ${pollRate / 1000} ${t('POLL_TDP_RATE_DESC_SUFFIX', 'seconds')}`}
            value={pollRate / 1000}
            step={1}
            showValue
            min={POLL_RATE_MIN_SEC}
            max={POLL_RATE_MAX_SEC}
            bottomSeparator="none"
            onChange={(rate_in_sec: number) => setPollRate(rate_in_sec * 1000)}
          />
        </DeckyRow>
      </ErrorBoundary>
    </DeckySection>
  );
}
