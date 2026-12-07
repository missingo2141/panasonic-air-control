r"""Run with .venv\Scripts\python.exe -m unittest discover -s tests"""
import asyncio
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import control as app
from aio_panasonic_comfort_cloud import ChangeRequestBuilder, constants as C
from aio_panasonic_comfort_cloud.panasonicdevice import PanasonicDevice, PanasonicDeviceInfo
from aio_panasonic_comfort_cloud.testdata import return_data


def make_device(power=C.Power.On, eco=C.EcoMode.Auto):
    info=PanasonicDeviceInfo({'deviceGuid':'test-unit','deviceName':'Test room','deviceModuleNumber':'Test model','deviceType':'1'})
    data=return_data()
    data['parameters'].update(operate=power.value,ecoMode=eco.value)
    return PanasonicDevice(info,data)

class StatusTests(unittest.TestCase):
    def test_powerful_and_quiet_have_text_and_distinct_colours(self):
        powerful=app.front_state(app.snapshot(make_device(eco=C.EcoMode.Powerful)))
        quiet=app.front_state(app.snapshot(make_device(eco=C.EcoMode.Quiet)))
        self.assertIn('Powerful: ON',powerful['powerful'][0])
        self.assertIn('Quiet: OFF',powerful['quiet'][0])
        self.assertIn('Quiet: ON',quiet['quiet'][0])
        self.assertNotEqual(powerful['powerful'][2],quiet['quiet'][2])
    def test_off_unit_does_not_claim_boost_is_running(self):
        state=app.front_state(app.snapshot(make_device(C.Power.Off,C.EcoMode.Powerful)))
        self.assertIn('Powerful: OFF',state['powerful'][0])
        self.assertEqual(state['fan_level'],0)
    def test_fan_low_high_auto(self):
        data=app.snapshot(make_device())
        for speed,expected in [('Low',1),('Mid',3),('High',5),('Auto',0)]:
            data['fan']=speed
            self.assertEqual(app.front_state(data)['fan_level'],expected)
            self.assertIn('Fan:',app.front_state(data)['fan'][0])
    def test_missing_and_zero_temperatures(self):
        self.assertEqual(app.temperature_text(None),'Not reported')
        self.assertEqual(app.temperature_text(0),'0°C')
        self.assertEqual(app.temperature_color(None),'#64748b')
    def test_unsupported_quiet(self):
        d=make_device(); d.features.quiet_mode=False
        self.assertIn('unavailable',app.front_state(app.snapshot(d))['quiet'][0])

class CommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device=make_device()
        self.requests=[]
        self.backend=object.__new__(app.Backend)
        self.backend.devices=[self.device.info]
        async def send(device,payload): self.requests.append(deepcopy(payload))
        self.backend.client=SimpleNamespace(get_device=AsyncMock(return_value=self.device),
            new_change_request=lambda d:ChangeRequestBuilder(d,auto_power_on=False),set_device_raw=send)
    async def operate(self,action,enabled):
        with patch('asyncio.sleep',new=AsyncMock()):
            await self.backend.operate(self.device.info.id,action,enabled)
    async def test_powerful_on_and_off(self):
        await self.operate('powerful',True)
        self.assertEqual(self.requests[-1],{'ecoMode':C.EcoMode.Powerful.value})
        self.device.parameters.eco_mode=C.EcoMode.Powerful
        await self.operate('powerful',False)
        self.assertEqual(self.requests[-1],{'ecoMode':C.EcoMode.Auto.value})
    async def test_quiet_on_and_off(self):
        await self.operate('quiet',True)
        self.assertEqual(self.requests[-1],{'ecoMode':C.EcoMode.Quiet.value})
        self.device.parameters.eco_mode=C.EcoMode.Quiet
        await self.operate('quiet',False)
        self.assertEqual(self.requests[-1],{'ecoMode':C.EcoMode.Auto.value})
    async def test_switch_quiet_to_powerful(self):
        self.device.parameters.eco_mode=C.EcoMode.Quiet
        await self.operate('powerful',True)
        self.assertEqual(self.requests[-1],{'ecoMode':C.EcoMode.Powerful.value})
    async def test_stale_off_request_preserves_other_mode(self):
        self.device.parameters.eco_mode=C.EcoMode.Quiet
        await self.operate('powerful',False)
        self.assertEqual(self.requests,[])
    async def test_off_unit_cannot_be_started_by_boost(self):
        self.device.parameters.power=C.Power.Off
        with self.assertRaises(ValueError): await self.operate('powerful',True)
        self.assertEqual(self.requests,[])
    async def test_unsupported_mode_blocked(self):
        self.device.features.quiet_mode=False
        with self.assertRaises(ValueError): await self.operate('quiet',True)
        self.assertEqual(self.requests,[])
    async def test_refresh_is_read_only(self):
        await self.operate('refresh',None)
        self.assertEqual(self.requests,[])

if __name__=='__main__': unittest.main()
