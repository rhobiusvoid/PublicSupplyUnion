"""columns.py - English names, categories and links for the data patch's columns (app.py).

Findings (2026-12-08, from the tables themselves; the atwiki combat page pages/83 for the melee factors):
- weapon_param UNIQUE 弾タイプ (projectile type) picks a projectile table and 個別パラメータID is the row in it:
  1 STRAIGHT_ET, 2 PARABOLA, 3 HOMING, 4 FALL, 5 LOCKONG (lock-on throw), 6 IRRADIATION (beam that sweeps: the
  "irradiation" focus shots), 7 TRIBLADE, 8 REFLECT, 9 TRACK_TARGET, 15 REFIRRADIATION (Shamblo's reflector beam);
  11 = melee: 個別パラメータID is the melee number of weapon_param INFIGHT (see below). Other types have no table.
- 収束後の武器番号 (weapon after focus), 同時発射する武器番号 (fired together), 分離後の武器番号00/01 (splits into)
  are rows of weapon_param UNIQUE. 515 weapons change into another weapon when focused (wg_gng_00_00 -> _01 ...).
- Melee motions: weapon_param INFIGHT has one row per (melee number, suit) - column ユニットコード = the suit's
  unit_param UNIQUE row, 0 = the default for suits without their own row. Each row has the four swing directions
  (forward/N, back = the down swing, left, right side swings): motion type (0 slash -> SLASH table, 1 strike ->
  STRIKE table), the trajectory row (軌跡), the damage factor (補正値: the game's 100 / 130 / 75 / 75 =
  N / down / side, atwiki "melee direction"), cut on kill, frames; plus cancel frames per direction, the back swing's
  move speed, melee priority (挌闘判定力, max 3 in COMMON), max combo and the combo factors for hits 2-4.
  A SLASH row's 次の軌跡 chains to another arc (GM II Weapon Tester's down swing = SLASH 988 -> 989 = 2 hits).
- Body animations: unit_view_param UNIQUE (rows keyed by fnv1(unit code)) ユニットアニメ names the suit's animation
  bank, game.cpk unit/ms/cmn_anim/<bank>_anim.fpk (mar_00 = ms_067, g2t_00 = ms_457, GM types share ms_000).
  INFIGHT ユニットアニメ = fnv1(bank name), fnv1("0") = 84696367 = any bank; default rows (suit 0) with a bank hash
  apply to every suit using that bank. The tables only hold hit arcs, timing and damage: the swing the suit is seen
  doing comes from its bank's clip, so copying another suit's INFIGHT values moves the hits, not the motion.
- アクション (unit_param UNIQUE) is the FNV-1 32-bit hash of the action-state table name in unit_action_state.bin
  (every MS = "ms", infantry "soldier", ...). weapon_param UNIQUE アクション is a hash too (157 kinds; "0" = none);
  weapons with the same hash share their action. weapon_view_param keys rows by the FNV-1 hash of the weapon code
  (武器モデル = the model, 接続先 = the joint it attaches to); MOUNT gives where a suit stows a weapon (by both hashes).
"""

FNV_OFFSET, FNV_PRIME = 0x811C9DC5, 0x01000193


def fnv1(text):
    """FNV-1 32-bit, the game's table hash (weapon_view_param, unit アクション)."""
    h = FNV_OFFSET
    for b in text.encode():
        h = ((h * FNV_PRIME) & 0xFFFFFFFF) ^ b
    return h


PROJECTILE_TABLES = {1: "STRAIGHT_ET", 2: "PARABOLA", 3: "HOMING", 4: "FALL", 5: "LOCKONG", 6: "IRRADIATION",
                     7: "TRIBLADE", 8: "REFLECT", 9: "TRACK_TARGET", 15: "REFIRRADIATION"}
PROJECTILE_NAMES = {0: "plain / none", 1: "straight (stops after the target)", 2: "parabola (lobbed)", 3: "homing",
                    4: "falling", 5: "lock-on throw", 6: "irradiation (sweeping beam)", 7: "tri-blade", 8: "reflecting",
                    9: "target tracking", 10: "(type 10)", 11: "melee", 12: "(type 12, shared actions)",
                    13: "(type 13, shared actions)", 14: "(type 14)", 15: "reflector irradiation", 16: "(type 16)",
                    17: "(type 17)", 18: "(type 18)", 19: "(type 19)"}
