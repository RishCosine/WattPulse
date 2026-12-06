# Copyright (c) 2026 Farish Syahmi (RishCosine). All Rights Reserved.
# Licensed under the WattPulse Source-Available Non-Commercial License (see LICENSE).
# Official repository: https://github.com/RishCosine/WattPulse

from typing import Any, Dict, List, Optional, Tuple

# Piecewise-linear (load_fraction, efficiency) curves for desktop PSUs.
# Accounts for lower efficiency at very light idle loads (e.g. 5-15% of rated watts).
PSU_CURVES: Dict[str, List[Tuple[float, float]]] = {
    "80plus_standard": [(0.05, 0.72), (0.10, 0.78), (0.20, 0.81), (0.50, 0.84), (1.00, 0.81)],
    "80plus_bronze": [(0.05, 0.75), (0.10, 0.81), (0.20, 0.84), (0.50, 0.87), (1.00, 0.84)],
    "80plus_silver": [(0.05, 0.78), (0.10, 0.83), (0.20, 0.87), (0.50, 0.90), (1.00, 0.87)],
    "80plus_gold": [(0.05, 0.80), (0.10, 0.85), (0.20, 0.89), (0.50, 0.92), (1.00, 0.89)],
    "80plus_platinum": [(0.05, 0.83), (0.10, 0.88), (0.20, 0.91), (0.50, 0.94), (1.00, 0.91)],
}

PSU_RATING_LABELS: Dict[str, str] = {
    "80plus_standard": "80 PLUS White / Standard",
    "80plus_bronze": "80 PLUS Bronze",
    "80plus_silver": "80 PLUS Silver",
    "80plus_gold": "80 PLUS Gold",
    "80plus_platinum": "80 PLUS Platinum",
    "fixed": "Fixed Manual Efficiency",
}

