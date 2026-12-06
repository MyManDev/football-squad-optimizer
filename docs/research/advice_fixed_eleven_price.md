# Price ranks and role selections on a held fifteen

The candidate **fails** its registered gate. The minimum paired mean is 0.10 points per decision. Each solver seed also requires a strictly positive lower endpoint of its central 90% interval.

| Population | Seed | Decisions | Control | Candidate | Mean gain | 90% interval |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 0 | 147 | 9304 | 9317 | +0.088 | [-0.007, +0.190] |
| Development | 17 | 147 | 9304 | 9317 | +0.088 | [-0.007, +0.190] |
| Development | 29 | 147 | 9304 | 9317 | +0.088 | [-0.007, +0.190] |
| Live, descriptive | 0 | 150 | 7912 | 7956 | +0.293 | [+0.087, +0.527] |

## Points and changed decisions

| Population | Seed | N | Control | Candidate | Gain | XI | Bench | Captain | Vice |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021-22 | 0 | 37 | 2343 | 2349 | +6 | 1 | 3 | 0 | 6 |
| 2022-23 | 0 | 36 | 2424 | 2426 | +2 | 4 | 5 | 0 | 3 |
| 2023-24 | 0 | 37 | 2159 | 2164 | +5 | 5 | 7 | 1 | 3 |
| 2024-25 | 0 | 37 | 2378 | 2378 | +0 | 0 | 0 | 0 | 2 |
| 2021-22 | 17 | 37 | 2343 | 2349 | +6 | 1 | 3 | 0 | 6 |
| 2022-23 | 17 | 36 | 2424 | 2426 | +2 | 4 | 5 | 0 | 3 |
| 2023-24 | 17 | 37 | 2159 | 2164 | +5 | 5 | 7 | 1 | 3 |
| 2024-25 | 17 | 37 | 2378 | 2378 | +0 | 0 | 0 | 0 | 2 |
| 2021-22 | 29 | 37 | 2343 | 2349 | +6 | 1 | 3 | 0 | 6 |
| 2022-23 | 29 | 36 | 2424 | 2426 | +2 | 4 | 5 | 0 | 3 |
| 2023-24 | 29 | 37 | 2159 | 2164 | +5 | 5 | 7 | 1 | 3 |
| 2024-25 | 29 | 37 | 2378 | 2378 | +0 | 0 | 0 | 0 | 2 |
| Live GW4 | 0 | 15 | 1030 | 1048 | +18 | 3 | 4 | 0 | 0 |
| Live GW5 | 0 | 15 | 757 | 765 | +8 | 6 | 8 | 0 | 0 |
| Live GW6 | 0 | 15 | 1012 | 1011 | -1 | 5 | 7 | 0 | 1 |
| Live GW7 | 0 | 15 | 890 | 891 | +1 | 3 | 5 | 0 | 0 |
| Live GW8 | 0 | 15 | 703 | 706 | +3 | 4 | 8 | 0 | 2 |
| Live GW9 | 0 | 15 | 775 | 773 | -2 | 6 | 8 | 0 | 0 |
| Live GW10 | 0 | 15 | 830 | 835 | +5 | 5 | 8 | 0 | 1 |
| Live GW11 | 0 | 15 | 560 | 561 | +1 | 6 | 6 | 0 | 0 |
| Live GW12 | 0 | 15 | 692 | 690 | -2 | 7 | 8 | 0 | 0 |
| Live GW13 | 0 | 15 | 663 | 676 | +13 | 7 | 8 | 0 | 2 |

Each development fold holds the served fifteen. The live decisions use the members' inherited squads. Both arms use the same official scoring, with zero hits and no chip. Intervals resample whole gameweeks within each season.

The XI column counts decisions where a different player starts. Bench compares all four ordered slots. Captain and vice compare the named player. The [paired decisions](advice_fixed_eleven_price.json) contain each held fifteen, both sets of roles and both scores.

Frozen protocol commit `ad3150ef0f69d11cce59b85e126d2c0e0c17f775`. The control-only noise bound was 0.0000 points per decision.