# weapon_param UNIQUE 効果 (status effect on hit), named from the weapons that use each (2026-12-08); duration and
# tick are frames, "damage" the value per tick (burn) or the effect's strength
STATUS_EFFECTS = {0: "none", 1: "flash / shock (Flash Grenade, Spread Beam, Heat Rod)", 2: "sealant (Knuckles Sealant Launcher)",
                  3: "jamming (Chaff Grenade, Heat DART, Cold Kunai)", 4: "burning (flamethrowers, incendiary missiles)",
                  5: "spotted (Camera Gun, Recon Sensor)", 6: "sensor reveal (Recon Sensor, Sensor Unit)",
                  8: "smoke (Smoke Grenade)", 10: "Psycho-Jammer", 11: "Head Special Sensor Unit", 12: "(status 12, boss)",
                  13: "wired shock (Wired Assault Unit)", 14: "Fire Nut burning", 15: "Velos Medusa",
                  16: "sensor marking (Sensor Pod, Special Head Sensor)", 17: "decoy / dummy (Dummy Balloon, 6-Tube M Launcher)",
                  18: "Sensor Arm", 19: "Search Light", 20: "(status 20, boss)", 21: "Grimoire", 22: "(status 22, boss)",
                  23: "(status 23, boss)", 24: "(status 24, boss)", 25: "Blast Bolt", 26: "Spark Knuckle",
                  27: "Psycho-Frame Deployment"}
# weapon_param UNIQUE リアクション, grouped by the weapons that use each (meaning inferred, not tested)
REACTIONS = {0: "none (stagger build-up only: rifles, MGs, knives)", 1: "light hit (beam rifles, grenades, missile pods)",
             2: "stagger hit (bazookas, rocket launchers, beam sabers)", 3: "knockdown (anti-ship rifles, heat rods, hammers)",
             4: "big knockdown (mega particle cannons, heat lances, punches)", 5: "tackle / shared melee action",
             9: "repair (Repair Tool)"}
# weapon_param UNIQUE coded columns: what each value means, cross-referenced from the weapons that use it
# (2026-12-08). "?" = inferred from those weapons only, not tested in game. Shown beside values in Weapon Tuning.
WEAPON_VALUE_NOTES = {
    "停止して射撃するか": {0: "fires on the move", 1: "stops to focus and to fire (Marasai Fedayeen Rifle, sniper rifles)",
                    2: "? vehicle cannons (30cm Cannon, 220mm Smoothbore)",
                    3: "focuses on the move, stops only to fire (Hardygun Beam Cannon; GM II W Tester focused beam)"},
    "ダッシュ中の射撃タイプ": {0: "can't fire while boosting", 1: "can fire while boosting",
                      2: "thrown while boosting (grenades, Crackers, Sturm Faust)"},
    "ジャンプ中の射撃タイプ": {0: "can't fire while jumping", 1: "can fire while jumping",
                      2: "thrown while jumping (grenades, Crackers, Sturm Faust)"},
    "射撃ダッシュLv": {0: "normal", 1: "? heavy weapons with their own boost-firing rule (Hyper Bazooka, Heavy Rifle, "
                                    "Harpoon Gun)"},
    "射撃タイプ": {0: "doesn't fire (shields, bombs)", 1: "one shot per press", 2: "full auto while held (MGs, Repair Tool)",
              3: "burst: one press fires 連射限界数 shots (GM Rifle, Beam Machine Gun, missile bays)"},
    "射程到達後処理": {0: "vanishes", 1: "explodes (rockets, missiles, grenades)",
                2: "? big beams end there (beam launchers, Phonon Maser, funnel discharge)", 3: "bursts into shrapnel ([Shrapnel] bazookas)"},
    "装備可能ユニット": {0: "dummy", 1: "pilot on foot", 2: "mobile suits", 3: "support attacks", 4: "vehicles (Magella, Type 61)"},
    "カテゴリ": {0: "dummy", 1: "main weapon", 2: "sub weapon", 3: "shared action (melee / tackle)",
             4: "? main weapon with a combined form (Gelgoog Beam Rifle, G-BRD, Stutzer)"},
    "サイズ": {0: "not a shield", 1: "small shield", 2: "medium shield", 3: "large shield", 4: "extra large shield (Guardian, Radiator)"},
    "アニメタイプ": {v: f"motion variant '{chr(97 + v)}' (melee clips x0_atck_<dir>{chr(97 + v)})" for v in range(11)},
    "弾消費タイプ": {0: "per shot", 1: "continuous while held (Repair Tool, flamethrower)"},
    "リロードタイプ": {0: "no ammo", 1: "magazine", 2: "heat gauge (%)"},
    "歩兵リアクション": {0: "none", 1: "? light (Assault Rifle, Chain Gun)", 2: "? stagger (MGs, knives, flash)",
                   3: "? down (beams, sabers)", 4: "? blown away (rockets, missiles)"},
}
WEAPON_KINDS = {0: "none", 1: "fired / thrown", 2: "swung melee", 3: "shield", 4: "other (sub weapon, action)"}
DAMAGE_TYPES = {0: "none", 1: "ballistic", 2: "beam", 3: "melee"}
MELEE_DIRECTIONS = ["Forward (N)", "Back (down swing)", "Left (side swing)", "Right (side swing)"]

