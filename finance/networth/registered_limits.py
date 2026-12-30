"""Reviewed Canadian registered-account limits, by year. A missing year means unknown,
never a guess: callers must show "unknown" rather than invent a number.

Sources:
- TFSA dollar limit: https://www.canada.ca/en/revenue-agency/services/tax/registered-plans-administrators/pspa/mp-rrsp-dpsp-tfsa-limits-ympe.html
  (2027: $7,500 confirmed by CRA, Nov 2026).
- RRSP dollar limit: same CRA page (2026 $33,810; 2027 $35,390; 2028 $36,390).
- FHSA: https://www.canada.ca/en/revenue-agency/services/tax/individuals/topics/first-home-savings-account/contributing-your-fhsa.html
"""

TFSA_DOLLAR_LIMIT = {2019: 6000_00, 2020: 6000_00, 2021: 6000_00, 2022: 6000_00, 2023: 6500_00,
                     2024: 7000_00, 2025: 7000_00, 2026: 7000_00, 2027: 7500_00}
RRSP_DOLLAR_LIMIT = {2024: 31560_00, 2025: 32490_00, 2026: 33810_00, 2027: 35390_00, 2028: 36390_00}

FHSA_ANNUAL = 8000_00
FHSA_LIFETIME = 40000_00
FHSA_MAX_CARRYFORWARD = 8000_00
FHSA_PARTICIPATION_YEARS = 15
RRSP_OVERCONTRIBUTION_BUFFER = 2000_00
RRSP_EARNED_INCOME_RATE = 0.18


def tfsa_limit(year):
    return TFSA_DOLLAR_LIMIT.get(year)


def rrsp_limit(year):
    return RRSP_DOLLAR_LIMIT.get(year)
