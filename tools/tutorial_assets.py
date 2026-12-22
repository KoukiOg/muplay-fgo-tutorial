"""FGO の撮影名と、1280×720 の元画面から切り出す範囲 (左, 上, 幅, 高さ)。"""

GROUPS = {
    "01_start": {
        "TouchScreen": (515, 535, 261, 24),
        "Loading": (929, 680, 131, 19),
        "PleaseTouch": (419, 656, 441, 33),
        "01_skip": (1147, 28, 100, 25),
        "02_skip_yes": (792, 544, 72, 29),
    },
    "02_battle": {
        "03_attack": (1050, 636, 168, 48),
        "04_cards": (1155, 668, 89, 32),
        "card_arrow": (81, 258, 119, 82),
        "Excalibur": (663, 125, 462, 110),
        "Skill_1_2": (380, 178, 520, 200),
        "SkillDecide": (550, 158, 180, 42),
        "SkillChose": (480, 176, 325, 32),
        "BattleHighSpeed": (1076, 43, 121, 56),
        "EnemyTarget": (611, 172, 458, 69),
    },
    "03_name": {
        "NameEntry": (735, 345, 340, 27),
        "NameEntry_decide": (860, 464, 68, 35),
        "NameEntry_decide_yes": (808, 549, 67, 31),
    },
    "04_quest": {
        "X-A": (543, 471, 194, 24),
        "Section1_1": (647, 200, 100, 43),
        "X-B": (543, 487, 193, 22),
        "Section_2-1": (647, 200, 100, 43),
        "MainMenuGuide": (325, 316, 630, 47),
    },
    "05_reward": {
        "Result": (493, 39, 287, 41),
        "Kizuna_with_Servant": (117, 173, 264, 26),
        "Earn_EXP": (693, 189, 134, 32),
        "PleaseTouch00": (419, 633, 444, 30),
        "05_next": (1056, 621, 71, 39),
        "PleaseTouch01": (419, 632, 441, 33),
    },
    "06_summon": {
        "stop": (408, 315, 484, 46),
        "Summon11": (686, 330, 230, 55),
        "SummonConfirm": (762, 568, 149, 44),
        "SummonResult": (416, 585, 317, 41),
    },
}
KEYS = {name: f"fgo/tutorial/{group}/{name}" for group, items in GROUPS.items() for name in items}
REGIONS = {name: roi for items in GROUPS.values() for name, roi in items.items()}
SUMMON_AREAS = GROUPS["06_summon"]
# 画面内で動かない部分を元画面から直接読む。切り抜きは省略できる。
STATE_REGIONS = {name: REGIONS[name] for name in (
    "03_attack", "Excalibur", "Skill_1_2", "SkillDecide", "SkillChose")}

# 従来の撮影コマンドも整理後と同じ保存先になる。
ALIASES = {f"fgo/tutorial/{name}": key for name, key in KEYS.items()}
ALIASES.update({f"practice/{name}": KEYS[name] for name in (
    "TouchScreen", "PleaseTouch", "Loading", "PleaseTouch00", "PleaseTouch01",
    "Result", "Kizuna_with_Servant", "Earn_EXP")})
ALIASES["battle/attack"] = KEYS["03_attack"]


def canonical_key(key: str) -> str:
    return ALIASES.get(key.replace("\\", "/"), key)
