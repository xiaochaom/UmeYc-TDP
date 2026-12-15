import decky_plugin
from plugin_settings import merge_tdp_profiles, get_saved_settings, set_setting
import device_utils
import ryzenadj

def check_ryzenadj_coall_support(force_check=False):
  if not device_utils.is_intel():
    try:
      settings = get_saved_settings()
      if force_check or settings.get('supportsRyzenadjCoall', None) == None:
        undervolt_supported = bool(ryzenadj._set_ryzenadj_undervolt(0))

        set_setting('supportsRyzenadjCoall', undervolt_supported)
    except Exception as e:
      decky_plugin.logger.error(f"{__name__} error while checking undervolt support {e}")

def migrate_ac_tdp_profiles():
  settings = get_saved_settings()
  advanced = dict(settings.get('advanced') or {})
  if 'acPowerProfiles' not in advanced and 'maxTdpOnAcPower' not in advanced:
    return

  legacy_enabled = advanced.pop('acPowerProfiles', False)
  use_max_tdp = advanced.pop('maxTdpOnAcPower', False)
  profiles = settings.get('tdpProfiles') or {}
  updates = {}
  if legacy_enabled:
    for legacy_id, legacy_profile in profiles.items():
      if not legacy_id.endswith('-ac-power') or 'tdp' not in legacy_profile:
        continue
      game_id = legacy_id[:-len('-ac-power')]
      profile = profiles.get(game_id, {})
      if 'acTdpEnabled' in profile:
        continue
      watts = settings.get('maxTdp', legacy_profile['tdp']) if use_max_tdp else legacy_profile['tdp']
      updates[game_id] = {
        **(profile or profiles.get('default', {})),
        'acTdpEnabled': True,
        'acTdp': watts,
      }

  merge_tdp_profiles(updates, advanced=advanced)

def normalize_manual_tdp_profiles():
  profiles = get_saved_settings().get('tdpProfiles') or {}
  updates = {}
  for game_id, profile in profiles.items():
    if game_id.endswith('-ac-power') or not isinstance(profile, dict):
      continue
    watts = profile.get('tdp')
    if type(watts) in (int, float) and 50 < watts < float('inf'):
      updates[game_id] = {'tdp': 50}
      if 'acTdp' not in profile:
        updates[game_id].update(acTdp=min(120, round(watts)), acTdpEnabled=False)
  if updates:
    merge_tdp_profiles(updates)

# def migrate_smt():
#   try:
#     settings = get_saved_settings()
#     if not settings.get('tdpProfiles'):
#       settings['tdpProfiles'] = {}
#     tdp_profiles = settings.get('tdpProfiles')

#     for game_id in tdp_profiles:
#       profile = tdp_profiles[game_id]

#       smt = profile.get('smt', None)

#       if not isinstance(smt, bool):
#         profile['smt'] = True

#     merge_tdp_profiles(tdp_profiles)
#   except Exception as e:
#     decky_plugin.logger.error(f"{__name__} error while setting default smt values {e}")

# def migrate_gpu_mode():
#   try:
#     settings = get_saved_settings()
#     if not settings.get('tdpProfiles'):
#       settings['tdpProfiles'] = {}
#     tdp_profiles = settings.get('tdpProfiles')

#     for game_id in tdp_profiles:
#       profile = tdp_profiles[game_id]

#       mode = profile.get('gpuMode', None)

#       if mode == 'PERFORMANCE':
#         profile['gpuMode'] = 'BALANCE'

#     merge_tdp_profiles(tdp_profiles)
#   except Exception as e:
#     decky_plugin.logger.error(f"{__name__} error while setting default smt values {e}")
