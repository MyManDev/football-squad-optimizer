# Where the advice loses points

Squad selection accounted for 8,624 of the 10,272 hindsight points in the league advice. Across all 150 member-weeks the advice led the members by 106 net points, or 0.71 per decision. The member whose advice scored 556 against 614 was one of the fifteen. The table keeps the ten inspected gameweeks separate from the four development seasons.

| Population | Decisions | Chosen net | Exact hindsight net | Gap | Transfers / squad selection | Eleven and bench | Captain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development decisions | 147 | 9,304 | 23,024 | 13,720 | 12,067 | 700 | 953 |
| League advice | 150 | 8,244 | 18,516 | 10,272 | 8,624 | 844 | 804 |
| Members' own decisions | 150 | 8,138 | 18,900 | 10,762 | 9,192 | 691 | 879 |

## Reading the split

The additive split first changes the captain and vice among the observed eleven, then gives the same fifteen their best legal eleven, bench and captain, then opens the transfer market. Each column adds the points gained at that step. The order allocates interactions. The transfer column therefore includes the value of giving an incoming player a starting slot or the armband.

The independent interventions below use net points on the original decision. Captain alone changes the armbands. Eleven alone changes starters and bench order while keeping the original captain and vice in the eleven. Transfers alone maximizes legal net points under the original formation, starting slots, bench order and armband roles. Retained players keep their roles and recruits replace outgoing players of the same position. Each restricted optimum is verified against the official scorer. The independent gains can overlap.

The oracle uses each week's full eligible pool, the fifteen squad places, a legal eleven, at most three per club, the original budget, sale prices and free transfers. It holds each side's observed chip fixed. The objective is realized net points at the game's four-point hit. The recorded forecast plan already embodies its planner's caution margin. At equal integer objectives the oracle first maximizes retention of the observed fifteen. A zero-gap integer solve gives an upper bound on any legal final eleven. Each accepted oracle lineup also attains that bound under the repository's official autosub and captain scorer. The lineup-only search enumerates valid selections and bench orders. Within the eleven, outfielders retain their relative order from the original fifteen.

The development folds are independent opening-budget squads with 1,000 tenths to spend, with no inherited players or transfer charges. Their transfer column measures squad selection. They use the digest-pinned component handoff and its direct-control fallback fitted on the four allowed seasons. Each chosen squad uses the historical decision solver configuration. Live plans come from capture-matched one-week advice or the tracked baseline. GW4 uses the actual uplifted handoff named in the record. For GW10-13 the historical code and captured inputs reproduce all 60 stored scoring decisions. Realized scores on both sides are checked against all 150 published comparisons. The settled picks are reversed through the game's recorded automatic substitutions before measuring a member's alternatives.

Development reproduces 131 of the previously published realized scores. This run fits the direct-control fallback only on the four named seasons, includes card participation and uses the current solver with the historical work budget. The JSON identifies each changed fold. Forecast-plan solver statuses are distinct from the proven hindsight optima.

## Whole-gameweek intervals

Each interval is for the population total. The 10,000 paired draws resample entire gameweeks within each season, keeping all league members together. Dividing by the decision count gives the interval in points per decision.

| Population | Gap | Transfers / squad selection | Eleven and bench | Captain |
| --- | ---: | ---: | ---: | ---: |
| Development decisions | [13,388.0, 14,053.0] | [11,736.0, 12,400.0] | [599.0, 804.0] | [845.0, 1,063.0] |
| League advice | [9,380.0, 11,186.0] | [7,693.9, 9,598.1] | [769.0, 917.0] | [571.0, 1,019.0] |
| Members' own decisions | [9,685.0, 11,901.0] | [8,174.9, 10,268.0] | [591.0, 785.0] | [722.0, 1,018.0] |

## One decision at a time

Additional realized points against the observed plan, with 90% intervals for the total.

| Population | Transfers alone | Eleven and bench alone | Captain alone |
| --- | ---: | ---: | ---: |
| Development decisions | 13,463 [13,131.0, 13,795.0] | 669 [572.0, 769.0] | 953 [845.0, 1,063.0] |
| League advice | 9,465 [8,569.0, 10,388.0] | 780 [705.0, 850.0] | 804 [571.0, 1,019.0] |
| Members' own decisions | 10,017 [8,918.0, 11,165.1] | 614 [528.0, 693.0] | 879 [722.0, 1,018.0] |