# weapon_param UNIQUE: English names
WEAPON_EN = {
    "武器コード": "Weapon code", "弾番号": "Projectile model id", "アクション": "Action (hash)",
    "兵装種別": "Weapon kind (1 fired/thrown, 2 swung melee, 3 shield, 4 other)", "サイズ": "Size",
    "装備セットで表示しない": "Hide in the loadout screen", "弾消費タイプの表示変更": "Show beam ammo as rounds",
    "カテゴリ": "Category (1 main, 2 sub, 3 shared action)", "アニメカテゴリ": "Animation category (how the suit holds it)",
    "アニメタイプ": "Animation type (variant)", "装備可能ユニット": "Who can equip", "弾タイプ": "Projectile type",
    "個別パラメータID": "Projectile / melee table row", "速度": "Projectile speed", "宇宙速度": "Projectile speed in space",
    "ヒット半径": "Hit radius", "宇宙ヒット半径": "Hit radius in space", "対マップヒット半径有効": "Use a terrain hit radius",
    "対マップヒット半径": "Terrain hit radius", "弾を1回分のみ消費する": "Uses ammo once per trigger (bursts)",
    "散弾か": "Shotgun", "狙撃可能か": "Sniper mode", "ヘッドショット可能か": "Can headshot", "伏せ射撃可能か": "Can fire prone",
    "貫通するか": "Pierces", "ユニットを貫通するか": "Pierces suits and shields", "消音するか": "Silenced", "平行撃ちするか": "Parallel shots",
    "拡散撃ちするか": "Fires a spread", "単マズル拡散撃ちするか": "Spread from one muzzle", "拡散同期弾数": "Shots in the spread",
    "拡散角度": "Spread angle", "フレンドリーファイア有効": "Friendly fire", "ASL画面比率": "ASL (lock-on) screen ratio",
    "ダメージ属性": "Damage type (1 ballistic, 2 beam, 3 melee)", "発射許容角度": "Allowed firing angle",
    "効果": "Status effect on hit", "効果時間": "Status effect duration (frames)", "効果間隔": "Status effect tick (frames)",
    "ダメージ": "Status effect damage per tick", "マズルブレするか": "Muzzle sway", "仮想連装砲幅": "Virtual twin-barrel width",
    "左右で撃ち分けするか": "Alternates left/right", "発射時の抜け防止処理を行わない": "Skip the anti-clip check",
    "弾ダメージ無し": "Projectile deals no damage", "爆発視線チェック角度": "Blast line-of-sight angle",
    "ユニット視線チェック角度": "Unit line-of-sight angle", "弾消費タイプ": "Ammo use type",
    "発射時にエフェクト再生待ちを行うか": "Wait for the firing effect", "FF判定無効": "No friendly-fire check",
    "FF低弾速特殊判定を行うか": "Slow-projectile friendly-fire check", "ダミーバルーンか": "Dummy balloon",
    "水面に着弾するか": "Hits the water surface", "水中使用不可": "Not usable underwater", "シールドか": "Is a shield",
    "シールドタックルか": "Is a shield tackle", "ファンネルか": "Is a funnel / bit", "ファンネルパラメータID": "Funnel table row",
    "共有するファンネル": "Shares funnels with weapon", "スキル0": "Weapon skill 1 (skill row)", "スキル1": "Weapon skill 2",
    "スキル2": "Weapon skill 3", "スキル3": "Weapon skill 4", "リアクション": "Reaction on MS (stagger / knockdown kind)",
    "歩兵リアクション": "Reaction on infantry", "ヒット回数": "Hits per attack", "ヒット間隔": "Hit interval",
    "対MS補正": "Damage vs MS (%)", "対歩兵補正": "Damage vs infantry (%)", "対拠点補正": "Damage vs bases (%)",
    "対ビークル補正": "Damage vs vehicles (%)", "対小型ビークル補正": "Damage vs small vehicles (%)",
    "対MS頭部補正": "Head hit (%)", "対MS脚部補正": "Leg hit (%)", "対MS背部補正": "Back hit (%)",
    "対MSシールド補正": "Vs shield (%)", "収束後の武器番号": "Weapon after focus", "収束完了フレーム": "Focus time (frames)",
    "同時発射する武器番号": "Weapon fired at the same time", "停止して射撃するか": "Stops to fire",
    "停止射撃待ちフレーム": "Stop-to-fire wait (frames)", "ダッシュ中の射撃タイプ": "Firing while boosting",
    "ジャンプ中の射撃タイプ": "Firing while jumping", "射撃ダッシュLv": "Boost-firing level", "射撃タイプ": "Firing type",
    "同時発射数": "Shots per trigger", "発射待ち時間": "Fire delay (frames)", "連射速度": "Rate of fire",
    "連射限界数": "Burst limit", "ブレ最小半径（100m地点）": "Spread min (at 100 m)", "ブレ最大半径（100m地点）": "Spread max (at 100 m)",
    "射撃時ブレ最大半径（100m地点）": "Spread max while firing", "発射時のブレ加算値": "Sway added per shot",
    "ブレ最大への移行フレーム": "Frames to reach max sway", "ブレ制動速度": "Sway recovery speed",
    "連射中にブレを制動するか": "Recover sway while firing", "同時発射時にブレるか": "Sway on simultaneous shots",
    "ブレ最低保証距離": "Minimum sway distance", "移動時加算ブレ半径（100m地点）": "Extra spread moving (at 100 m)",
    "ジャンプ時加算ブレ半径（100m地点）": "Extra spread jumping (at 100 m)", "移動時ブレ最大への移行フレーム": "Frames to max sway when moving",
    "移動ブレ制動速度": "Moving sway recovery speed", "リコイルフレーム(最高点)": "Recoil frames (peak)",
    "リコイルフレーム(終了点)": "Recoil frames (end)", "最高点の角度差": "Recoil angle at peak", "終了角度差": "Recoil angle at end",
    "振動": "Vibration", "射程到達後処理": "At max range (0 vanish, 1-3 other)", "消滅時間": "Projectile lifetime (frames)",
    "爆発半径": "Blast radius", "自分に当たるか": "Can hit yourself", "爆発が弾とヒットするか": "Blast hits projectiles",
    "ヒット時のみ爆発する弾": "Explodes only on hit", "分離後の武器番号00": "Splits into weapon 1",
    "分離後の武器番号01": "Splits into weapon 2", "分離開始距離": "Split distance", "使用後クールタイム": "Cooldown after use (frames)",
    "武器変更クールタイム": "Weapon switch cooldown (frames)", "ポンプアクションするか": "Pump action",
    "武器変更禁止時間": "Weapon switch lock (frames)", "リロードタイプ": "Ammo style (0 none, 1 magazine, 2 heat %)",
    "リロード時間": "Reload time (frames)", "チャージ時間": "Charge time (frames)", "リロードアニメ開始時間": "Reload animation start",
    "リロードモデル接続時間": "Reload model attach time", "モデルインデックス": "Muzzle model index", "ジョイント": "Muzzle joint",
    "マズル数": "Muzzle count",
    # LEVEL
    "レベル": "Level", "射程": "Range (m)", "HP": "HP", "威力": "Damage", "よろけ蓄積値": "Stagger build-up",
    "装弾数": "Magazine (heat weapons: 100 = full bar)", "消費弾数": "Ammo / heat % per shot", "レアリティ": "Rarity",
    "DP交換可能階級": "DP shop rank", "DP交換可能階級レベル": "DP shop rank level", "購入DP値": "DP price",
    "購入リサイクルポイント値": "RT price", "年": "Sale year", "月": "Sale month", "日": "Sale day",
    "フラグ": "Shop flags (1 = DP shop)",
}