REGION_PRESETS: Dict[str, Dict[str, Any]] = {
    "my_tnb_under_800": {
        "name": "Malaysia — TNB Peninsular (≤ 800 kWh/mo)",
        "currency": "RM",
        "mode": "flat",
        "flat_rate": 0.4443,
        "peak_rate": 0.4592,
        "offpeak_rate": 0.4183,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "RP4 base 44.43 sen/kWh; ≤800 kWh exempt from AFA, SST & RM10 retail charge.",
    },
    "my_tnb_801_1500": {
        "name": "Malaysia — TNB Peninsular (801–1,500 kWh/mo)",
        "currency": "RM",
        "mode": "flat",
        "flat_rate": 0.4443,
        "peak_rate": 0.4592,
        "offpeak_rate": 0.4183,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 8.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "RP4 base 44.43 sen/kWh + 8% Service Tax (SST) + optional AFA.",
    },
    "my_tnb_above_1500": {
        "name": "Malaysia — TNB Peninsular (> 1,500 kWh/mo)",
        "currency": "RM",
        "mode": "flat",
        "flat_rate": 0.5443,
        "peak_rate": 0.5592,
        "offpeak_rate": 0.5183,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 8.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "RP4 >1,500 kWh energy tier (54.43 sen/kWh) + 8% SST + optional AFA.",
    },
    "my_tnb_tou": {
        "name": "Malaysia — TNB Time-of-Use (Peak 14:00–22:00)",
        "currency": "RM",
        "mode": "tou",
        "flat_rate": 0.4443,
        "peak_rate": 0.4592,
        "offpeak_rate": 0.4183,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "Peak 14:00–22:00 vs Off-Peak rates calculated from sample timestamps.",
    },
    "my_sesb": {
        "name": "Malaysia — Sabah (SESB Domestic Tiered)",
        "currency": "RM",
        "mode": "tiered",
        "flat_rate": 0.33,
        "peak_rate": 0.33,
        "offpeak_rate": 0.33,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [[100, 0.175], [100, 0.185], [100, 0.33], [200, 0.445], [None, 0.47]],
        "notes": "Sabah SESB progressive blocks (set Household Baseline kWh to match your home usage).",
    },
    "my_seb": {
        "name": "Malaysia — Sarawak (SEB Domestic Tiered)",
        "currency": "RM",
        "mode": "tiered",
        "flat_rate": 0.25,
        "peak_rate": 0.25,
        "offpeak_rate": 0.25,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [[100, 0.18], [50, 0.22], [50, 0.25], [100, 0.27], [100, 0.295], [None, 0.315]],
        "notes": "Sarawak Energy residential progressive blocks.",
    },
    "sg_sp": {
        "name": "Singapore — SP Group",
        "currency": "S$",
        "mode": "flat",
        "flat_rate": 0.3247,
        "peak_rate": 0.3247,
        "offpeak_rate": 0.3247,
        "peak_start_hour": 7,
        "peak_end_hour": 23,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 9.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "SP Group regulated tariff + 9% GST.",
    },
    "id_pln": {
        "name": "Indonesia — PLN (1300VA+ Non-Subsidized)",
        "currency": "Rp",
        "mode": "flat",
        "flat_rate": 1444.70,
        "peak_rate": 1444.70,
        "offpeak_rate": 1444.70,
        "peak_start_hour": 17,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "PLN R-1/TR 1300VA–2200VA standard rate.",
    },
    "th_mea": {
        "name": "Thailand — MEA / PEA Avg",
        "currency": "฿",
        "mode": "flat",
        "flat_rate": 4.18,
        "peak_rate": 4.18,
        "offpeak_rate": 4.18,
        "peak_start_hour": 9,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 7.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "Thailand average Ft-adjusted rate + 7% VAT.",
    },
    "ph_meralco": {
        "name": "Philippines — Meralco Avg",
        "currency": "₱",
        "mode": "flat",
        "flat_rate": 12.00,
        "peak_rate": 12.00,
        "offpeak_rate": 12.00,
        "peak_start_hour": 9,
        "peak_end_hour": 21,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "Philippines Meralco typical all-in residential kWh rate.",
    },
    "us_avg": {
        "name": "United States — Residential Avg",
        "currency": "$",
        "mode": "flat",
        "flat_rate": 0.17,
        "peak_rate": 0.24,
        "offpeak_rate": 0.12,
        "peak_start_hour": 16,
        "peak_end_hour": 21,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "US national average (~17 cents/kWh); customize for your state/utility.",
    },
    "uk_ofgem": {
        "name": "United Kingdom — Ofgem Cap Avg",
        "currency": "£",
        "mode": "flat",
        "flat_rate": 0.25,
        "peak_rate": 0.28,
        "offpeak_rate": 0.14,
        "peak_start_hour": 7,
        "peak_end_hour": 23,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 5.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "UK typical unit rate + 5% VAT.",
    },
    "eu_avg": {
        "name": "European Union — Avg",
        "currency": "€",
        "mode": "flat",
        "flat_rate": 0.29,
        "peak_rate": 0.34,
        "offpeak_rate": 0.21,
        "peak_start_hour": 8,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "EU household all-in average (€/kWh).",
    },
    "au_avg": {
        "name": "Australia — Residential Avg",
        "currency": "A$",
        "mode": "flat",
        "flat_rate": 0.33,
        "peak_rate": 0.45,
        "offpeak_rate": 0.22,
        "peak_start_hour": 15,
        "peak_end_hour": 21,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 10.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "Australia typical usage rate + 10% GST.",
    },
    "jp_avg": {
        "name": "Japan — Residential Avg",
        "currency": "¥",
        "mode": "flat",
        "flat_rate": 31.0,
        "peak_rate": 36.0,
        "offpeak_rate": 24.0,
        "peak_start_hour": 7,
        "peak_end_hour": 23,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 10.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [],
        "notes": "Japan typical residential rate + 10% consumption tax.",
    },
    "custom": {
        "name": "Custom / Special Case",
        "currency": "RM",
        "mode": "flat",
        "flat_rate": 0.4443,
        "peak_rate": 0.50,
        "offpeak_rate": 0.30,
        "peak_start_hour": 14,
        "peak_end_hour": 22,
        "surcharge_per_kwh": 0.0,
        "tax_pct": 0.0,
        "fixed_monthly_charge": 0.0,
        "household_baseline_kwh": 0.0,
        "tiered_blocks": [[100, 0.20], [200, 0.35], [None, 0.50]],
        "notes": "Configure your own currency, flat/ToU/tiered rates, surcharge, tax, and fixed fee.",
    },
}


