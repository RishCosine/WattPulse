from typing import Any, Dict


def get_effective_rate_rm_per_kwh(tariff_cfg: Dict[str, Any], tier_override: str = "") -> Dict[str, Any]:
    """
    Calculate effective RM/kWh under Malaysia TNB RP4 Domestic Tariff (July 2025 - Dec 2027).

    Tiers:
      - under_800:  <= 800 kWh/month household total (base 44.43 sen/kWh; exempt from AFA & 8% SST)
      - 801_to_1500: 801-1500 kWh/month (base 44.43 sen/kWh + AFA + 8% SST)
      - above_1500:  > 1500 kWh/month (base 54.43 sen/kWh + AFA + 8% SST)
    """
    tier = (tier_override or tariff_cfg.get("household_tier") or "under_800").strip()
    base_rate = float(tariff_cfg.get("base_rate_rm_per_kwh", 0.4443))
    above_1500_rate = float(tariff_cfg.get("above_1500_rate_rm_per_kwh", 0.5443))
    sst_rate = float(tariff_cfg.get("sst_rate", 0.08))
    afa = float(tariff_cfg.get("afa_rm_per_kwh", 0.0))

    if tier == "above_1500":
        rate = (above_1500_rate + afa) * (1.0 + sst_rate)
        label = "> 1,500 kWh/mo (54.43 sen + AFA + 8% SST)"
    elif tier == "801_to_1500":
        rate = (base_rate + afa) * (1.0 + sst_rate)
        label = "801–1,500 kWh/mo (44.43 sen + AFA + 8% SST)"
    else:
        tier = "under_800"
        rate = base_rate
        label = "≤ 800 kWh/mo (44.43 sen, SST & AFA exempt)"

    return {
        "tier": tier,
        "label": label,
        "effective_rm_per_kwh": round(rate, 5),
    }


def calculate_cost_rm(kwh: float, tariff_cfg: Dict[str, Any], tier_override: str = "") -> Dict[str, Any]:
    rate_info = get_effective_rate_rm_per_kwh(tariff_cfg, tier_override)
    cost = kwh * rate_info["effective_rm_per_kwh"]
    return {
        "kwh": round(kwh, 4),
        "cost_rm": round(cost, 2),
        "rate_rm_per_kwh": rate_info["effective_rm_per_kwh"],
        "tier": rate_info["tier"],
        "tier_label": rate_info["label"],
    }
