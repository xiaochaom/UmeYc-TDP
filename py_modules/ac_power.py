from pathlib import Path

POWER_SUPPLIES = Path('/sys/class/power_supply')


def _read(path):
  try:
    return path.read_text().strip().lower()
  except OSError:
    return ''


def get_ac_power_status():
  # Use the adapter's online flag when available. A battery may report
  # "full" or "not charging" briefly after the adapter goes offline.
  online_states = set()
  battery_supplies = []
  for supply in POWER_SUPPLIES.glob('*'):
    supply_type = _read(supply / 'type')
    if supply_type == 'battery' or supply.name.startswith('BAT'):
      if _read(supply / 'scope') != 'device':
        battery_supplies.append(supply)
    elif (
      supply_type in ('mains', 'wireless') or supply_type.startswith('usb')
      or supply.name.startswith(('AC', 'ADP'))
    ) and _read(supply / 'scope') != 'device':
      online = _read(supply / 'online')
      if online in ('0', '1'):
        online_states.add(online)

  if online_states:
    return '1' in online_states

  battery_states = {_read(supply / 'status') for supply in battery_supplies}
  if battery_states.intersection(('charging', 'full', 'not charging')):
    return True
  if 'discharging' in battery_states:
    return False
  return None