# weapon_param UNIQUE: category tabs (columns not listed land in "Other")
WEAPON_CATEGORIES = [
    ("Damage & hits", ["ダメージ属性", "ヒット回数", "ヒット間隔", "リアクション", "歩兵リアクション", "対MS補正", "対歩兵補正",
                       "対拠点補正", "対ビークル補正", "対小型ビークル補正", "対MS頭部補正", "対MS脚部補正", "対MS背部補正",
                       "対MSシールド補正", "弾ダメージ無し", "爆発半径", "自分に当たるか", "爆発が弾とヒットするか",
                       "ヒット時のみ爆発する弾", "効果", "効果時間", "効果間隔", "ダメージ"]),
    ("Ammo & timing", ["リロードタイプ", "リロード時間", "チャージ時間", "収束完了フレーム", "使用後クールタイム", "武器変更クールタイム",
                       "武器変更禁止時間", "発射待ち時間", "弾消費タイプ", "弾消費タイプの表示変更", "弾を1回分のみ消費する",
                       "ポンプアクションするか", "リロードアニメ開始時間", "リロードモデル接続時間"]),
    ("Firing", ["射撃タイプ", "連射速度", "連射限界数", "同時発射数", "停止して射撃するか", "停止射撃待ちフレーム",
                "ダッシュ中の射撃タイプ", "ジャンプ中の射撃タイプ", "射撃ダッシュLv", "狙撃可能か", "ヘッドショット可能か",
                "伏せ射撃可能か", "発射許容角度", "ASL画面比率", "散弾か", "平行撃ちするか", "拡散撃ちするか", "単マズル拡散撃ちするか",
                "拡散同期弾数", "拡散角度", "左右で撃ち分けするか", "仮想連装砲幅", "発射時にエフェクト再生待ちを行うか",
                "発射時の抜け防止処理を行わない", "マズル数"]),
    ("Spread & recoil", ["ブレ最小半径（100m地点）", "ブレ最大半径（100m地点）", "射撃時ブレ最大半径（100m地点）", "発射時のブレ加算値",
                         "ブレ最大への移行フレーム", "ブレ制動速度", "連射中にブレを制動するか", "同時発射時にブレるか",
                         "ブレ最低保証距離", "移動時加算ブレ半径（100m地点）", "ジャンプ時加算ブレ半径（100m地点）",
                         "移動時ブレ最大への移行フレーム", "移動ブレ制動速度", "マズルブレするか", "リコイルフレーム(最高点)",
                         "リコイルフレーム(終了点)", "最高点の角度差", "終了角度差", "振動"]),
    ("Projectile", ["弾番号", "弾タイプ", "個別パラメータID", "速度", "宇宙速度", "ヒット半径", "宇宙ヒット半径", "対マップヒット半径有効",
                    "対マップヒット半径", "貫通するか", "ユニットを貫通するか", "射程到達後処理", "消滅時間", "爆発視線チェック角度",
                    "ユニット視線チェック角度", "水面に着弾するか", "水中使用不可", "ダミーバルーンか", "消音するか",
                    "フレンドリーファイア有効", "FF判定無効", "FF低弾速特殊判定を行うか"]),
    ("Links & skills", ["収束後の武器番号", "同時発射する武器番号", "分離後の武器番号00", "分離後の武器番号01", "分離開始距離",
                        "ファンネルか", "ファンネルパラメータID", "共有するファンネル", "スキル0", "スキル1", "スキル2", "スキル3"]),
    ("Kind & animation", ["アクション", "兵装種別", "カテゴリ", "アニメカテゴリ", "アニメタイプ", "サイズ", "装備可能ユニット",
                          "装備セットで表示しない", "シールドか", "シールドタックルか"]),
    ("Muzzles", ["モデルインデックス", "ジョイント"]),
]
WEAPON_LINK_COLS = ("収束後の武器番号", "同時発射する武器番号", "分離後の武器番号00", "分離後の武器番号01", "共有するファンネル")
WEAPON_SKILL_COLS = ("スキル0", "スキル1", "スキル2", "スキル3")

