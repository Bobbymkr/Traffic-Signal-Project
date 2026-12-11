"""Shared open-vocabulary -> headway-key map for playground experiments.

Unknown names are never silently mapped to ``car``: that would invent a
discharge rate. Experiments must flag them instead.
"""

from __future__ import annotations

VEHICLE_ALIASES: dict[str, str] = {
    "car": "car",
    "sedan": "car",
    "hatchback": "car",
    "suv": "car",
    "van": "car",
    "taxi": "car",
    "race car": "car",
    "white car": "car",
    "yellow car": "car",
    "motorcycle": "two_wheeler",
    "motorbike": "two_wheeler",
    "moto": "two_wheeler",
    "bike": "two_wheeler",
    "two_wheeler": "two_wheeler",
    "scooter": "two_wheeler",
    "cyclist": "cycle",
    "bus": "bus",
    "minibus": "bus",
    "mini_bus": "bus",
    "truck": "truck",
    "lcv": "truck",
    "tractor": "truck",
    "bicycle": "cycle",
    "cycle": "cycle",
    "auto": "autorickshaw",
    "autorickshaw": "autorickshaw",
    "auto rickshaw": "autorickshaw",
    "e_rickshaw": "autorickshaw",
    "e-rickshaw": "autorickshaw",
    "tempo": "autorickshaw",
}

SIX = {"car", "two_wheeler", "bus", "truck", "cycle", "autorickshaw"}