At the captured decision prices, 6 observed member squads cost more than the available budget. The recorded transfer charge differs from the capture-implied charge in 1 of 150 cases. Each member's chosen column uses the game's actual points and charge. Every counterfactual transfer uses the original capture's prices, bank and free transfers.


## Development decisions by gameweek

| Season / GW | Chosen | Hindsight | Gap | Transfers | Eleven | Captain | Transfers alone, net | Eleven alone, net | Captain alone, net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2021-22 2 | 43 | 160 | 117 | 106 | 2 | 9 | 154 | 43 | 52 |
| 2021-22 3 | 72 | 144 | 72 | 65 | 6 | 1 | 144 | 78 | 73 |
| 2021-22 4 | 53 | 145 | 92 | 91 | 0 | 1 | 145 | 53 | 54 |
| 2021-22 5 | 71 | 151 | 80 | 80 | 0 | 0 | 149 | 71 | 71 |
| 2021-22 6 | 40 | 140 | 100 | 86 | 3 | 11 | 138 | 42 | 51 |
| 2021-22 7 | 48 | 135 | 87 | 83 | 4 | 0 | 133 | 52 | 48 |
| 2021-22 8 | 62 | 156 | 94 | 84 | 10 | 0 | 154 | 72 | 62 |
| 2021-22 9 | 81 | 193 | 112 | 109 | 3 | 0 | 193 | 84 | 81 |
| 2021-22 10 | 36 | 160 | 124 | 113 | 8 | 3 | 152 | 44 | 39 |
| 2021-22 11 | 40 | 132 | 92 | 75 | 13 | 4 | 130 | 51 | 44 |
| 2021-22 12 | 50 | 149 | 99 | 90 | 5 | 4 | 148 | 55 | 54 |
| 2021-22 13 | 35 | 151 | 116 | 111 | 2 | 3 | 151 | 36 | 38 |
| 2021-22 14 | 62 | 139 | 77 | 75 | 2 | 0 | 139 | 64 | 62 |
| 2021-22 15 | 59 | 151 | 92 | 83 | 0 | 9 | 147 | 59 | 68 |
| 2021-22 16 | 87 | 152 | 65 | 57 | 0 | 8 | 152 | 87 | 95 |
| 2021-22 17 | 49 | 147 | 98 | 95 | 0 | 3 | 147 | 49 | 52 |
| 2021-22 18 | 58 | 127 | 69 | 63 | 1 | 5 | 124 | 59 | 63 |
| 2021-22 19 | 39 | 161 | 122 | 113 | 0 | 9 | 161 | 39 | 48 |
| 2021-22 20 | 39 | 135 | 96 | 87 | 0 | 9 | 134 | 39 | 48 |
| 2021-22 21 | 59 | 165 | 106 | 73 | 14 | 19 | 162 | 73 | 78 |
| 2021-22 22 | 52 | 173 | 121 | 107 | 6 | 8 | 161 | 58 | 60 |
| 2021-22 23 | 35 | 158 | 123 | 111 | 6 | 6 | 152 | 41 | 41 |
| 2021-22 24 | 67 | 149 | 82 | 79 | 3 | 0 | 149 | 67 | 67 |
| 2021-22 25 | 70 | 164 | 94 | 93 | 0 | 1 | 164 | 70 | 71 |
| 2021-22 26 | 119 | 216 | 97 | 67 | 30 | 0 | 205 | 148 | 119 |
| 2021-22 27 | 46 | 144 | 98 | 88 | 2 | 8 | 137 | 48 | 54 |
| 2021-22 28 | 85 | 237 | 152 | 117 | 13 | 22 | 234 | 98 | 107 |
| 2021-22 29 | 107 | 181 | 74 | 73 | 0 | 1 | 177 | 107 | 108 |
| 2021-22 30 | 71 | 132 | 61 | 56 | 3 | 2 | 130 | 74 | 73 |
| 2021-22 31 | 72 | 159 | 87 | 73 | 1 | 13 | 157 | 72 | 85 |
| 2021-22 32 | 59 | 168 | 109 | 94 | 4 | 11 | 168 | 63 | 70 |
| 2021-22 33 | 93 | 189 | 96 | 81 | 15 | 0 | 186 | 107 | 93 |
| 2021-22 34 | 82 | 181 | 99 | 98 | 1 | 0 | 174 | 83 | 82 |
| 2021-22 35 | 74 | 149 | 75 | 58 | 5 | 12 | 149 | 79 | 86 |
| 2021-22 36 | 103 | 233 | 130 | 124 | 6 | 0 | 228 | 109 | 103 |
| 2021-22 37 | 72 | 185 | 113 | 89 | 8 | 16 | 185 | 80 | 88 |
| 2021-22 38 | 53 | 151 | 98 | 91 | 1 | 6 | 151 | 54 | 59 |
| 2022-23 2 | 41 | 162 | 121 | 108 | 1 | 12 | 161 | 42 | 53 |
| 2022-23 3 | 60 | 150 | 90 | 74 | 8 | 8 | 150 | 68 | 68 |
| 2022-23 4 | 70 | 168 | 98 | 83 | 1 | 14 | 161 | 71 | 84 |
| 2022-23 5 | 72 | 131 | 59 | 45 | 7 | 7 | 130 | 79 | 79 |
| 2022-23 6 | 53 | 153 | 100 | 76 | 10 | 14 | 153 | 63 | 67 |
| 2022-23 8 | 61 | 141 | 80 | 58 | 9 | 13 | 132 | 70 | 74 |
| 2022-23 9 | 77 | 183 | 106 | 93 | 13 | 0 | 183 | 90 | 77 |
| 2022-23 10 | 68 | 148 | 80 | 68 | 0 | 12 | 139 | 68 | 80 |
| 2022-23 11 | 57 | 132 | 75 | 62 | 1 | 12 | 129 | 58 | 69 |
| 2022-23 12 | 55 | 125 | 70 | 53 | 5 | 12 | 121 | 60 | 67 |
| 2022-23 13 | 61 | 144 | 83 | 69 | 14 | 0 | 142 | 75 | 61 |
| 2022-23 14 | 67 | 156 | 89 | 86 | 2 | 1 | 156 | 69 | 68 |
| 2022-23 15 | 59 | 148 | 89 | 70 | 14 | 5 | 148 | 73 | 64 |
| 2022-23 16 | 51 | 148 | 97 | 75 | 13 | 9 | 148 | 64 | 60 |
| 2022-23 17 | 61 | 153 | 92 | 77 | 5 | 10 | 152 | 66 | 71 |
| 2022-23 18 | 44 | 127 | 83 | 66 | 6 | 11 | 126 | 50 | 55 |
| 2022-23 19 | 74 | 155 | 81 | 67 | 0 | 14 | 154 | 74 | 88 |
| 2022-23 20 | 75 | 162 | 87 | 75 | 0 | 12 | 155 | 75 | 87 |
| 2022-23 21 | 77 | 139 | 62 | 56 | 6 | 0 | 139 | 83 | 77 |
| 2022-23 22 | 77 | 162 | 85 | 66 | 11 | 8 | 161 | 88 | 85 |
| 2022-23 23 | 76 | 145 | 69 | 60 | 5 | 4 | 144 | 81 | 80 |
| 2022-23 24 | 59 | 143 | 84 | 73 | 1 | 10 | 140 | 60 | 69 |
| 2022-23 25 | 91 | 199 | 108 | 100 | 4 | 4 | 199 | 95 | 95 |
| 2022-23 26 | 71 | 169 | 98 | 98 | 0 | 0 | 169 | 71 | 71 |
| 2022-23 27 | 82 | 145 | 63 | 40 | 10 | 13 | 145 | 88 | 95 |
| 2022-23 28 | 56 | 136 | 80 | 59 | 9 | 12 | 136 | 65 | 68 |
| 2022-23 29 | 78 | 175 | 97 | 72 | 18 | 7 | 170 | 96 | 85 |
| 2022-23 30 | 50 | 137 | 87 | 78 | 5 | 4 | 137 | 55 | 54 |
| 2022-23 31 | 82 | 162 | 80 | 78 | 0 | 2 | 160 | 82 | 84 |
| 2022-23 32 | 52 | 142 | 90 | 69 | 19 | 2 | 142 | 67 | 54 |
| 2022-23 33 | 64 | 159 | 95 | 63 | 15 | 17 | 159 | 79 | 81 |
| 2022-23 34 | 98 | 185 | 87 | 87 | 0 | 0 | 185 | 98 | 98 |
| 2022-23 35 | 48 | 165 | 117 | 115 | 2 | 0 | 165 | 50 | 48 |
| 2022-23 36 | 117 | 190 | 73 | 56 | 5 | 12 | 185 | 122 | 129 |
| 2022-23 37 | 66 | 162 | 96 | 91 | 0 | 5 | 162 | 66 | 71 |
| 2022-23 38 | 74 | 155 | 81 | 70 | 0 | 11 | 154 | 74 | 85 |
| 2023-24 2 | 26 | 147 | 121 | 103 | 15 | 3 | 147 | 36 | 29 |
| 2023-24 3 | 31 | 160 | 129 | 119 | 6 | 4 | 160 | 37 | 35 |
| 2023-24 4 | 80 | 162 | 82 | 81 | 1 | 0 | 162 | 81 | 80 |
| 2023-24 5 | 44 | 122 | 78 | 69 | 5 | 4 | 122 | 49 | 48 |
| 2023-24 6 | 54 | 158 | 104 | 94 | 3 | 7 | 154 | 57 | 61 |
| 2023-24 7 | 45 | 167 | 122 | 107 | 7 | 8 | 167 | 51 | 53 |
| 2023-24 8 | 50 | 152 | 102 | 80 | 9 | 13 | 151 | 59 | 63 |
| 2023-24 9 | 81 | 154 | 73 | 64 | 1 | 8 | 153 | 82 | 89 |
| 2023-24 10 | 57 | 149 | 92 | 76 | 8 | 8 | 148 | 65 | 65 |
| 2023-24 11 | 29 | 172 | 143 | 135 | 0 | 8 | 172 | 29 | 37 |
| 2023-24 12 | 76 | 156 | 80 | 79 | 1 | 0 | 156 | 77 | 76 |
| 2023-24 13 | 35 | 145 | 110 | 105 | 5 | 0 | 145 | 40 | 35 |
| 2023-24 14 | 61 | 141 | 80 | 65 | 9 | 6 | 141 | 70 | 67 |
| 2023-24 15 | 49 | 159 | 110 | 93 | 7 | 10 | 159 | 56 | 59 |
| 2023-24 16 | 50 | 148 | 98 | 94 | 4 | 0 | 145 | 54 | 50 |
| 2023-24 17 | 54 | 154 | 100 | 94 | 0 | 6 | 154 | 54 | 60 |
| 2023-24 18 | 53 | 134 | 81 | 62 | 17 | 2 | 131 | 70 | 55 |
| 2023-24 19 | 41 | 155 | 114 | 104 | 5 | 5 | 152 | 46 | 46 |
| 2023-24 20 | 69 | 161 | 92 | 87 | 5 | 0 | 159 | 74 | 69 |
| 2023-24 21 | 38 | 151 | 113 | 94 | 2 | 17 | 151 | 40 | 55 |
| 2023-24 22 | 58 | 174 | 116 | 109 | 1 | 6 | 170 | 59 | 64 |
| 2023-24 23 | 69 | 174 | 105 | 94 | 0 | 11 | 170 | 69 | 80 |
| 2023-24 24 | 47 | 160 | 113 | 98 | 4 | 11 | 160 | 51 | 58 |
| 2023-24 25 | 71 | 168 | 97 | 90 | 5 | 2 | 168 | 76 | 73 |
| 2023-24 26 | 63 | 160 | 97 | 72 | 19 | 6 | 160 | 79 | 69 |
| 2023-24 27 | 64 | 153 | 89 | 73 | 7 | 9 | 153 | 71 | 73 |
| 2023-24 28 | 46 | 151 | 105 | 91 | 7 | 7 | 149 | 53 | 53 |
| 2023-24 29 | 29 | 109 | 80 | 56 | 15 | 9 | 109 | 44 | 38 |
| 2023-24 30 | 46 | 158 | 112 | 96 | 8 | 8 | 158 | 54 | 54 |
| 2023-24 31 | 66 | 155 | 89 | 71 | 0 | 18 | 155 | 66 | 84 |
| 2023-24 32 | 60 | 144 | 84 | 82 | 1 | 1 | 144 | 61 | 61 |
| 2023-24 33 | 77 | 187 | 110 | 85 | 1 | 24 | 178 | 78 | 101 |
| 2023-24 34 | 119 | 237 | 118 | 78 | 17 | 23 | 226 | 136 | 142 |
| 2023-24 35 | 66 | 165 | 99 | 88 | 7 | 4 | 163 | 72 | 70 |
| 2023-24 36 | 91 | 179 | 88 | 82 | 3 | 3 | 173 | 94 | 94 |
| 2023-24 37 | 110 | 182 | 72 | 50 | 10 | 12 | 170 | 120 | 122 |
| 2023-24 38 | 54 | 185 | 131 | 119 | 0 | 12 | 185 | 54 | 66 |
| 2024-25 2 | 73 | 170 | 97 | 88 | 2 | 7 | 170 | 75 | 80 |
| 2024-25 3 | 71 | 142 | 71 | 70 | 1 | 0 | 142 | 72 | 71 |
| 2024-25 4 | 51 | 148 | 97 | 96 | 1 | 0 | 146 | 52 | 51 |
| 2024-25 5 | 75 | 139 | 64 | 57 | 0 | 7 | 139 | 75 | 82 |
| 2024-25 6 | 49 | 163 | 114 | 101 | 0 | 13 | 163 | 49 | 62 |
| 2024-25 7 | 43 | 154 | 111 | 98 | 5 | 8 | 154 | 48 | 51 |
| 2024-25 8 | 31 | 132 | 101 | 95 | 1 | 5 | 131 | 32 | 36 |
| 2024-25 9 | 67 | 127 | 60 | 50 | 1 | 9 | 125 | 68 | 76 |
| 2024-25 10 | 62 | 138 | 76 | 64 | 12 | 0 | 135 | 74 | 62 |
| 2024-25 11 | 54 | 140 | 86 | 85 | 1 | 0 | 137 | 55 | 54 |
| 2024-25 12 | 62 | 158 | 96 | 80 | 2 | 14 | 157 | 64 | 76 |
| 2024-25 13 | 81 | 175 | 94 | 93 | 0 | 1 | 175 | 81 | 82 |
| 2024-25 14 | 79 | 170 | 91 | 91 | 0 | 0 | 170 | 79 | 79 |
| 2024-25 15 | 60 | 137 | 77 | 71 | 1 | 5 | 137 | 61 | 65 |
| 2024-25 16 | 60 | 152 | 92 | 86 | 0 | 6 | 152 | 60 | 66 |
| 2024-25 17 | 97 | 182 | 85 | 85 | 0 | 0 | 182 | 97 | 97 |
| 2024-25 18 | 80 | 126 | 46 | 43 | 0 | 3 | 126 | 80 | 83 |
| 2024-25 19 | 59 | 149 | 90 | 86 | 4 | 0 | 149 | 63 | 59 |
| 2024-25 20 | 75 | 148 | 73 | 59 | 2 | 12 | 142 | 77 | 87 |
| 2024-25 21 | 54 | 160 | 106 | 89 | 3 | 14 | 160 | 57 | 68 |
| 2024-25 22 | 54 | 162 | 108 | 92 | 0 | 16 | 162 | 54 | 70 |
| 2024-25 23 | 70 | 163 | 93 | 82 | 10 | 1 | 161 | 80 | 71 |
| 2024-25 24 | 134 | 197 | 63 | 63 | 0 | 0 | 197 | 134 | 134 |
| 2024-25 25 | 84 | 167 | 83 | 83 | 0 | 0 | 167 | 84 | 84 |
| 2024-25 26 | 63 | 153 | 90 | 90 | 0 | 0 | 152 | 63 | 63 |
| 2024-25 27 | 52 | 146 | 94 | 91 | 1 | 2 | 146 | 53 | 54 |
| 2024-25 28 | 70 | 133 | 63 | 62 | 1 | 0 | 133 | 70 | 70 |
| 2024-25 29 | 60 | 151 | 91 | 80 | 1 | 10 | 150 | 61 | 70 |
| 2024-25 30 | 37 | 117 | 80 | 77 | 0 | 3 | 117 | 37 | 40 |
| 2024-25 31 | 31 | 150 | 119 | 110 | 4 | 5 | 150 | 35 | 36 |
| 2024-25 32 | 93 | 188 | 95 | 78 | 7 | 10 | 188 | 100 | 103 |
| 2024-25 33 | 67 | 175 | 108 | 98 | 1 | 9 | 175 | 68 | 76 |
| 2024-25 34 | 65 | 143 | 78 | 70 | 5 | 3 | 143 | 70 | 68 |
| 2024-25 35 | 53 | 125 | 72 | 62 | 1 | 9 | 125 | 54 | 62 |
| 2024-25 36 | 58 | 139 | 81 | 61 | 6 | 14 | 136 | 64 | 72 |
| 2024-25 37 | 48 | 147 | 99 | 80 | 11 | 8 | 145 | 59 | 56 |
| 2024-25 38 | 56 | 152 | 96 | 88 | 5 | 3 | 152 | 61 | 59 |
| Total  | 9304 | 23024 | 13720 | 12067 | 700 | 953 | 22767 | 9973 | 10257 |