def get_psu_efficiency(dc_watts: float, hw_cfg: Dict[str, Any]) -> float:
    """Interpolate PSU AC-to-DC efficiency from load fraction or return manual efficiency."""
    rating = str(hw_cfg.get("psu_rating") or "80plus_bronze").strip()
    if rating == "fixed" or rating not in PSU_CURVES:
        eff = float(hw_cfg.get("psu_efficiency", 0.88))
        return max(0.50, min(0.99, eff))

    rated_w = max(200.0, float(hw_cfg.get("psu_rated_watts", 650.0)))
    load_frac = max(0.05, min(1.0, dc_watts / rated_w))
    curve = PSU_CURVES[rating]

    for idx in range(len(curve) - 1):
        x0, y0 = curve[idx]
        x1, y1 = curve[idx + 1]
        if load_frac <= x1:
            t = (load_frac - x0) / max(1e-9, (x1 - x0))
            return round(y0 + t * (y1 - y0), 4)
    return curve[-1][1]


def estimate_wall_watts(cpu_w: float, gpu_w: float, hw_cfg: Dict[str, Any]) -> Tuple[float, float, float]:
    """Return (estimated_wall_w, system_overhead_w, psu_efficiency)."""
    overhead_w = max(0.0, float(hw_cfg.get("system_overhead_watts", 18.0)))
    cal_mult = max(0.5, min(2.0, float(hw_cfg.get("calibration_multiplier", 1.0))))
    dc_w = max(0.0, float(cpu_w)) + max(0.0, float(gpu_w)) + overhead_w
    psu_eff = get_psu_efficiency(dc_w, hw_cfg)
    wall_w = (dc_w / psu_eff) * cal_mult
    return round(wall_w, 2), round(overhead_w, 2), round(psu_eff, 4)


def resolve_tariff(tariff_cfg: Dict[str, Any], preset_override: str = "") -> Dict[str, Any]:
    """Merge selected preset defaults with saved custom overrides."""
    preset_key = (preset_override or tariff_cfg.get("preset") or "my_tnb_under_800").strip()
    if preset_key not in REGION_PRESETS:
        preset_key = "custom"

    base = dict(REGION_PRESETS[preset_key])

    # When switching to a named preset via preset_override, use that preset's rates directly.
    # When using saved config (no override or preset_key == "custom"), apply user overrides.
    if not preset_override or preset_key == tariff_cfg.get("preset"):
        for k in (
            "currency",
            "mode",
            "flat_rate",
            "peak_rate",
            "offpeak_rate",
            "peak_start_hour",
            "peak_end_hour",
            "surcharge_per_kwh",
            "tax_pct",
            "fixed_monthly_charge",
            "household_baseline_kwh",
            "tiered_blocks",
        ):
            if k in tariff_cfg and tariff_cfg[k] is not None:
                base[k] = tariff_cfg[k]

    base["preset"] = preset_key
    return base


def _compute_peak_fraction(peak_start: int, peak_end: int) -> float:
    if peak_start == peak_end:
        return 0.0
    if peak_start < peak_end:
        hours = peak_end - peak_start
    else:
        hours = (24 - peak_start) + peak_end
    return max(0.0, min(1.0, hours / 24.0))