# unit_param UNIQUE / LEVEL categories (English names come from legacy_tk.en_col)
UNIT_CATEGORIES = [
    ("Identity", ["ユニットコード", "ユニット名ランゲージコード", "機体説明ランゲージコード", "出典タイトル", "所属", "ユニットタイプ",
                  "MSタイプ", "名前オーダー", "変形後のユニット番号", "変形後のユニットか？", "地上適正", "宇宙適正",
                  "シリーズ戦指定（１）", "シリーズ戦指定（２）", "シリーズ戦指定（３）", "シリーズ戦指定（４）", "シリーズ戦指定（５）"]),
    ("Body & hit box", ["接触タイプ", "アクション", "頭頂高", "ホバータイプ", "被カウンター不可", "半径", "高さ", "胴回り率", "巨大パーツ",
                        "ドッキング可否", "搭乗距離", "ターゲットオフセット", "ターゲット補正閾値距離", "ターゲット補正後距離",
                        "足の上限界角度", "足の下限界角度", "足の奥行", "足のスケール"]),
    ("Thrusters", ["回復量", "オーバーヒート時間", "ダッシュ開始", "ダッシュ中", "ジャンプ", "再ジャンプ", "強制停止", "離陸",
                   "空中再噴射", "噴射中"]),
    ("Walk & run", ["歩き速度", "歩き基準速度", "歩き加速フレーム", "歩き制動フレーム", "歩き登坂可能角度", "歩き登坂可能段差",
                    "走り基準速度", "走り加速フレーム", "走り制動フレーム（地上）", "走り制動フレーム（宇宙）", "走り登坂可能角度",
                    "走り登坂可能段差", "速度補正前", "速度補正後", "速度補正横", "速度補正前（宇宙）", "速度補正後（宇宙）",
                    "速度補正横（宇宙）", "慣性レート"]),
    ("Boost", ["ダッシュ速度", "ダッシュ加速フレーム", "ダッシュ制動フレーム（地上）", "ダッシュ制動フレーム（宇宙）",
               "ダッシュ最小継続フレーム", "ダッシュ後硬直フレーム", "ダッシュ登坂可能角度", "ダッシュ登坂可能段差"]),
    ("Jump & air", ["ジャンプチャージキャンセルフレーム", "ジャンプチャージ最小フレーム", "ジャンプチャージ最大フレーム", "ジャンプ上昇フレーム",
                    "ジャンプ滞空フレーム", "ジャンプ上昇速度", "ジャンプ上昇加速フレーム", "ジャンプ下降速度", "ジャンプ下降加速フレーム",
                    "ジャンプ移動速度", "ジャンプ急下降速度", "空中移動速度", "空中移動加速フレーム", "空中移動制動フレーム",
                    "空中移動補間レート", "空中上昇速度", "空中上昇加速フレーム", "空中上昇制動フレーム", "空中下降速度",
                    "空中下降加速フレーム", "空中下降制動フレーム", "空中上昇ダッシュ速度", "空中上昇ダッシュ加速フレーム",
                    "空中下降ダッシュ速度", "空中下降ダッシュ加速フレーム", "空中と見なす高さ", "着地制動フレーム", "着地硬直フレーム"]),
    ("Evasion & turning", ["緊急回避タイプ（地上）", "緊急回避速度（地上）", "緊急回避制動開始フレーム（地上）", "緊急回避制動フレーム（地上）",
                           "緊急回避キャンセルフレーム（地上）", "後ろ緊急回避開始角度", "後ろ緊急回避切替角度", "後ろ緊急回避切替フレーム",
                           "緊急回避タイプ（宇宙）", "緊急回避速度（宇宙）", "緊急回避制動開始フレーム（宇宙）", "緊急回避制動フレーム（宇宙）",
                           "緊急回避キャンセルフレーム（宇宙）", "通常旋回速度", "しゃがみ旋回速度", "伏せ旋回速度", "狙撃旋回速度",
                           "停止旋回に移行する角度", "停止旋回フレーム", "旋回フレーム", "急旋回フレーム"]),
    ("Stagger & knockdown", ["地上よろけ移動速度", "地上よろけ移動フレーム", "宇宙よろけ移動速度", "宇宙よろけ移動フレーム",
                             "地上吹き飛び初速", "地上吹き飛び速度", "地上吹き飛び加速フレーム", "地上吹き飛び制動フレーム",
                             "宇宙吹き飛び初速", "宇宙吹き飛び速度", "宇宙吹き飛び加速フレーム", "宇宙吹き飛び制動フレーム",
                             "宇宙吹き飛び時間", "爆散フレーム", "非表示フレーム", "ロストフレーム"]),
    ("Melee lunge & tackle", ["格闘制動フレーム（宇宙）", "挌闘ダッシュ速度", "挌闘ダッシュ加速フレーム", "挌闘ダッシュ制動フレーム",
                              "挌闘ダッシュ継続フレーム", "挌闘ダッシュ終了距離", "タックル速度", "タックル加速フレーム",
                              "タックル制動フレーム", "タックル制動フレーム（宇宙）", "タックル継続フレーム"]),
]
LEVEL_CATEGORIES = [
    ("Stats", ["HP", "耐実弾装甲", "耐ビーム装甲", "耐格闘装甲", "射撃補正", "格闘補正", "コスト", "リスポーン時間", "スラスター最大値",
               "走り速度", "近距離", "中距離", "遠距離", "レアリティ"]),
    ("Shop & release", ["購入DP値", "購入リサイクルポイント値", "DP交換可能階級", "DP交換可能階級レベル", "年", "月", "日", "フラグ"]),
    ("Enhancement", ["必要強化P", "強化可能階級", "強化可能階級レベル", "強化解禁", "最大強化P", "強化補足情報"]),
]

