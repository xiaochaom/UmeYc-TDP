from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from statistics import median
from time import monotonic


AUTO_MIN = 5
AUTO_BATTERY_MAX = 35
AUTO_AC_MAX = 55
AUTO_START = 25
DEFAULT_FPS = 60
DEFAULT_AC_FPS = 120
DESKTOP_MAX = 40
DEFAULT_DESKTOP_TDP = 20


def bounded(value, default, minimum, maximum):
  if type(value) not in (int, float) or not -float('inf') < value < float('inf'):
    value = default
  return max(minimum, min(maximum, round(value)))


@dataclass(frozen=True)
class AutoSettings:
  start: int
  target: int
  minimum: int
  maximum: int


def is_auto_mode(profile):
  return profile.get('tdpMode') != 'manual'


def desktop_tdp(value, hardware_bounds):
  minimum, maximum = hardware_bounds
  maximum = max(minimum, min(maximum, DESKTOP_MAX))
  return bounded(value, DEFAULT_DESKTOP_TDP, minimum, maximum)


def auto_settings(profile, on_ac_power, hardware_bounds):
  limit = AUTO_BATTERY_MAX
  minimum, start, maximum = auto_tdp_range(profile, 'auto', limit, AUTO_START)
  target = bounded(profile.get('autoTargetFps'), DEFAULT_FPS, 30, 120)
  if on_ac_power and profile.get('autoAcEnabled', True) is True:
    limit = AUTO_AC_MAX
    minimum, start, maximum = auto_tdp_range(profile, 'autoAc', limit, start)
    target = bounded(profile.get('autoAcTargetFps'), DEFAULT_AC_FPS, 30, 120)

  hardware_min, hardware_max = hardware_bounds
  hardware_min = min(hardware_min, limit)
  maximum = bounded(maximum, hardware_max, hardware_min, hardware_max)
  minimum = bounded(minimum, hardware_min, hardware_min, maximum)
  return AutoSettings(bounded(start, minimum, minimum, maximum), target, minimum, maximum)


def auto_tdp_range(profile, prefix, limit, default_start):
  maximum = bounded(profile.get(prefix + 'MaxTdp'), limit, AUTO_MIN, limit)
  minimum = bounded(profile.get(prefix + 'MinTdp'), AUTO_MIN, AUTO_MIN, maximum)
  start = bounded(profile.get(prefix + 'Tdp'), default_start, minimum, maximum)
  return minimum, start, maximum


@dataclass(frozen=True)
class FrameSample:
  fps: float
  low: float
  cpu_busy: float | None


@dataclass(frozen=True)
class Trial:
  watts: int
  fps: float