## League advice by gameweek

| Season / GW | Chosen | Hindsight | Gap | Transfers | Eleven | Captain | Transfers alone, net | Eleven alone, net | Captain alone, net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-27 4 | 1066 | 2069 | 1003 | 799 | 109 | 95 | 1939 | 1169 | 1161 |
| 2026-27 5 | 809 | 2003 | 1194 | 1047 | 55 | 92 | 1967 | 856 | 901 |
| 2026-27 6 | 989 | 1893 | 904 | 726 | 77 | 101 | 1823 | 1066 | 1090 |
| 2026-27 7 | 867 | 1735 | 868 | 759 | 91 | 18 | 1684 | 955 | 885 |
| 2026-27 8 | 734 | 1767 | 1033 | 862 | 86 | 85 | 1659 | 803 | 819 |
| 2026-27 9 | 862 | 1633 | 771 | 557 | 88 | 126 | 1542 | 947 | 988 |
| 2026-27 10 | 864 | 1857 | 993 | 790 | 76 | 127 | 1840 | 939 | 991 |
| 2026-27 11 | 617 | 1895 | 1278 | 1083 | 74 | 121 | 1820 | 687 | 738 |
| 2026-27 12 | 731 | 2049 | 1318 | 1198 | 101 | 19 | 1929 | 819 | 750 |
| 2026-27 13 | 705 | 1615 | 910 | 803 | 87 | 20 | 1506 | 783 | 725 |
| Total  | 8244 | 18516 | 10272 | 8624 | 844 | 804 | 17709 | 9024 | 9048 |