# weapon_param INFIGHT (a suit's melee motions with one melee weapon)
INFIGHT_EN = {0: "Melee number", 1: "Suit (unit row, 0 = default)", 2: "Animation bank (fnv1 of e.g. ms_067; 84696367 = any)", 3: "Swing around",
              4: "No sword clash", 5: "Charge melee", 6: "Cancel frames: forward", 7: "Cancel frames: back (down swing)",
              8: "Cancel frames: left", 9: "Cancel frames: right", 10: "Back swing move speed",
              11: "Back swing move start frame", 12: "Back swing move end frame", 13: "Back swing braking frames (ground)",
              14: "Back swing braking frames (space)", 15: "Melee priority (clash strength)", 16: "Max combo",
              17: "Combo input window (frames)", 18: "Combo factor hit 2 (%)", 19: "Combo factor hit 3 (%)",
              20: "Combo factor hit 4 (%)"}
for _d, _name in enumerate(MELEE_DIRECTIONS):
    for _k, _lab in enumerate(("motion type (0 slash, 1 strike)", "trajectory row", "damage factor (%)", "cut on kill",
                               "frames in melee")):
        INFIGHT_EN[21 + 5 * _d + _k] = f"{_name}: {_lab}"
INFIGHT_CATEGORIES = [("Combo & priority", [0, 1, 2, 3, 4, 5, 15, 16, 17, 18, 19, 20]),
                      ("Cancel & movement", [6, 7, 8, 9, 10, 11, 12, 13, 14])] + \
                     [(d, list(range(21 + 5 * i, 26 + 5 * i))) for i, d in enumerate(MELEE_DIRECTIONS)]

