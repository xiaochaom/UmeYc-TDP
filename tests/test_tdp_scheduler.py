import unittest

from py_modules.tdp_scheduler import (
  DesktopScheduler, FrameSample, TdpScheduler, auto_settings, desktop_settings, is_auto_mode,
)


class AutoSettingsTest(unittest.TestCase):
  def test_profiles_without_a_mode_default_to_automatic(self):
    self.assertTrue(is_auto_mode({}))
    self.assertTrue(is_auto_mode({'tdp': 50, 'acTdp': 55}))
    self.assertTrue(is_auto_mode({'tdpMode': 'auto'}))
    self.assertFalse(is_auto_mode({'tdpMode': 'manual', 'tdp': 25}))

  def test_targets_by_power_source(self):
    bounds = (5, 80)
    self.assertEqual(auto_settings({}, False, bounds).target, 60)
    self.assertEqual(auto_settings({}, True, bounds).target, 120)
    profile = {'autoTargetFps': 45}
    self.assertEqual(auto_settings(profile, True, bounds).target, 120)
    profile['autoAcTargetFps'] = 90
    self.assertEqual(auto_settings(profile, True, bounds).target, 90)
    profile['autoAcEnabled'] = False
    self.assertEqual(auto_settings(profile, True, bounds).target, 45)


class DesktopSchedulerTest(unittest.TestCase):
  def setUp(self):
    settings = desktop_settings((5, 55))
    self.scheduler = DesktopScheduler(settings.start, settings.target, settings.minimum, settings.maximum, now=0)
    self.now = 0

  def tick(self, fps):
    self.now += 1
    sample = FrameSample(fps, fps, None) if fps is not None else None
    watts = self.scheduler.update(sample, self.now)
    if watts != self.scheduler.watts:
      self.scheduler.applied(watts, self.now)
    return watts

  def test_menu_headroom_and_sparse_frames(self):
    self.assertEqual(self.scheduler.target, 60)
    self.assertEqual([self.tick(119.7) for _ in range(6)], [10, 5, 5, 5, 5, 5])
    for fps in [None, 8, 12] * 5:
      self.assertEqual(self.tick(fps), 5)
    self.assertGreater(self.tick(40) + self.tick(40), 10)

  def test_desktop_bounds_and_game_targets(self):
    self.assertEqual(self.scheduler.maximum, 20)
    self.assertEqual(desktop_settings((5, 8)).start, 8)
    self.assertEqual(desktop_settings((12, 15)).start, 12)
    self.assertEqual(auto_settings({}, True, (5, 55)).target, 120)


