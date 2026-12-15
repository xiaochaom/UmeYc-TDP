"""Read per-app frame presentation intervals from gamescope_control v6."""
import asyncio
from collections import deque
import math
import os
import socket
import stat
import struct
from time import monotonic

from tdp_scheduler import FrameSample


# Wayland uses native-endian words. Only bind wl_registry and gamescope_control.
DISPLAY = 1
REGISTRY = 2
SYNC = 3
CONTROL = 4
INTERFACE = b'gamescope_control\0'


def message(obj, opcode, payload):
  return struct.pack('=II', obj, (8 + len(payload)) << 16 | opcode) + payload


class GamescopeTelemetry:
  def __init__(self, user_id, app_id):
    self.user_id = user_id
    self.path = f'/run/user/{user_id}/gamescope-0'
    self.app_id = int(app_id)
    self.frames = deque(maxlen=512)
    self.previous_cpu = None
    self.count = 0
    self.error = None

  async def collect(self):
    if not 0 < self.app_id <= 0xffffffff:
      self.error = 'Invalid Steam app ID'
      return
    while True:
      try:
        await self._connect()
      except (OSError, asyncio.IncompleteReadError, ValueError) as exc:
        self.frames.clear()
        self.error = str(exc)
        await asyncio.sleep(3)

  async def _connect(self):
    info = os.stat(self.path, follow_symlinks=False)
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != self.user_id:
      raise ValueError('Unexpected Gamescope socket')
    reader, writer = await asyncio.open_unix_connection(self.path, limit=65536)
    try:
      peer = writer.get_extra_info('socket').getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
      if struct.unpack('=iII', peer)[1] != self.user_id:
        raise ValueError('Unexpected Gamescope user')
      await self._receive(reader, writer)
    finally:
      writer.close()

  async def _receive(self, reader, writer):
    writer.write(message(DISPLAY, 1, struct.pack('=I', REGISTRY)))
    # wl_display.sync marks the end of the initial registry enumeration.
    writer.write(message(DISPLAY, 0, struct.pack('=I', SYNC)))
    request = message(CONTROL, 6, struct.pack('=I', self.app_id))
    bound = False
    while True:
      obj, header = struct.unpack('=II', await reader.readexactly(8))
      size, opcode = header >> 16, header & 0xffff
      if size < 8 or size % 4:
        raise ValueError('Malformed Wayland message')
      payload = await reader.readexactly(size - 8)
      if obj == DISPLAY and opcode == 0:
        raise ValueError('Gamescope protocol error: ' + payload[12:172].rstrip(b'\0').decode(errors='replace'))
      if obj == SYNC and not bound:
        raise ValueError('Missing gamescope_control v6')
      if obj == REGISTRY and opcode == 0 and not bound and len(payload) >= 12:
        name, length = struct.unpack_from('=II', payload)
        if length != len(INTERFACE) or payload[8:8+length] != INTERFACE:
          continue
        if struct.unpack_from('=I', payload, len(payload) - 4)[0] < 6:
          raise ValueError('Gamescope needs control v6')
        binding = struct.pack('=II20sII', name, length, INTERFACE, 6, CONTROL)
        writer.write(message(REGISTRY, 0, binding))
        writer.write(request)
        bound = True
        self.error = None
      elif bound and obj == CONTROL and opcode == 3 and len(payload) == 12:
        app_id, ns = struct.unpack('=IQ', payload)
        if app_id == self.app_id and 0 < ns < 1_000_000_000:
          self.frames.append((monotonic(), ns))
        # Each event consumes exactly one pending request.
        writer.write(request)
        await writer.drain()

  def sample(self, now):
    intervals = [ns for at, ns in self.frames if 0 <= now - at < 1.05]
    self.frames.clear()
    self.count = len(intervals)
    cpu_busy = self._read_cpu_load()
    if self.count < 5:
      return None
    intervals.sort(reverse=True)
    slow = intervals[:math.ceil(self.count / 100)]
    return FrameSample(1e9 * self.count / sum(intervals), 1e9 * len(slow) / sum(slow), cpu_busy)

  def _read_cpu_load(self):
    try:
      with open('/proc/stat') as stream:
        counters = [int(field) for field in stream.readline().split()[1:9]]
      total, idle = sum(counters), counters[3] + counters[4]
    except (OSError, ValueError, IndexError):
      self.previous_cpu = None
      return None
    previous = self.previous_cpu
    self.previous_cpu = (total, idle)
    if previous is None or total <= previous[0] or not 0 <= idle - previous[1] <= total - previous[0]:
      return None
    return 100 * (1 - (idle - previous[1]) / (total - previous[0]))