class TdpScheduler:
  PROBE_WATTS = 3
  MAX_STEP = 5
  MIN_GAIN = 0.03
  WINDOW = 3
  DOWN_WINDOW = 5
  STARTUP_SECONDS = 60
  FAST_WINDOW = 2
  FAST_ERROR = 0.25
  RECOVERY_RATIO = 0.5
  RETRY_SECONDS = 45
  MAX_RETRY_SECONDS = 300

  def __init__(self, start, target, minimum, maximum, now=None, *, previous=None, unplugged=False):
    self.minimum = minimum
    self.maximum = maximum
    self.start = max(minimum, min(maximum, start))
    self.target = target
    self.watts = self.start
    self.last_sample = monotonic() if now is None else now
    self.hold_until = self.last_sample + 1
    self.telemetry_live = False
    self.samples = []
    self.startup_until = self.last_sample + self.STARTUP_SECONDS
    self.next_down = self.last_sample + self.DOWN_WINDOW
    if previous is not None:
      self.startup_until = previous.startup_until
      if not unplugged:
        self.watts = min(maximum, max(self.start, previous.watts))
    self._reset_trials()

  def _reset_trials(self):
    self.probe = None
    self.probe_limit = None
    self.plateau = None
    self.down_trial = None
    self.stable_samples = 0
    self.retry_down = 0
    self.retry_up = 0
    self.retry_delay = self.RETRY_SECONDS
    self.pending = None
    self.samples.clear()

  def _remember_plateau(self, fps, now):
    self.plateau = fps
    self.stable_samples = 0
    self.retry_up = now + self.retry_delay
    self.retry_delay = min(self.MAX_RETRY_SECONDS, self.retry_delay * 2)

  def update(self, sample, now):
    if sample is None or not isfinite(sample.fps) or sample.fps <= 0:
      self.samples.clear()
      self.stable_samples = 0
      if now - self.last_sample >= 5:
        self.telemetry_live = False
        self._reset_trials()
        if self.watts > self.start:
          return self.watts - 1 if now >= self.next_down else self.watts
        return self.start
      return self.watts

    if now - self.last_sample >= 5:
      self._reset_trials()
    elif now - self.last_sample > 2:
      self.samples.clear()
      self.stable_samples = 0
    self.last_sample = now
    self.telemetry_live = True
    if now < self.hold_until:
      return self.watts
    if self.pending is not None and self.pending < self.watts:
      # An unapplied saving needs fresh confirmation after a write failure.
      self.pending = None
      self.down_trial = None
      self.stable_samples = 0
    if self.pending is not None:
      return self.pending
    reference = self.plateau or self.target
    stable = sample.fps >= reference * 0.99 and (
      self.plateau is not None or sample.fps >= self.target * 1.05 or sample.low >= reference * 0.75
    )
    self.stable_samples = self.stable_samples + 1 if stable else 0
    # Allow a severe drop to span a window boundary. Ignore a known
    # frame cap unless performance also falls below that plateau.
    threshold = self.target * self.RECOVERY_RATIO
    if self.plateau is not None:
      threshold = min(threshold, self.plateau * 0.90)
    if self.watts < self.start and sample.fps < threshold:
      if self.samples and self.samples[-1].fps < threshold:
        self._reset_trials()
        self.pending = self.start
        return self.pending
      self.samples = self.samples[-1:] + [sample]
      return self.watts
    self.samples.append(sample)
    fast_up = len(self.samples) >= self.FAST_WINDOW and all(
      s.fps <= self.target * (1 - self.FAST_ERROR) for s in self.samples[-self.FAST_WINDOW:]
    )
    can_save = self.stable_samples >= self.DOWN_WINDOW and now >= max(self.next_down, self.retry_down)
    if len(self.samples) < self.WINDOW and not fast_up and not can_save:
      return self.watts
    if fast_up:
      self.samples = self.samples[-self.FAST_WINDOW:]
    fps = median(s.fps for s in self.samples)
    self.samples.clear()
    result = self._decide(fps, now)
    if result != self.watts:
      self.pending = result
    return result

  def _step(self, fps):
    error = abs(fps - self.target) / self.target
    if error >= 0.40:
      return self.MAX_STEP
    if error >= 0.25:
      return 3
    if error >= 0.10:
      return 2
    return 1

  def _decide(self, fps, now):
    # Verify a saving against the original target or measured plateau. Keep
    # that reference fixed across steps so small losses cannot accumulate.
    if self.down_trial is not None:
      previous = self.down_trial
      self.down_trial = None
      if fps < previous.fps * 0.97:
        self.retry_down = now + 20
        return previous.watts

    step = self._step(fps)
    if self.probe is not None:
      base = self.probe
      if fps >= self.target * 0.98:
        self.probe = None
        self.retry_delay = self.RETRY_SECONDS
        self.retry_down = now + 6
      elif self.watts < self.probe_limit:
        return min(self.probe_limit, self.watts + step)
      else:
        self.probe = None
        if fps < base.fps * (1 + self.MIN_GAIN):
          self._remember_plateau(base.fps, now)
          # Unwind a failed probe through the normal 1 W saving path.
          return self.watts
        self.retry_delay = self.RETRY_SECONDS

    # Back off repeated probes at the same FPS, but react to a changed scene.
    if self.plateau is not None:
      if fps < self.plateau * 0.97 or fps > self.plateau * 1.05:
        self.plateau = None
        self.stable_samples = 0
        self.retry_delay = self.RETRY_SECONDS
      elif now >= self.retry_up:
        self.plateau = None

    if self.plateau is None and fps < self.target * 0.97:
      if self.watts < self.maximum:
        self.probe = Trial(self.watts, fps)
        # A large step is verified as a single trial before spending more.
        self.probe_limit = min(self.maximum, self.watts + max(self.PROBE_WATTS, step))
        return min(self.probe_limit, self.watts + step)
      # Already at the power ceiling. Try saving against the current FPS.
      self._remember_plateau(fps, now)

    reference = self.plateau or self.target
    floor = self.start if now < self.startup_until else self.minimum
    if self.watts <= floor or now < max(self.retry_down, self.next_down):
      return self.watts
    if self.stable_samples < self.DOWN_WINDOW:
      return self.watts
    self.down_trial = Trial(self.watts, reference)
    return self.watts - 1

  def applied(self, watts, now):
    if self.pending != watts:
      self._reset_trials()
    self.next_down = now + self.DOWN_WINDOW
    self.stable_samples = 0
    self.pending = None
    self.watts = watts
    self.samples.clear()
    self.hold_until = now + 1