SLASH_EN = {0: "Hit frames: 1st", 1: "Hit frames: 2nd", 2: "Hit frames: 3rd", 3: "Duration: 1st", 4: "Duration: 2nd",
            5: "Duration: 3rd", 6: "Hit radius", 7: "Arc radius", 8: "Height", 9: "Offset front/back",
            10: "Offset left/right", 11: "Tilt", 12: "Start angle", 13: "Arc angle", 14: "Next trajectory row"}
STRIKE_EN = {0: "Start frame", 1: "Duration (frames)", 2: "Hit radius", 3: "Reach", 4: "Max hit length", 5: "X", 6: "Y",
             7: "Z", 8: "Yaw", 9: "Pitch", 10: "Speed", 11: "Next trajectory row"}

# sub tables of weapon_param, rough English
SUB_EN = {
    "ターゲット到達後生存する距離": "Distance it lives on after the target", "射出角度": "Launch angle", "重力加速度": "Gravity",
    "マップヒット時に跳ね返るか": "Bounces off terrain", "バウンド後生存時間": "Lifetime after bounce", "反発係数": "Bounciness",
    "水中での挙動変化を行うか？": "Behaves differently underwater", "水中減速率": "Underwater slowdown",
    "水中発射重力加速度": "Gravity when fired underwater", "水中バウンド無効": "No bounce underwater", "加速するか": "Accelerates",
    "初速": "Initial speed", "加速フレーム": "Acceleration frames", "加速開始フレーム": "Acceleration start frame",
    "射出直進距離": "Straight distance after launch", "射出時追従エフェクト停止": "Stop the trail effect at launch",
    "マズル方向に撃つか？": "Fires along the muzzle", "方向補正速度[rad/m]": "Homing turn rate (rad/m)",
    "方向補正速度[rad/km]": "Homing turn rate (rad/km)", "直進距離": "Straight distance", "エイムターゲット修正": "Aim correction",
    "射程外生存距離": "Distance it lives past max range", "水中からの発射で落下しない": "No drop when fired underwater",
    "水中減速フレーム": "Underwater slowdown frames", "マップヒット時に吸着するか": "Sticks to terrain", "吸着時間": "Stick time",
    "照射時間": "Beam duration (frames)", "照射回転速度": "Beam sweep speed", "反射回数": "Reflections",
    "ターゲット位置の更新を行う反射回数": "Reflections that re-aim", "初期方向補正速度適応フレーム": "Initial homing frames",
    "初期方向補正速度[rad/km]": "Initial homing turn rate", "投擲フレーム": "Throw frames", "投擲速度": "Throw speed",
    "投擲角度": "Throw angle", "点火フレーム": "Ignition frames", "エイム回転速度": "Aim turn speed",
    "ホーミング回転速度": "Homing turn speed", "ロックオン射程": "Lock-on range", "ロックオン時間": "Lock-on time",
    "使用中格闘不可か？": "No melee while in use", "使用中カウンター不可か？": "No counter while in use",
    "ファンネル数": "Funnel count", "飛行速度": "Flight speed", "バリアか？": "Is a barrier", "ダメージ係数": "Damage factor",
    "インコムか？": "Is an incom (wired)", "アニメタイプ": "Animation type", "ダウン方向": "Knockdown direction",
    "吹き飛ぶか？": "Knocks away", "ダメージ発生フレーム": "Damage frame", "ダウン時間": "Down time",
    "発生フレーム": "Start frame", "継続フレーム": "Duration (frames)", "攻撃モーション名": "Attack motion",
    "当たり半径": "Hit radius", "追従ジョイント": "Follows joint", "よろけ蓄積値": "Stagger build-up",
}


