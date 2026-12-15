"""Pinned sources, tracked metrics and quality rules.

Each vintage is one git commit of an Our World in Data repository, so every
run downloads byte-identical inputs.
"""

from dataclasses import dataclass

RAW = "https://raw.githubusercontent.com/owid"


@dataclass(frozen=True)
class Vintage:
    source: str
    published: str  # ISO date of the upstream commit
    commit: str

    @property
    def url(self) -> str:
        return f"{RAW}/{self.source}-data/{self.commit}/owid-{self.source}-data.csv"


VINTAGES = [
    Vintage("energy", "2022-03-31", "4c84211605bcfd2292c97c8ca3618035e152d92b"),
    Vintage("energy", "2022-12-30", "555c997c491d31ef98e2fb4a47684a700af268ea"),
    Vintage("energy", "2023-07-17", "3429588121b186d0e185937dc08a54642342b29d"),
    Vintage("energy", "2024-01-24", "191a2c379146de8e0a156f5b616cf5645aacd086"),
    Vintage("energy", "2024-06-26", "651a2bd97c091b6cc49ef6801aaa2c3f4e3836ea"),
    Vintage("energy", "2025-07-17", "183bae71e169288660df609c11357bd9fbbe5822"),
    Vintage("energy", "2026-04-27", "e7897aed55b514b8d16e0a3d8f1518789ac3de31"),
    Vintage("co2", "2022-04-15", "e2b3bb1fb50867874aee58cac3c10e54f32426e5"),
    Vintage("co2", "2022-11-22", "d901472e203acb4324002a969babfc043395ccfc"),
    Vintage("co2", "2023-12-05", "fa25c800ed36130195e510783b1fb0b114e8c349"),
    Vintage("co2", "2024-06-26", "db7e13b2f28093b564fea40e1449babb184e687e"),
    Vintage("co2", "2024-11-22", "c67340b1f482f61b3c342a191ff4c6ecfc065266"),
    Vintage("co2", "2025-12-04", "a499dd34c1372468f2335a370c5dd13cc3a72d90"),
    Vintage("co2", "2026-11-10", "e830f0992c29d9d587330ac6c076a149315bc5a1"),
]

# metric -> (minimum allowed, maximum allowed); None means unbounded
METRICS: dict[str, dict[str, tuple[float | None, float | None]]] = {
    "energy": {
        "population": (0, None),
        "primary_energy_consumption": (0, None),
        "electricity_generation": (0, None),
        "electricity_demand": (0, None),
        "renewables_electricity": (0, None),
        "fossil_electricity": (0, None),
        "solar_electricity": (0, None),
        "hydro_electricity": (0, None),
        "renewables_share_elec": (0, 100),
        "carbon_intensity_elec": (0, None),
    },
    "co2": {
        "population": (0, None),
        "co2": (0, None),
        "co2_per_capita": (0, None),
        "coal_co2": (0, None),
        "oil_co2": (0, None),
        "gas_co2": (0, None),
        "methane": (0, None),
        "total_ghg": (None, None),  # can be negative where forests absorb carbon
        "land_use_change_co2": (None, None),
        "consumption_co2": (None, None),
    },
}

AFRICA = (
    "DZA AGO BEN BWA BFA BDI CPV CMR CAF TCD COM COG COD CIV DJI EGY GNQ ERI SWZ "
    "ETH GAB GMB GHA GIN GNB KEN LSO LBR LBY MDG MWI MLI MRT MUS MAR MOZ NAM NER "
    "NGA RWA STP SEN SYC SLE SOM ZAF SSD SDN TZA TGO TUN UGA ZMB ZWE"
).split()
