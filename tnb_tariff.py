# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

"""Backwards-compatible wrapper around tariff.py for Malaysia TNB helpers."""
from typing import Any, Dict

from tariff import calculate_cost, resolve_tariff


def get_effective_rate_rm_per_kwh(tariff_cfg: Dict[str, Any], tier_override: str = "") -> Dict[str, Any]:
    tier_map = {
        "under_800": "my_tnb_under_800",
        "801_to_1500": "my_tnb_801_1500",
        "above_1500": "my_tnb_above_1500",
    }
    preset = tier_map.get(tier_override, tier_override)
    t = resolve_tariff(tariff_cfg, preset_override=preset)
    res = calculate_cost(1.0, t, preset_override=preset)
    return {
        "tier": res["preset"],
        "label": res["preset_name"],
        "effective_rm_per_kwh": res["effective_rate"],
    }


def calculate_cost_rm(kwh: float, tariff_cfg: Dict[str, Any], tier_override: str = "") -> Dict[str, Any]:
    tier_map = {
        "under_800": "my_tnb_under_800",
        "801_to_1500": "my_tnb_801_1500",
        "above_1500": "my_tnb_above_1500",
    }
    preset = tier_map.get(tier_override, tier_override)
    res = calculate_cost(kwh, tariff_cfg, preset_override=preset)
    return {
        "kwh": res["kwh"],
        "cost_rm": res["cost"],
        "rate_rm_per_kwh": res["effective_rate"],
        "tier": res["preset"],
        "tier_label": res["preset_name"],
    }