# bullet_view_param.bin UNIQUE (a projectile's look; weapon_param 弾番号 picks the row), by position: scale repeats
BULLET_VIEW_EN = {
    0: "Look code", 1: "Projectile model", 2: "Translucent", 3: "Model scale X", 4: "Model scale Y",
    5: "Model scale Z", 6: "Instant hit (no flight)", 7: "Length", 8: "Restore frames", 9: "Spin X (deg/s, end over end)",
    10: "Spin Y (deg/s, flat)", 11: "Spin Z (deg/s, roll)", 12: "Trail effect (follows it in flight)",
    13: "Trail effect scale X", 14: "Trail effect scale Y", 15: "Trail effect scale Z", 16: "Trail point light",
    17: "Hit effect (ground)", 18: "Hit effect on infantry", 19: "Hit effect on MS", 20: "Hit effect on shield",
    21: "Hit effect on I-Field", 22: "Hit effect scale X", 23: "Hit effect scale Y", 24: "Hit effect scale Z",
    25: "Hit point light", 26: "Hit smoke", 27: "Piercing shot: ground hit effect chance (%)",
    28: "Hit effect far away (LOD)", 29: "LOD switch distance", 30: "LOD switch FPS", 31: "Reflect effect",
    32: "Reflect effect scale", 33: "Reflect point light"}


def table_names(fname, table, header):
    """English column labels for a table (falls back to the Japanese name)."""
    if fname == "bullet_view_param.bin" and table == "UNIQUE":
        return [BULLET_VIEW_EN.get(i, str(h)) for i, h in enumerate(header)]
    if fname == "weapon_param.bin" and table == "INFIGHT":
        return [INFIGHT_EN.get(i, h) for i, h in enumerate(header)]
    if fname == "weapon_param.bin" and table == "SLASH":
        return [SLASH_EN.get(i, h) for i, h in enumerate(header)]
    if fname == "weapon_param.bin" and table == "STRIKE":
        return [STRIKE_EN.get(i, h) for i, h in enumerate(header)]
    out = []
    for h in header:
        h = str(h)
        out.append(WEAPON_EN.get(h) or SUB_EN.get(h) or _unit_en(h))
    return out


def _unit_en(h):
    try:
        from . import legacy_tk
        return legacy_tk.en_col(h)
    except Exception:
        return h


def categorize(header, categories, skip=()):
    """[(category, [column index])] for a header, keeping header order; unlisted columns go to "Other".
    Repeated names (muzzle pairs) all land in their category."""
    used = set()
    out = []
    for cat, names in categories:
        idx = [i for i, h in enumerate(header) if h in names and i not in skip]
        used.update(idx)
        if idx:
            out.append((cat, idx))
    rest = [i for i, h in enumerate(header) if i not in used and i not in skip and h]
    if rest:
        out.append(("Other", rest))
    return out


def col_key(header, i):
    """The events.json key for column i: its name when unique, else "#i"."""
    h = header[i]
    return h if header.count(h) == 1 else f"#{i}"