class SchedulerTest(unittest.TestCase):
  def start(self, start=25, target=120, minimum=5, maximum=55):
    self.scheduler = TdpScheduler(start, target, minimum, maximum, now=0)
    self.now = 0

  def tick(self, fps, low=None):
    self.now += 1
    sample = None if fps is None else FrameSample(fps, fps if low is None else low, None)
    watts = self.scheduler.update(sample, self.now)
    if watts != self.scheduler.watts:
      self.scheduler.applied(watts, self.now)
    return watts

  def window(self, fps, low=None):
    for _ in range(self.scheduler.WINDOW):
      watts = self.tick(fps, low)
      if not self.scheduler.samples:
        break
    return watts

  def test_battery_trace_with_slow_frames(self):
    self.start(start=19, target=60, maximum=35)
    trace = [(73.31, 49.03), (74.01, 49.77), (72.56, 33.88), (74.38, 33.88)]
    self.assertEqual([self.tick(*sample) for sample in trace], [19, 19, 17, 17])

  def test_arbitrary_caps_roll_back_then_save(self):
    for cap in [30, 47.5, 59.94, 72, 90]:
      with self.subTest(cap=cap):
        self.start()
        step = 3 if cap == 90 else 5
        self.assertEqual([self.window(cap, cap * 0.6) for _ in range(3)], [25 + step, 25, 24])
        self.assertEqual(self.window(cap * 0.95), 25)
        self.assertEqual([self.window(cap) for _ in range(6)], [25] * 6)

  def test_small_gains_accumulate_across_three_watts(self):
    self.start()
    self.assertEqual([self.window(fps) for fps in (110, 111, 112, 113.4)], [26, 27, 28, 29])

  def test_reaching_target_ends_probe_early(self):
    self.start(target=60)
    self.assertEqual([self.window(fps) for fps in (56, 59.94, 60, 60, 56)], [26, 26, 26, 25, 26])

  def test_near_power_ceiling(self):
    self.start(maximum=27)
    self.assertEqual([self.window(47.5) for _ in range(3)], [27, 25, 24])

  def test_stable_cap_backs_off_and_changed_scene_reacts(self):
    self.start(minimum=25)
    for delay in (45, 90, 180, 300):
      self.assertEqual(self.window(47.5), 30)
      self.assertEqual(self.window(47.5), 25)
      self.assertEqual(self.scheduler.retry_up, self.now + delay)
      while self.now + 2 < self.scheduler.retry_up:
        self.assertEqual(self.window(47.5), 25)
    self.assertEqual(self.window(40), 30)

  def test_stale_samples_reset_the_probe(self):
    self.start()
    self.assertEqual(self.window(47.5), 30)
    self.assertEqual([self.tick(x) for x in (None, 0, float('nan'), None, None)], [30] * 4 + [25])
    self.assertEqual([self.tick(90) for _ in range(2)], [25, 28])

  def test_failed_write_does_not_advance_the_probe(self):
    self.start()
    sample = FrameSample(47.5, 47.5, None)
    self.assertEqual([self.scheduler.update(sample, i) for i in range(1, 7)], [25, 30, 30, 30, 30, 30])
    self.assertEqual(self.scheduler.watts, 25)
    self.scheduler.applied(30, 6)
    self.now = 6
    self.assertEqual(self.window(47.5), 25)

  def test_relative_error_controls_step_and_window_in_both_directions(self):
    for target in (30, 60, 120):
      for direction in (-1, 1):
        for error, step, seconds in ((0.05, 1, 3), (0.10, 2, 3), (0.25, 3, 2), (0.40, 5, 2)):
          with self.subTest(target=target, direction=direction, error=error):
            self.start(target=target)
            fps = target * (1 + direction * error)
            for _ in range(seconds - 1):
              self.assertEqual(self.tick(fps), 25)
            self.assertEqual(self.tick(fps), 25 - direction * step)

  def test_single_spike_and_mixed_directions_use_normal_window(self):
    for trace in ((60, 20, 60), (60, 120, 60), (30, 90, 60)):
      with self.subTest(trace=trace):
        self.start(target=60)
        self.assertEqual([self.tick(fps) for fps in trace], [25, 25, 24])

  def test_missing_data_breaks_fast_confirmation(self):
    self.start(target=60)
    self.assertEqual([self.tick(fps) for fps in (30, None, 30, 30)], [25, 25, 25, 30])

  def test_large_steps_respect_both_power_bounds(self):
    self.start(start=25, target=60, maximum=27)
    self.assertEqual(self.window(30), 27)
    self.start(start=8, target=60, minimum=7)
    self.assertEqual(self.window(90), 7)
    self.assertEqual(self.window(90), 7)

  def test_acceleration_slows_as_fps_approaches_target(self):
    self.start(start=10, target=60)
    self.assertEqual([self.window(fps) for fps in (30, 45, 55, 59.5)], [15, 18, 19, 19])

  def test_probe_never_exceeds_its_budget_when_scene_gets_heavier(self):
    self.start(target=60)
    self.assertEqual(self.window(56), 26)
    self.assertEqual(self.window(30), 28)
    self.assertEqual(self.window(30), 25)

  def test_failed_large_saving_rolls_back_then_retries_a_smaller_step(self):
    self.start(target=60)
    self.assertEqual(self.window(90), 20)
    self.assertEqual(self.window(50), 25)
    retry_at = self.scheduler.retry_down
    while self.now + self.scheduler.FAST_WINDOW < retry_at:
      self.assertEqual(self.window(90), 25)
    self.assertEqual(self.window(90), 23)
    self.assertGreaterEqual(self.now, retry_at)

  def test_changed_scene_restores_large_saving_steps(self):
    self.start(target=60)
    self.assertEqual(self.window(90), 20)
    self.assertEqual(self.window(50), 25)
    retry_at = self.scheduler.retry_down
    while self.now + self.scheduler.FAST_WINDOW < retry_at:
      self.assertEqual(self.window(90), 25)
    self.assertEqual(self.window(120), 20)

  def test_saving_losses_cannot_accumulate_below_target(self):
    self.start(target=60)
    self.assertEqual(self.window(90), 20)
    self.assertEqual(self.window(61), 19)
    self.assertEqual(self.window(59.5), 18)
    self.assertEqual(self.window(57.5), 19)

  def test_loading_screen_to_game_recovers_in_two_samples(self):
    self.start(target=60, maximum=35)
    self.assertEqual([self.window(100) for _ in range(4)], [20, 15, 10, 5])
    self.assertEqual([self.tick(fps) for fps in (60, 21, 24)], [5, 5, 25])
    self.assertEqual([self.tick(95) for _ in range(6)], [25, 25, 25, 25, 25, 20])

  def test_recovery_does_not_block_further_increases(self):
    self.start(start=19, target=60, maximum=22)
    self.assertEqual([self.window(100) for _ in range(2)], [14, 9])
    self.assertEqual([self.tick(20) for _ in range(4)], [9, 19, 19, 22])

  def test_recovery_requires_two_valid_samples_strictly_below_half(self):
    self.start(target=60)
    self.window(100)
    self.window(100)
    self.assertEqual([self.tick(fps) for fps in (20, None, 20, 30)], [15, 15, 15, 20])

  def test_stable_cap_below_half_does_not_keep_resetting_power(self):
    self.start(target=120)
    self.assertEqual([self.window(30) for _ in range(6)], [30, 25, 24, 23, 22, 21])
    self.assertEqual(self.window(20), 25)

  def test_recovery_hold_starts_on_successful_write(self):
    self.start(target=60)
    self.window(100)
    self.window(100)
    sample = FrameSample(22, 18, None)
    self.assertEqual([self.scheduler.update(sample, t) for t in range(5, 10)], [15, 25, 25, 25, 25])
    self.scheduler.applied(25, 9)
    self.now = 9
    self.assertEqual([self.window(100) for _ in range(3)], [25, 25, 20])