def _calc_tiered_energy_cost(kwh: float, baseline_kwh: float, blocks: List[Any], fallback_rate: float) -> float:
    """Calculate marginal cost of `kwh` stacked after `baseline_kwh` across progressive blocks."""
    if kwh <= 0:
        return 0.0
    if not blocks:
        return kwh * fallback_rate

    parsed: List[Tuple[Optional[float], float]] = []
    for item in blocks:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            cap = None if item[0] in (None, "", 0) and item[0] is None else (float(item[0]) if item[0] is not None else None)
            rate = float(item[1])
            parsed.append((cap, rate))

    if not parsed:
        return kwh * fallback_rate

    start_pos = max(0.0, float(baseline_kwh))
    end_pos = start_pos + kwh
    cursor = 0.0
    total = 0.0

    for cap, rate in parsed:
        block_end = float("inf") if cap is None else (cursor + cap)
        overlap_start = max(cursor, start_pos)
        overlap_end = min(block_end, end_pos)
        if overlap_end > overlap_start:
            total += (overlap_end - overlap_start) * rate
        cursor = block_end
        if cursor >= end_pos:
            break

    return total


def calculate_cost(
    kwh: float,
    tariff_cfg: Dict[str, Any],
    peak_kwh: Optional[float] = None,
    offpeak_kwh: Optional[float] = None,
    include_fixed_days: float = 0.0,
    preset_override: str = "",
) -> Dict[str, Any]:
    """Calculate electricity cost for any region or custom special case."""
    t = resolve_tariff(tariff_cfg, preset_override=preset_override)
    kwh = max(0.0, float(kwh or 0.0))
    mode = str(t.get("mode") or "flat").lower()
    currency = str(t.get("currency") or "RM")
    surcharge = float(t.get("surcharge_per_kwh") or 0.0)
    tax_mult = 1.0 + max(0.0, float(t.get("tax_pct") or 0.0)) / 100.0
    fixed_monthly = max(0.0, float(t.get("fixed_monthly_charge") or 0.0))

    if mode == "tou":
        peak_rate = float(t.get("peak_rate") or t.get("flat_rate") or 0.0) + surcharge
        offpeak_rate = float(t.get("offpeak_rate") or t.get("flat_rate") or 0.0) + surcharge
        if peak_kwh is not None and offpeak_kwh is not None and (peak_kwh + offpeak_kwh) > 0:
            pk = max(0.0, float(peak_kwh))
            opk = max(0.0, float(offpeak_kwh))
            pre_tax_energy = pk * peak_rate + opk * offpeak_rate
        else:
            frac = _compute_peak_fraction(int(t.get("peak_start_hour", 14)), int(t.get("peak_end_hour", 22)))
            pre_tax_energy = kwh * (frac * peak_rate + (1.0 - frac) * offpeak_rate)
    elif mode == "tiered":
        blocks = t.get("tiered_blocks") or []
        baseline = float(t.get("household_baseline_kwh") or 0.0)
        fallback = float(t.get("flat_rate") or 0.0)
        base_energy = _calc_tiered_energy_cost(kwh, baseline, blocks, fallback)
        pre_tax_energy = base_energy + (kwh * surcharge)
    else:
        flat_rate = float(t.get("flat_rate") or 0.0) + surcharge
        pre_tax_energy = kwh * flat_rate

    energy_cost = pre_tax_energy * tax_mult
    fixed_cost = (fixed_monthly * (max(0.0, include_fixed_days) / 30.0)) * tax_mult if include_fixed_days > 0 else 0.0
    total_cost = energy_cost + fixed_cost
    effective_rate = (energy_cost / kwh) if kwh > 0 else (
        (float(t.get("flat_rate") or 0.0) + surcharge) * tax_mult
    )

    return {
        "kwh": round(kwh, 4),
        "currency": currency,
        "mode": mode,
        "preset": t["preset"],
        "preset_name": t["name"],
        "energy_cost": round(energy_cost, 2),
        "fixed_cost": round(fixed_cost, 2),
        "cost": round(total_cost, 2),
        "cost_exact": round(total_cost, 4),
        "effective_rate": round(effective_rate, 5),
    }


def get_presets_catalog() -> List[Dict[str, Any]]:
    return [{"id": k, **v} for k, v in REGION_PRESETS.items()]
