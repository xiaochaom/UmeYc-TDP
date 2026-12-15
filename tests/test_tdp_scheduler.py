import unittest

from py_modules.tdp_scheduler import FrameSample, TdpScheduler, auto_settings, is_auto_mode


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
    for _ in range(3):
      watts = self.tick(fps, low)
    return watts

  def test_battery_trace_with_slow_frames(self):
    self.start(start=19, target=60, maximum=35)
    trace = [(73.31, 49.03), (74.01, 49.77), (72.56, 33.88), (74.38, 33.88)]
    self.assertEqual([self.tick(*sample) for sample in trace], [19, 19, 18, 18])

  def test_arbitrary_caps_roll_back_then_save(self):
    for cap in [30, 47.5, 59.94, 72, 90]:
      with self.subTest(cap=cap):
        self.start()
        self.assertEqual([self.window(cap, cap * 0.6) for _ in range(5)], [26, 27, 28, 25, 24])
        self.assertEqual(self.window(cap * 0.95), 25)
        self.assertEqual([self.window(cap) for _ in range(6)], [25] * 6)

  def test_small_gains_accumulate_across_three_watts(self):
    self.start()
    self.assertEqual([self.window(fps) for fps in (80, 80.9, 81.8, 82.7)], [26, 27, 28, 29])

  def test_reaching_target_ends_probe_early(self):
    self.start(target=60)
    self.assertEqual([self.window(fps) for fps in (56, 59.94, 60, 60, 56)], [26, 26, 26, 25, 26])

  def test_near_power_ceiling(self):
    self.start(maximum=27)
    self.assertEqual([self.window(47.5) for _ in range(4)], [26, 27, 25, 24])

  def test_stable_cap_backs_off_and_changed_scene_reacts(self):
    self.start(minimum=25)
    starts = [self.now for _ in range(120) if self.window(47.5) == 26]
    self.assertEqual(starts, [3, 57, 156, 345])
    self.assertEqual(self.window(40), 26)

  def test_stale_samples_reset_the_probe(self):
    self.start()
    self.assertEqual(self.window(47.5), 26)
    self.assertEqual([self.tick(x) for x in (None, 0, float('nan'), None, None)], [26] * 4 + [25])
    self.assertEqual([self.tick(90) for _ in range(3)], [25, 25, 26])

  def test_failed_write_does_not_advance_the_probe(self):
    self.start()
    sample = FrameSample(47.5, 47.5, None)
    self.assertEqual([self.scheduler.update(sample, i) for i in range(1, 7)], [25, 25, 26, 26, 26, 26])
    self.assertEqual(self.scheduler.watts, 25)
    self.scheduler.applied(26, 6)
    self.now = 6
    self.assertEqual(self.window(47.5), 27)
