import ac_power
import asyncio
from contextlib import suppress
import decky_plugin
import plugin_update
import time
import os
import re
import plugin_timeout
import advanced_options
import power_utils
import cpu_utils
from plugin_settings import bootstrap_profile, merge_tdp_profiles, get_saved_settings, get_tdp_profile, get_active_tdp_profile, set_setting as persist_setting
from gpu_utils import get_gpu_frequency_range
import plugin_utils
import migrations
import steam_info
import device_utils
from devices import lenovo
import charge_limit
import i18n
from frame_telemetry import GamescopeTelemetry
from tdp_scheduler import DESKTOP_MAX, TdpScheduler, desktop_tdp, is_auto_mode

class Plugin:
  _current_game_id = 'default'
  _running_app_id = 'default'
  _power_monitor = None
  _on_ac_power = False
  _auto_task = None
  _auto_key = None
  _auto_scheduler = None
  _auto_fps = None
  _applied_watts = None
  _last_tdp_attempt = 0
  _suspended = False

  async def log_info(self, info):
    decky_plugin.logger.info(info)

  async def is_steam_running(self):
    return steam_info.is_steam_running()

  async def get_power_control_info(self):
    response = {
      'powerControlsEnabled': False,
      "eppOptions": [],
      "powerGovernorOptions": [],
      "scalingDriver": '',
      'supportsCpuBoost': False,
      'deviceName': ''
    }
    try:
      with plugin_timeout.time_limit(5):
        pstate_status = cpu_utils.get_pstate_status()
        response['pstateStatus'] = pstate_status
        if pstate_status == 'passive' and device_utils.is_intel():
          cpu_utils.set_pstate_active()
          response['pstateStatus'] = 'active'

        response['deviceName'] = device_utils.get_device_name()
        response['supportsSmt'] = cpu_utils.supports_smt()
        response['scalingDriver'] = cpu_utils.get_scaling_driver()
        response['supportsCpuBoost'] = cpu_utils.supports_cpu_boost()
        response['powerControlsEnabled'] = power_utils.power_controls_enabled()
        if response['powerControlsEnabled']:
          response['eppOptions'] = power_utils.get_available_epp_options()
          response['powerGovernorOptions'] = power_utils.get_available_governor_options()
    except Exception as e:
      decky_plugin.logger.error(f'{__name__} get_power_control_info {e}')
    return response

  async def get_settings(self):
    try:
      migrations.migrate_ac_tdp_profiles()
      migrations.normalize_manual_tdp_profiles()
      settings = get_saved_settings()
      try:
        with plugin_timeout.time_limit(5):
          bounds = cpu_utils.get_auto_tdp_bounds(DESKTOP_MAX)
          settings = {**settings, 'desktopTdp': desktop_tdp(settings.get('desktopTdp'), bounds),
                      'desktopBounds': bounds}
          settings['advancedOptions'] = advanced_options.get_advanced_options()

          settings['supportsCustomAcPowerManagement'] = ac_power.get_ac_power_status() is not None
          settings['cpuVendor'] = device_utils.get_cpu_manufacturer()

          if device_utils.is_intel():
            # hardcode min/max TDP values for Intel
            min_tdp, max_tdp = cpu_utils.get_intel_tdp_limits()
            settings['maxTdp'] = max_tdp
            settings['minTdp'] = min_tdp
          else:
            # firmware-declared per-device TDP range (e.g. Lenovo Legion WMI).
            # setdefault so a user's saved custom range is not overwritten.
            tdp_range = cpu_utils.get_default_tdp_range()
            if tdp_range:
              dev_min, dev_max = tdp_range
              settings.setdefault('minTdp', dev_min)
              settings.setdefault('maxTdp', dev_max)

          gpu_min, gpu_max = get_gpu_frequency_range()
          if (gpu_min and gpu_max):
            settings['minGpuFrequency'] = gpu_min
            settings['maxGpuFrequency'] = gpu_max
      except Exception as e:
        decky_plugin.logger.error(f"main#get_settings failed to get info {e}")

      settings['systemLanguage'] = i18n.get_steam_lang()
      settings['pluginVersionNum'] = f'{decky_plugin.DECKY_PLUGIN_VERSION}'
      return settings
    except Exception as e:
      decky_plugin.logger.error(f"get_settings failed to get settings {e}")

  async def set_setting(self, name: str, value):
    try:
      if name == "advanced":
        advanced_options.handle_advanced_option_change(value)
      result = persist_setting(name, value)
      if name == 'advanced' and not self._suspended:
        self._apply_profile_tdp(get_active_tdp_profile(self._current_game_id))
      return result
    except Exception as e:
      decky_plugin.logger.error(f"error failed to set_setting {name}={value} {e}")

  async def set_values_for_game_id(self, gameId):
    profile = get_tdp_profile(gameId)
    if profile:
      self._apply_profile_tdp(profile)
      plugin_utils.set_values_for_tdp_profile(profile, set_tdp=False)
  
  async def persist_tdp(self, tdp, gameId):
    bootstrap_profile(gameId)
    merge_tdp_profiles({gameId: {'tdp': tdp}})
    await self.set_values_for_game_id(gameId)

  async def persist_gpu(self, minGpuFrequency, maxGpuFrequency, gameId):
    plugin_utils.persist_gpu(minGpuFrequency, maxGpuFrequency, gameId)

  async def set_power_governor(self, powerGovernorInfo, gameId):
    scaling_driver = powerGovernorInfo.get('scalingDriver')
    powerGovernor = powerGovernorInfo.get('powerGovernor')

    tdp_profiles = {
      f'{gameId}': {
        'powerControls': {
          f'{scaling_driver}': {
            'powerGovernor': powerGovernor
          }
        }
      }
    }
    merge_tdp_profiles(tdp_profiles)

    tdp_profile = get_tdp_profile(gameId)
    if tdp_profile:
      plugin_utils.set_power_governor_for_tdp_profile(tdp_profile)

  async def set_epp(self, eppInfo, gameId):
    scaling_driver = eppInfo.get('scalingDriver')
    epp = eppInfo.get('epp')

    tdp_profiles = {
      f'{gameId}': {
        'powerControls': {
          f'{scaling_driver}': {
            'epp': epp
          }
        }
      }
    }
    merge_tdp_profiles(tdp_profiles)

    tdp_profile = get_tdp_profile(gameId)
    if tdp_profile and scaling_driver and epp:
      plugin_utils.set_epp_for_tdp_profile(tdp_profile)

  async def persist_smt(self, smt, gameId):
      tdp_profiles = {
          f'{gameId}': {
              'smt': smt
          }
      }
      merge_tdp_profiles(tdp_profiles)

      tdp_profile = get_tdp_profile(gameId)

      cpu_utils.set_smt(smt)
      time.sleep(0.3)
      plugin_utils.set_power_governor_for_tdp_profile(tdp_profile)
      plugin_utils.set_cpu_boost_for_tdp_profile(tdp_profile)


  async def on_suspend(self):
    decky_plugin.logger.info(f'main#on_suspend started')
    self._suspended = True
    self._stop_auto()
    cpu_utils.set_smt(True)
    decky_plugin.logger.info(f'main#on_suspend complete')

  async def on_resume(self):
    decky_plugin.logger.info(f'main#on_resume started')
    if device_utils.is_legion_go():
      lenovo.invalidate_platform_profile_cache()
      lenovo.wait_for_wmi_ready(timeout_seconds=10)
    self._suspended = False
    self._applied_watts = None
    self._stop_auto()
    if not advanced_options.get_setting(advanced_options.DefaultSettings.FORCE_DISABLE_TDP_ON_RESUME.value):
      profile = get_active_tdp_profile(self._current_game_id)
      if self._running_app_id == 'default' or is_auto_mode(profile):
        self._apply_profile_tdp(profile)
    decky_plugin.logger.info(f'main#on_resume complete')

  async def persist_cpu_boost(self, cpuBoost, gameId):
    tdp_profiles = {
      f'{gameId}': {
        'cpuBoost': cpuBoost
      }
    }
    merge_tdp_profiles(tdp_profiles)

    return await self.set_values_for_game_id(gameId)
  
  async def get_latest_version_num(self):
    return plugin_update.get_latest_version()

  async def poll_tdp(self, currentGameId: str):
    if currentGameId != self._current_game_id and self._running_app_id != 'default':
      return False
    tdp_profile = get_active_tdp_profile(currentGameId)
    try:
      with plugin_timeout.time_limit(3):
        self._apply_profile_tdp(tdp_profile, reapply=True)
        plugin_utils.set_values_for_tdp_profile(tdp_profile, set_tdp=False)
    except Exception as e:
      decky_plugin.logger.error(f'main#poll_tdp file timeout {e}')
      return False

    return True      

  async def save_tdp(self, tdpProfiles, currentGameId, advanced, enableTdpProfiles=None, runningAppId=None, desktopTdp=None):
    try:
      settings = {}
      if isinstance(advanced, dict) and advanced:
        settings['advanced'] = {**(get_saved_settings().get('advanced') or {}), **advanced}
      if enableTdpProfiles is not None:
        settings['enableTdpProfiles'] = enableTdpProfiles
      if desktopTdp is not None:
        settings['desktopTdp'] = desktop_tdp(desktopTdp, cpu_utils.get_auto_tdp_bounds(DESKTOP_MAX))
      merge_tdp_profiles(tdpProfiles, **settings)

      self._current_game_id = currentGameId
      app_id = runningAppId if runningAppId is not None else currentGameId
      self._running_app_id = app_id if isinstance(app_id, str) and re.fullmatch(r'[0-9]{1,10}', app_id) else 'default'
      tdp_profile = get_active_tdp_profile(currentGameId)

      try:
        with plugin_timeout.time_limit(3):
          self._apply_profile_tdp(tdp_profile)
          plugin_utils.set_values_for_tdp_profile(tdp_profile, set_tdp=False)
      except Exception as e:
        decky_plugin.logger.error(f'main#save_tdp file timeout {e}')

    except Exception as e:
      decky_plugin.logger.error(e)

  async def set_max_tdp(self):
    settings = get_saved_settings()
    max_tdp = settings.get('maxTdp')
    if (max_tdp and max_tdp > 10):
      profile = get_active_tdp_profile(self._current_game_id)
      if self._running_app_id != 'default' and not is_auto_mode(profile) and not self._suspended:
        watts = plugin_utils.get_profile_tdp({**profile, 'tdp': max_tdp, 'acTdp': max_tdp}, ac_power.get_ac_power_status())
        self._write_tdp(watts)

  def _stop_auto(self):
    if self._auto_task is not None:
      self._auto_task.cancel()
    self._auto_task = None
    self._auto_key = None
    self._auto_scheduler = None
    self._auto_fps = None

  def _write_tdp(self, watts):
    self._last_tdp_attempt = time.monotonic()
    if plugin_utils.write_tdp(watts):
      self._applied_watts = watts
      return True
    self._applied_watts = None
    return False

  def _apply_profile_tdp(self, profile, on_ac_power=None, reapply=False):
    if on_ac_power is not None:
      self._on_ac_power = on_ac_power
    if self._suspended or not advanced_options.tdp_control_enabled():
      self._stop_auto()
      self._applied_watts = None
      return
    # An unreadable adapter is not an unplug event.
    if on_ac_power is None:
      status = ac_power.get_ac_power_status()
      if status is not None:
        self._on_ac_power = status
    on_ac_power = self._on_ac_power
    if self._running_app_id == 'default':
      self._stop_auto()
      watts = desktop_tdp(get_saved_settings().get('desktopTdp'), cpu_utils.get_auto_tdp_bounds(DESKTOP_MAX))
    elif not is_auto_mode(profile):
      self._stop_auto()
      watts = plugin_utils.get_profile_tdp(profile, on_ac_power)
    else:
      settings = plugin_utils.get_auto_profile_settings(profile, on_ac_power)
      key = (self._running_app_id, self._current_game_id, on_ac_power, settings)
      if self._auto_key != key:
        previous = self._auto_scheduler if self._auto_key and self._auto_key[0] == self._running_app_id else None
        unplugged = previous is not None and self._auto_key[2] and not on_ac_power
        self._stop_auto()
        self._auto_key = key
        self._auto_scheduler = TdpScheduler(settings.start, settings.target, settings.minimum, settings.maximum,
                                            previous=previous, unplugged=unplugged)
        self._auto_task = asyncio.create_task(self._run_auto(self._auto_scheduler, self._running_app_id, on_ac_power))
      watts = self._auto_scheduler.watts
    if watts != self._applied_watts or (reapply and self._auto_scheduler is None):
      self._write_tdp(watts)

  async def _run_auto(self, scheduler, app_id, on_ac_power):
    try:
      user_id = os.stat(decky_plugin.DECKY_USER_HOME).st_uid
    except OSError as e:
      decky_plugin.logger.error(f'main#auto_tdp telemetry: {e}')
      return
    telemetry = GamescopeTelemetry(user_id, app_id)
    collector = asyncio.create_task(telemetry.collect())
    try:
      while True:
        await asyncio.sleep(1)
        now = time.monotonic()
        sample = telemetry.sample(now)
        self._auto_fps = round(sample.fps, 1) if sample else None
        if self._applied_watts is None and now - self._last_tdp_attempt < 5:
          continue
        watts = scheduler.update(sample, now)
        if watts != self._applied_watts:
          current_power = ac_power.get_ac_power_status()
          if current_power is not None and current_power != on_ac_power:
            self._apply_profile_tdp(get_active_tdp_profile(self._current_game_id), current_power)
            return
          if self._write_tdp(watts):
            scheduler.applied(watts, now)
    finally:
      collector.cancel()
      with suppress(asyncio.CancelledError):
        await collector

  async def get_auto_tdp_status(self):
    return {
      'watts': self._applied_watts,
      'sampling': self._auto_fps is not None,
      'fps': self._auto_fps,
      'appId': self._running_app_id,
    }

  async def ota_update(self):
    # trigger ota update
    try:
      with plugin_timeout.time_limit(15):
        return plugin_update.ota_update()
    except Exception as e:
      decky_plugin.logger.error(e)

  async def reset_settings(self):
    try:
      with plugin_timeout.time_limit(15):
        return plugin_update.reset_settings()
    except Exception as e:
      decky_plugin.logger.error(e)

  async def check_ryzenadj_coall(self):
    try:
      with plugin_timeout.time_limit(15):
        migrations.check_ryzenadj_coall_support(force_check=True)
        return plugin_update.restart_decky_loader()
    except Exception as e:
      decky_plugin.logger.error(e)

  async def supports_custom_ac_power_management(self):
    return ac_power.get_ac_power_status() is not None

  async def get_ac_power_status(self):
    status = ac_power.get_ac_power_status()
    return str(int(status)) if status is not None else None

  async def _monitor_power_source(self):
    initial_power = ac_power.get_ac_power_status()
    if initial_power is not None and self._applied_watts is None:
      self._on_ac_power = initial_power
    while True:
      await asyncio.sleep(2)
      try:
        current_power = ac_power.get_ac_power_status()
        if current_power is not None and current_power != self._on_ac_power:
          profile = get_active_tdp_profile(self._current_game_id)
          self._apply_profile_tdp(profile, current_power)
      except Exception as e:
        decky_plugin.logger.error(f'main#monitor_power_source {e}')

  # Asyncio-compatible long-running code, executed in a task when the plugin is loaded
  async def _main(self):
    decky_plugin.logger.info("UmeYc-TDP Starting")
    migrations.check_ryzenadj_coall_support()
    if charge_limit.supports_charge_limit():
      charge_limit.initialize_charge_limit()
    self._power_monitor = asyncio.create_task(self._monitor_power_source())

  # Function called first during the unload process, utilize this to handle your plugin being removed
  async def _unload(self):
    decky_plugin.logger.info("UmeYc-TDP Unloading")
    self._stop_auto()
    if self._power_monitor is not None:
      self._power_monitor.cancel()
      with suppress(asyncio.CancelledError):
        await self._power_monitor
      self._power_monitor = None

  async def _uninstall(self):
    decky_plugin.logger.info("UmeYc-TDP Uninstalling")
    pass

  # Migrations that should be performed before entering `_main()`.
  async def _migration(self):
    decky_plugin.logger.info("Migrating")

    # migrations.migrate_smt()
    # migrations.migrate_gpu_mode()
