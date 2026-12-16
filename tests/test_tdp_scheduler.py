import unittest

from py_modules.tdp_scheduler import (
  FrameSample, TdpScheduler, auto_settings, desktop_tdp, is_auto_mode,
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


  def test_desktop_is_fixed_and_bounded_by_device(self):
    self.assertEqual(desktop_tdp(None, (5, 55)), 20)
    self.assertEqual(desktop_tdp(None, (5, 15)), 15)
    self.assertEqual(desktop_tdp(14, (5, 55)), 14)
    self.assertEqual(desktop_tdp(4, (5, 55)), 5)
    self.assertEqual(desktop_tdp(40, (5, 55)), 40)
    self.assertEqual(desktop_tdp(45, (5, 55)), 40)
    self.assertEqual(desktop_tdp(12, (5, 8)), 8)
    self.assertEqual(desktop_tdp(5, (12, 15)), 12)


class SchedulerTest(unittest.TestCase):
  def start(self, start=25, target=120, minimum=5, maximum=55, launching=False):
    self.scheduler = TdpScheduler(start, target, minimum, maximum, now=0)
    self.now = 0 if launching else 60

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

  def test_unplug_switches_once_then_saves_slowly(self):
    self.start(start=45)
    self.scheduler = TdpScheduler(20, 60, 5, 35, now=self.now, previous=self.scheduler, unplugged=True)
    self.assertEqual(self.scheduler.watts, 20)
    self.assertEqual([self.tick(120) for _ in range(10)], [20] * 4 + [19] * 5 + [18])

  def test_plug_in_preserves_current_watts_within_new_limits(self):
    self.start(start=32, target=60, maximum=35)
    for start, limit, expected in [(25, 55, 32), (40, 55, 40), (25, 30, 30)]:
      ac = TdpScheduler(start, 120, 5, limit, now=self.now, previous=self.scheduler)
      self.assertEqual(ac.watts, expected)

  def test_arbitrary_caps_unwind_one_watt_at_a_time(self):
    for cap in [30, 47.5, 59.94, 72, 90]:
      with self.subTest(cap=cap):
        self.start()
        peak = 28 if cap == 90 else 30
        self.assertEqual(self.window(cap), peak)
        self.assertEqual(self.window(cap), peak)
        self.assertEqual([self.tick(cap, cap * 0.6) for _ in range(5)], [peak] * 4 + [peak - 1])
        self.assertEqual(self.window(cap * 0.95), peak)

  def test_small_gains_accumulate_across_three_watts(self):
    self.start()
    self.assertEqual([self.window(fps) for fps in (110, 111, 112, 113.4)], [26, 27, 28, 29])

  def test_reaching_target_ends_probe_early(self):
    self.start(target=60)
    self.assertEqual([self.window(fps) for fps in (56, 59.94, 60, 60, 56)], [26, 26, 26, 25, 26])

  def test_stable_cap_backs_off_and_changed_scene_reacts(self):
    self.start(minimum=25)
    for delay in (45, 90, 180, 300):
      while self.tick(47.5) == 25:
        self.assertLess(self.now, 750)
      self.assertEqual(self.scheduler.watts, 30)
      self.assertEqual(self.window(47.5), 30)
      self.assertEqual(self.scheduler.retry_up, self.now + delay)
      while self.now + 1 < self.scheduler.retry_up:
        old = self.scheduler.watts
        self.assertIn(self.tick(47.5), [old, old - 1])
      self.assertEqual(self.scheduler.watts, 25)
    self.assertEqual(self.window(40), 30)

  def test_stale_samples_reset_probe_and_only_return_gradually(self):
    self.start()
    self.assertEqual(self.window(47.5), 30)
    self.assertEqual([self.tick(x) for x in (None, 0, float('nan'), None, None)], [30] * 4 + [29])
    self.assertEqual([self.tick(None) for _ in range(5)], [29] * 4 + [28])
    self.assertEqual([self.tick(90) for _ in range(2)], [28, 31])

  def test_failed_write_does_not_advance_the_probe(self):
    self.start(launching=True)
    sample = FrameSample(47.5, 47.5, None)
    self.assertEqual([self.scheduler.update(sample, i) for i in range(1, 7)], [25, 30, 30, 30, 30, 30])
    self.assertEqual(self.scheduler.watts, 25)
    self.scheduler.applied(30, 6)
    self.now = 6
    self.assertEqual(self.window(47.5), 30)

  def test_failed_saving_write_is_not_retried_during_a_drop(self):
    self.start(target=60)
    for _ in range(4):
      self.tick(90)
    self.assertEqual(self.scheduler.update(FrameSample(90, 90, None), 65), 24)
    self.now = 65
    self.assertEqual([self.tick(25), self.tick(25)], [25, 30])

  def test_relative_error_controls_increases_only(self):
    for target in (30, 60, 120):
      for error, step, seconds in ((0.05, 1, 3), (0.10, 2, 3), (0.25, 3, 2), (0.40, 5, 2)):
        with self.subTest(target=target, error=error):
          self.start(target=target)
          fps = target * (1 - error)
          self.assertEqual([self.tick(fps) for _ in range(seconds)], [25] * (seconds - 1) + [25 + step])
          self.start(target=target)
          self.assertEqual([self.tick(target * (1 + error)) for _ in range(5)], [25] * 4 + [24])

  def test_unstable_or_missing_frames_restart_saving_window(self):
    for interruption in (None, 55, 20):
      self.start(target=60)
      trace = [90] * 4 + [interruption] + [90] * 5
      self.assertEqual([self.tick(fps) for fps in trace], [25] * 9 + [24])

  def test_missing_data_breaks_fast_confirmation(self):
    self.start(target=60)
    self.assertEqual([self.tick(fps) for fps in (30, None, 30, 30)], [25, 25, 25, 30])

  def test_large_steps_respect_both_power_bounds(self):
    self.start(start=25, target=60, maximum=27)
    self.assertEqual(self.window(30), 27)
    self.start(start=8, target=60, minimum=7)
    self.assertEqual([self.tick(90) for _ in range(10)], [8] * 4 + [7] * 6)

  def test_acceleration_slows_as_fps_approaches_target(self):
    self.start(start=10, target=60)
    self.assertEqual([self.window(fps) for fps in (30, 45, 55, 59.5)], [15, 18, 19, 19])

  def test_probe_never_exceeds_its_budget_when_scene_gets_heavier(self):
    self.start(target=60)
    self.assertEqual(self.window(56), 26)
    self.assertEqual(self.window(30), 28)
    self.assertEqual(self.window(30), 28)

  def test_failed_saving_restores_watt_and_waits_twenty_seconds(self):
    self.start(target=60)
    self.assertEqual([self.tick(90) for _ in range(5)][-1], 24)
    self.assertEqual(self.window(57.5), 25)
    self.assertEqual([self.tick(120) for _ in range(20)], [25] * 19 + [24])

  def test_loading_screen_to_game_recovers_in_two_samples(self):
    self.start(target=60, maximum=35, launching=True)
    self.assertEqual([self.tick(120) for _ in range(59)], [25] * 59)
    self.assertEqual([self.tick(120) for _ in range(15)], [24] * 5 + [23] * 5 + [22] * 5)
    self.assertEqual([self.tick(fps) for fps in (21, 24, 22, 20)], [22, 25, 25, 30])

  def test_recovery_requires_two_valid_samples_strictly_below_half(self):
    self.start(target=60)
    for _ in range(14):
      self.tick(100)
    self.assertEqual([self.tick(fps) for fps in (20, None, 20, 30)], [23, 23, 23, 28])

  def test_stable_cap_below_half_does_not_keep_resetting_power(self):
    self.start(target=120)
    for _ in range(39):
      self.tick(30)
    self.assertEqual(self.scheduler.watts, 23)
    self.assertEqual(self.window(20), 25)

  def test_recovery_hold_starts_on_successful_write(self):
    self.start(target=60)
    for _ in range(14):
      self.tick(100)
    sample = FrameSample(22, 18, None)
    self.assertEqual([self.scheduler.update(sample, t) for t in range(75, 80)], [23, 25, 25, 25, 25])
    self.scheduler.applied(25, 79)
    self.now = 79
    self.assertEqual([self.tick(100) for _ in range(5)], [25] * 4 + [24])
