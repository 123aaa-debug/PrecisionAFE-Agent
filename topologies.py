"""Trusted Python adapters. Specifications and model responses are data only."""
from dataclasses import dataclass
import json
from typing import Callable

import air8
import ecg
import eeg
import onboard_power
import coin_ntc
import emg
import photo
import pt100
import network


@dataclass(frozen=True)
class Topology:
    fields: dict
    description: str
    calculate: Callable
    build: Callable
    plan_input: str
    summary: Callable | None = None
    optional: frozenset[str] = frozenset()

    def accepts(self, keys):
        return self.fields.keys() - self.optional <= keys <= self.fields.keys()

    def properties(self):
        return {k: {"type": "number", "description": v} if isinstance(v, str) else v
                for k, v in self.fields.items()}


def adc_config(plan, output):
    config = {"adc": plan["adc"]}
    if "gain_total" in plan["analog"]:
        config["gain"] = plan["analog"]["gain_total"]
    (output/"adc-config.json").write_text(json.dumps(config,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def instrument(plan, output, without_eda, audit):
    from sensor_build import build
    adc_config(plan, output)
    return build(plan, output, without_eda, audit)


def microcontroller(plan, output, without_eda, audit):
    from emg_build import build
    adc_config(plan, output)
    return build(plan, output, without_eda)


def simulator(plan, output, without_eda, audit):
    from ecg_build import build
    adc_config(plan, output)
    return build(plan, output, without_eda, audit)


TOPOLOGIES = {
    "air8": Topology(air8.FIELDS, "Integrated 40 kHz air bench board, eight TX and eight RX, discrete FPGA, 5 V JST, USB-C UART, locking FFC, HDMI-A fixed DVI video, board-mounted MCXN947VKLT with eIQ Neutron NPU on an independent 3.3 V rail, connected internally over SPI.",air8.design,air8.build,"air8",optional=frozenset({"board_width_mm","board_height_mm"})),
    "coin_ntc": Topology(coin_ntc.FIELDS,"Micropower board with NTC voltage divider, floating high impedance reader, primary cell only, no adapter or charging.",coin_ntc.design,eeg.build,"coin_ntc"),
    "eeg8": Topology(dict(eeg.FIELDS,power=onboard_power.SCHEMA), "Optional integrated adapter + 1S PowerPath charger. Eight differential EEG simulator channels, ADS1299IPAGR, STM32F405RGT6 SPI2, 5V and 3.3V, UART3, SWD.", eeg.design, eeg.build, "eeg8", optional=frozenset({"power"})),
    "network": Topology(network.FIELDS, network.DESCRIPTION, network.design,
                        network.build, "network", network.summary),
    "ecg": Topology(ecg.FIELDS, "ECG simulator voltage input, INA333 conditioning and ADS1115. "
                    "Omit dimensions for compact 36 x 26 mm. Supply both only for a specified outline.",
                    lambda spec: ecg.design_ecg({k:v for k,v in spec.items() if k != "topology"}),
                    simulator, "ecg-simulator", optional=frozenset({"board_width_mm","board_height_mm"})),
    "emg5": Topology(emg.FIELDS, "Five TRS inputs, ADS1298 and F405, battery-only simulator bench. "
                     "0805 passives, fixed connectors and holes, 60-100 by 80-100 mm.",
                     emg.design_emg, microcontroller, "emg5"),
    "pt100": Topology(pt100.FIELDS, "Four-wire passive Pt100 resistance, ratiometric MAX31865. "
                      "STM32, regulated 5 V, non-isolated Modbus RTU.", pt100.design_pt100, instrument, "pt100"),
    "photo": Topology(photo.FIELDS, "Visible LED and external photodiode current. OPA320 TIA, ADS1115, "
                      "STM32, regulated 5 V, non-isolated Modbus RTU.", photo.design_photo, instrument, "photo"),
}

