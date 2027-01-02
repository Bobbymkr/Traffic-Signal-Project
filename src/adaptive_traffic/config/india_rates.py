"""India-specific rates and unit constants (dated, sourced, single source)."""

AS_OF = "21 Oct 2026"
USD_INR = 94.77  # spot, 21 Oct 2026
LITRE_PER_US_GALLON = 3.78541

# city -> (petrol, diesel) in rupees per litre, retail pump price, 21 Oct 2026
# (IndianOil / PPAC trackers; outlets differ by a few paise)
FUEL_RATES: dict[str, tuple[float, float]] = {
    "mumbai": (111.21, 97.83),
    "delhi": (102.12, 95.20),
    "bangalore": (111.68, 99.56),
    "surat": (101.82, 97.95),
}

VALUE_OF_TIME_INR_PER_HOUR = 100.0  # stated assumption: no current MoRTH figure to cite
IISD_SCC_USD_PER_TONNE = 86.0  # IISD social cost of carbon for India (2018), range 49-157
CARBON_INR_PER_TONNE = IISD_SCC_USD_PER_TONNE * USD_INR  # ~Rs 8,150/t
CO2_T_PER_CAR_YEAR = 1.55  # 12,000 km/yr at 17.9 km/l x 2.31 kg CO2 per litre
INDIA_FUEL_L_PER_100KM = 5.6  # IEA, Fuel Economy in Major Car Markets

# Base illustrative per-intersection annual volumes (25,000 veh/day reference)
BASE_ANNUAL_FUEL_LITRES = round(12450 * LITRE_PER_US_GALLON, 2)  # 47,128.35 L
BASE_ANNUAL_CO2_TONNES = 124.0
BASE_ANNUAL_TIME_HOURS = 15333.0


def fuel_rates(city: str) -> tuple[float, float]:
    """(petrol, diesel) rupees per litre for a city; national average if unknown."""
    key = (city or "").lower()
    if key in FUEL_RATES:
        return FUEL_RATES[key]
    tracked = list(FUEL_RATES.values())
    petrol = sum(p for p, _ in tracked) / len(tracked)
    diesel = sum(d for _, d in tracked) / len(tracked)
    return round(petrol, 2), round(diesel, 2)