## Members' own decisions by gameweek

| Season / GW | Chosen | Hindsight | Gap | Transfers | Eleven | Captain | Transfers alone, net | Eleven alone, net | Captain alone, net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-27 4 | 1196 | 2177 | 981 | 866 | 33 | 82 | 2086 | 1228 | 1278 |
| 2026-27 5 | 700 | 2050 | 1350 | 1160 | 89 | 101 | 2017 | 767 | 801 |
| 2026-27 6 | 1019 | 1893 | 874 | 682 | 81 | 111 | 1810 | 1085 | 1130 |
| 2026-27 7 | 944 | 1765 | 821 | 730 | 69 | 22 | 1695 | 1012 | 966 |
| 2026-27 8 | 722 | 1767 | 1045 | 895 | 65 | 85 | 1669 | 785 | 807 |
| 2026-27 9 | 848 | 1724 | 876 | 691 | 63 | 122 | 1634 | 907 | 970 |
| 2026-27 10 | 809 | 1857 | 1048 | 860 | 75 | 113 | 1819 | 882 | 922 |
| 2026-27 11 | 553 | 1930 | 1377 | 1187 | 84 | 106 | 1855 | 624 | 659 |
| 2026-27 12 | 681 | 2102 | 1421 | 1261 | 92 | 68 | 2001 | 764 | 749 |
| 2026-27 13 | 666 | 1635 | 969 | 860 | 40 | 69 | 1569 | 698 | 735 |
| Total  | 8138 | 18900 | 10762 | 9192 | 691 | 879 | 18155 | 8752 | 9017 |

[Decision rows, whole-week draws and historical replay checks](advice_regret_decomposition.json).

## Reproduction

Run from the research checkout. Use the original four-season handoff directory, the local season data root and the GW14 league tree. The command verifies the published advice hash, the played score and the historical baseline replay before writing this record.

```sh
python -m scripts.measure_advice_regret_decomposition \
  --data /path/to/data --handoff /path/to/frozen-handoff \
  --work /path/to/scratch --tree /path/to/data/leagues/352490
```
