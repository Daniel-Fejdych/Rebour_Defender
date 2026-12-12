This is an open source project, aiming to create a dynamic shooter / fighter game, that has an interesting weapon progression.

## Requirements

* Python 3.9 or newer
* [PyGame](https://www.pygame.org/) 2.1 or newer

```bash
python -m pip install -r requirements.txt        # to play
python -m pip install -r requirements-dev.txt    # to play and run the tests
```

## Running the game

Any of these work, from any working directory:

```bash
python platform_fighter_basic.py     # original entry point, still supported
python -m platform_fighter           # run the package directly
```

If you install the project (`python -m pip install -e .`), a `platform-fighter`
command is also available.

The game opens on the **main menu**:

* **Continue** loads your most recent save.
* **New game** asks which of the **3 save slots** to use, and asks before
  overwriting one.
* **Load game** lists the slots.
* **Controls** rebinds keys.
* **Delete save** erases a slot, damaged ones included, after asking for
  confirmation.
* **Quit** exits.

### Saving

* **Esc** opens the **pause menu**, which stops the game. From there you can
  resume, save to your slot, load another slot, go back to the main menu,
  or quit.
* The game **saves automatically** when you quit, close the window or go
  back to the main menu. A new game also saves straight away, so its slot
  is taken.
* **Loading** puts you at the entrance of the room you saved in, as if you
  had just come through that door. An uncleared room's enemies are back; a
  cleared room heals you.
* Saves are JSON files in `saves/` (`slot_1.json` ...), which git ignores.
  They're written safely, so a crash while saving can't destroy the previous
  save. Saves from a *newer* version of the game are refused. Saves still
  load if content was removed since: missing weapons, items or rooms are
  just dropped.

### Controls

| Key | Action |
|---|---|
| A / D (or arrows) | Move left / right |
| W (or Up) | Jump. Hold for a full jump, tap for a short hop |
| S (or Down) | Fast-fall in the air. Combined with attack in the air: plunge or slam |
| Space (or J) | Attack. Press again during a swing to combo |
| Left Shift (or K) | Special attack. Some specials charge while held |
| Left Ctrl (or L) | Dash (costs stamina, brief invulnerability) |
| Tab (or Q) | Switch weapon |
| E | Use what you're standing on: go through a door, open a chest, craft at a station |
| M | Fast travel (once you own the Wayfinder's Compass) |
| Esc | Pause menu (save / load / fast travel / controls / main menu / quit); also closes menus |
| In the crafting menu | W/S (or arrows) select, Space/Enter craft, E/Esc close |
| F1 | Toggle the hitbox debug overlay |
| F11 | Toggle fullscreen |

These are the default keys. All of them can be changed; see "Key bindings"
below.

### Key bindings

Keys can be rebound in-game: **Controls** in the main menu or the pause
menu. Pick an action and press the new key; it replaces that action's
keys. **Reset to defaults** undoes everything.

The bindings live in **`keybinds.ini`** in the project folder. They're shared
by every save, and the file is plain text you can edit in any text editor,
with no need to start the game:

```ini
[keys]
jump   = w, up          # several keys per action, comma separated
attack = space, j, return
dash   = left ctrl, l
```

* Key names are pygame's: `a`, `space`, `return`, `tab`, `left shift`,
  `left ctrl`, `up`, `f5`, and so on.
* The game rewrites the file when you rebind in-game. Deleting the file
  restores the defaults.
* Mistakes never lock you out. An unknown key name is ignored, and an
  action left without keys gets its default. The game reports both on the
  main menu.
* **Esc** always works as back / pause, and **F1** is kept for the debug
  view.
* On-screen hints such as "[E] Open chest" always show the keys you
  actually bound.

## How the game works

### Rooms, doors and progression

The world is a set of **rooms** (25 in the shipped `levels.txt`) connected by
numbered **doors**. To go through a door, stand in the doorway and press
**E**. Every door works in both directions, so you can always backtrack.
The key has to be pressed again after you arrive; holding E will not send
you straight back.

Each room has a **tier** from 1 to 5. Tiers measure danger and reward.
Little pips above each door show the tier of the room behind it. Gold pips
mean that room is a higher tier than the one you're in, and a small green
mark means it's already cleared. Doors to higher-tier rooms are **guarded**,
and the bigger the jump in tier, the stronger the guard. The secret door
from the Collapsed Tunnel (tier 1) straight to the Hidden Cache (tier 3), for
example, has an elite warden and two wardens on it, while an ordinary
tier 1 → 2 door has one warden.

* **Clearing a room** (killing every enemy in it) pays a one-time clear
  reward and **fully heals** you. After that the room stays empty for good.
* **Entering a cleared room** (including rooms with no enemies) also fully
  heals you.
* **Leaving a room you haven't cleared** resets it. Its enemies are all back,
  at full health, when you return.
* **Dying** shows "YOU DIED", then puts the game back **exactly as it was
  when you entered the room**. You come back at the same door with the same
  health (not full), and the same stamina, mana and rage, inventory,
  equipment and room progress. Anything gained during the failed visit is
  lost: pickups, crafted items and opened chests. The room's enemies are
  back.
* On entering a room you are invulnerable for 1 second, so a guard next to
  the door can't hit you on the first frame.

### Bosses and winning

* **The Hollow King** waits in the **Throne Room** (tier 5). He drops **one
  crown shard**. Both bosses sleep until you come close, or until you hit
  them, so you can't shoot them safely from the doorway.
* Behind him is the **Sanctum of Ascension** with the **Ascension Altar**,
  where a crown shard **ascends** one main weapon. The King doesn't respawn,
  so at first you must choose which weapon to ascend.
* Past the Sanctum's guards is **the Abyssal Throne** (tier 6) with **The
  Hollow Emperor**. He's a stronger King with different habits, meant to
  catch out a player who learned the first fight:
  * **Phase 1:** he keeps further away and hops, and fires 4-way fans. His
    charge wind-up is shorter, he sometimes **feints** (backs off, then
    charges late), and every charge is followed by a quick **second
    charge**.
  * **Phase 2:** he summons diving **bats** instead of imps, and kites
    instead of walking in.
  * **Phase 3:** adds a close-range **ground quake** with its own wind-up.
* The Emperor drops **five crown shards** plus the steel and cores to
  ascend every remaining weapon.

**You win** when every room is cleared, every chest is opened and every
craftable weapon has been crafted (the five basic ones, the Steel Sword and
all five ascended weapons). A victory screen appears once; afterwards you
can keep playing. The pause menu shows your progress toward each
condition.

Winning is impossible without the Emperor: the King's single shard only
ascends one weapon.

### Resources and the inventory

Every enemy has a **drop table**. Killing it gives resources such as `scrap`,
`iron`, `essence`, `crystal` and the boss's `crown_shard`. Clearing a room
gives its **clear reward** on top. Everything goes into the player's
inventory, which is shown in the HUD. Resources don't do anything yet; they
are meant for crafting later. The inventory already supports what crafting
will need: `has({...})`, and the all-or-nothing `remove_all({...})`.

Enemies summoned by other enemies drop nothing, so the boss can't be farmed
for loot. Summoned minions also disappear when their summoner dies.

### The enemies

| Symbol | Enemy | Behaviour (state machine) |
|---|---|---|
| `G` | Grunt | Patrols. When it spots you, it pauses briefly (yellow) and then chases. Gives up and walks home if you lead it too far. Runs away once when badly hurt. |
| `W` | Door Warden | Holds its post next to a door. Engages when you come close and walks back when pulled away (a "leash"). |
| `E` | Elite Warden | A tougher warden with a longer leash. It's defined with `extends: "warden"`. |
| `F` | Cave Bat | Roosts until it sees you, then hovers overhead. Flashes blue, dives at you diagonally, and backs off. |
| `C` | Charger | Patrols. When you're level with it, it winds up (pink) and charges. If it slams into something, it's **stunned** (grey) and open to attack. |
| `S` | Sentry Turret | Doesn't move. Fires aimed bolts while it can see you; walls block its line of sight. |
| `A` | Skirmisher | Keeps shooting distance, walking backwards while facing you. Fires aimed arrows and runs away if you get too close. |
| `I` | Imp | Small, erratic flyer. Wanders, darts at you, and backs off. |
| `R` | Brute | Slow, with a huge smash attack. Enrages below 40% health (orange, faster). |
| `B` | The Hollow King | **Boss**, with three phases. Phase 1: 3-way aimed fans and telegraphed charges. Phase 2 (below 60%): roars, presses in, fires 5-way fans and **summons imps**. Phase 3 (below 25%): frenzy. |

## The player

### Movement

Running speeds up and slows down gradually (with less control in the air).
Jumping has:

* **coyote time**: you can still jump for 0.14 s after running off a ledge;
* **jump buffering**: pressing jump just before landing still works;
* **variable height**: release jump early for a short hop.

**Dashing** costs stamina, gives brief invulnerability and has a cooldown.
You get one air dash per jump. **Fast-fall** (hold S in the air) drops you
faster. Getting hit knocks you back and briefly stuns you.

All of this is tuned by stats in `player.json`. Equipment can change any
stat. For example, the Feather Charm accessory adds `air_jumps +1`, which
gives a permanent double jump.

### Resources

`player.json` defines resource **pools**, all of which regenerate or decay
by themselves:

* **stamina**: attacks and dashes; regenerates shortly after use.
* **mana**: spells; regenerates slowly.
* **rage**: builds when you hit or get hit, and decays over time.

A pool names the stat for its maximum and the stat for its per-second
regeneration (negative regeneration means it decays). Adding a new resource
is configuration only.

### Weapons

You start with the **Iron Sword** and the **Kill Rod** (see below). Every
other weapon is **crafted** (see "Crafting"). Press **Tab** to switch
between the weapons you own.

| Weapon | Attack | Special | Uses |
|---|---|---|---|
| Iron Sword | 3-hit combo; air slash; **down+attack in the air = plunge** | Thrust: **hold to charge** for up to double damage | stamina |
| Long Spear | Long double jab; air thrust | Lunge: damage grows with **running speed** | stamina |
| Iron Mace | Smash; **in the air: slam**, damage grows with **falling speed** and ends in a **shockwave** | Ground pound (hold to charge) | stamina |
| Ember Staff | Fire bolt that **aims at enemies**; a weak bonk with no mana | Nova: burst around you that refunds mana on hit | mana |
| Bearded Axe | 2-hit chop combo; builds extra **rage** | Whirlwind: costs 50 rage, multi-hit, stronger the **lower your health** | stamina, rage |
| Steel Sword | The sword's moves, hitting harder and a little faster (Master Forge only) | Charged thrust | stamina |
| Ascended weapons | The same moves, much stronger, each with a twist: the sword heals on hit, the spear is faster, the mace's shockwave is twice as wide, staff bolts split in three, the axe builds rage faster | | |
| **Kill Rod** (playtest) | Burst that kills anything around you | Long-range aimed beam that pierces | nothing |

**The Kill Rod is a playtesting tool.** While it's equipped you can't be
hurt, and every hit deals a million damage. It works through an
`invulnerable` stat that it raises by 1, which any item could also use.
For real play, remove `"kill_rod"` from `"weapons"` under `"equipment"` in
`player.json`.

Accessories are defined in `items.json`: Feather Charm, Swift Boots, Ring
of Endurance, Mana Crystal, Vampiric Fang and Berserker Band. Right now only
the **Feather Charm** (a permanent double jump) can be crafted. Crafted
accessories are equipped automatically while one of the 2 slots is free.
To try any accessory directly, add it to `"accessories"` under `"equipment"`
in `player.json`.

## Fast travel

Craft the **Wayfinder's Compass** at the workbench. From then on, press
**M** (or choose *Fast travel* in the pause menu) while standing in a
**cleared** room. The menu lists every cleared room you can reach **through
cleared rooms only**, and you arrive through the door that route would
enter by. Arriving in a cleared room heals you, as usual. If fast travel
isn't possible, the game says why: no compass, this room isn't cleared, or
no cleared route.

**Why this design.** I considered four options:

1. **Waystone objects** in chosen rooms. They add level clutter and only
   connect hand-picked rooms, which doesn't match "any two cleared rooms
   with cleared rooms in between".
2. **A consumable scroll** crafted per trip. That's tedious, and it drains
   resources the win condition depends on.
3. **Always available.** Simple, but there's nothing to earn.
4. **A permanent crafted compass plus a travel menu limited to cleared
   routes** (chosen). It follows your rule exactly, since travel only skips
   walks you've already made safe. It's earned once, needs no new level
   content, and can't be used to skip danger.

The compass is a crafting **unlock**: a new kind of recipe output
(`{"type": "unlock", "id": "fast_travel"}`) for permanent abilities that
aren't accessories, so it doesn't take an accessory slot. Unlocks are
saved, and like everything else they're undone if you die in the room where
you crafted them.

## Crafting and chests

**Crafting stations.** Stand at a station and press **E**; the game pauses
while the menu is open. Long lists scroll. Each recipe shows your resources
against its cost (gold = enough, red = missing). It's marked *owned* once
you have the item, and says what's needed if it depends on something you
don't have yet.

| Station | Where | Makes |
|---|---|---|
| **Workbench** (level 1) | starting room | materials, basic weapons, Feather Charm |
| **Master Forge** (level 2) | Foundry (tier 3) | everything above + steel, enchanting, Steel Sword, expensive extras |
| **Ascension Altar** (level 3) | Sanctum of Ascension (after the first boss) | everything above + ascended weapons |

**Crafting chains.** Gear is made from *materials*, which are made from
resources or from other materials. Material recipes can be crafted as often
as you like:

```
scrap, iron, crystal, essence  (dropped, rewarded, found in chests)
 ├─ Iron Ingot        3 iron + 8 scrap                   (workbench)
 ├─ Reinforced Haft   15 scrap + 1 iron                  (workbench)
 ├─ Arcane Dust       2 essence + 1 crystal              (workbench)
 ├─ Steel Bar         2 iron ingot + 2 crystal + 10 scrap   (forge)
 └─ Enchanted Core    2 arcane dust + 3 crystal             (forge)
```

| Recipe | Cost | Station |
|---|---|---|
| Long Spear | 2 reinforced haft, 1 iron ingot, 25 scrap | Workbench |
| Iron Mace | 1 reinforced haft, 3 iron ingot, 35 scrap | Workbench |
| Ember Staff | 1 reinforced haft, 3 arcane dust, 2 crystal | Workbench |
| Bearded Axe | 1 reinforced haft, 2 iron ingot, 4 essence, 20 scrap | Workbench |
| Feather Charm (double jump) | 3 arcane dust, 5 essence, 40 scrap | Workbench |
| Wayfinder's Compass (fast travel) | 2 iron ingot, 2 arcane dust, 30 scrap | Workbench |
| Smelt Iron (repeatable) | 12 scrap → 1 iron | Workbench |
| Steel Sword | 3 steel bar, 1 reinforced haft, 40 scrap | Master Forge |
| Heart of Vigor (+50 max health) | 2 enchanted core, 2 steel bar, 10 essence | Master Forge |
| Swift Boots | 2 steel bar, 4 arcane dust, 60 scrap | Master Forge |
| Vampiric Fang | 3 enchanted core, 15 essence, 6 crystal | Master Forge |
| Ascended Sword / Spear / Mace / Staff / Axe | 1 crown shard, 2 steel bar, 1 enchanted core (you must own the normal weapon) | Ascension Altar |

**Balance.** Crafting everything now takes most of what a full playthrough
guarantees (over 60% of its scrap), where before it took a small fraction.
A test checks that a run's *guaranteed* income covers every weapon, and
every weapon plus all the extras, so buying the extras can never make the
game unwinnable. Only wasting resources on repeatable recipes could do that.

**Chests** give exactly the resources written in the level file, with no
randomness. An opened chest stays open for good, so chests can't be farmed.
There are 8, and deeper tiers hold richer ones. If you die in a room, a
chest opened during that visit is closed again, along with everything else
from the visit.

### crafting.json

```jsonc
{
  "stations": {
    "workbench": {"name": "Workbench", "level": 1, "color": [150, 110, 60]},
    "forge":     {"name": "Master Forge", "level": 2}
  },
  "recipes": {
    "spear": {"level": 1, "cost": {"scrap": 20, "iron": 2},
              "gives": [{"type": "weapon", "id": "spear"}]},
    "steel_sword": {"level": 2, ...}
  }
}
```

* **Station levels.** A station can make every recipe whose `level` is at
  most its own. So the level-2 forge makes everything the workbench makes,
  plus the level-2 recipes.
* **`requires`** lists things you must already own but don't use up, e.g.
  `[{"type": "weapon", "id": "spear"}]` to ascend a spear.
* **What a recipe gives** (`gives`), from a registry in `crafting.py`:
  * `weapon` (`id`);
  * `accessory` (`id`);
  * `resource` (`resource`, `amount`);
  * `stat`, a permanent upgrade (`stat`, `add` or `mul`);
  * `unlock`, a permanent ability (`id`; currently `fast_travel`).

  Weapons, accessories and upgrades are one-off: once you own one, its
  recipe shows as owned. Recipes that only give resources can be repeated.
  A new kind of output is one `@grant(...)` function.
* `name` defaults to what the recipe gives. `description` appears in the
  menu.
* Problems are all reported together: unknown weapons, accessories or
  stats, recipes above the best station's level, and bad costs.

## Weapons, moves and accessories (items.json)

### How a move works

Every move has three phases:

```
windup  ->  active  ->  recovery
(tell)      (hitboxes)  (can combo / be cancelled)
```

* **Starting a move.** Attack and special each have an ordered list of
  moves. Pressing the button starts the first move in its list whose
  `requires` are met, that is off `cooldown`, and whose `cost` you can pay.
  Presses are buffered for 0.15 s, so pressing slightly early still works.
* **Combos.** Pressing the same button during the combo window (part of
  the recovery) starts the move named in `combo.next`.
* **Cancelling.** Once `cancel_window` of the recovery has passed, jumping,
  dashing or attacking cancels the rest of the move. With
  `"dash_cancel": true`, a dash can cancel the move at any time. Getting hit
  interrupts moves unless they have `"interruptible": false`.
* **Charging.** A move with `charge` keeps winding up while its button is
  held, for up to `charge.max` seconds. The `charge` scaler turns the charge
  into damage.
* **Damage.** It's worked out when the hitbox connects: `damage` ×
  the `damage_mult` stat × every scaler. Each target is hit at most once per
  move, unless the move has `rehit` (seconds between repeat hits).

### Move fields

```jsonc
"slam": {
  "requires": {"in_air": true},              // when the move may start
  "windup": 0.1, "active": 1.5, "recovery": 0.3,   // seconds (divided by the attack_speed stat)
  "cooldown": 0,                              // extra seconds before this move can start again
  "damage": 10, "cost": {"stamina": 12},
  "knockback": [260, -260], "hitstun": 0.4,   // x pushes away from you
  "scaling": [{"type": "fall_speed", "per": 100, "bonus": 0.25, "max": 5.0}],
  "hitboxes": [{"shape": "rect", "offset": [-18, 4], "size": [36, 30]}],
  "land_hitboxes": [{"shape": "rect", "offset": [-54, -6], "size": [108, 22], "end": 0.12}],
  "motion": {"lunge": [0, 250], "gravity_scale": 1.3, "max_fall_scale": 1.8,
             "land_cancel": true, "lock_facing": false},
  "combo": {"next": "slam2", "window": [0.0, 0.3]},  // seconds into recovery (default: all of it)
  "charge": {"max": 0.8},
  "effects": [{"on": "hit", "type": "restore", "pool": "mana", "amount": 2}],
  "interruptible": true, "cancel_window": 0.5, "dash_cancel": false, "rehit": 0
}
```

**Hitboxes.** `start` and `end` are seconds into the active phase; by default
a hitbox lasts the whole phase. Offsets are measured from your centre, with
x pointing the way you face. The shapes are:

| Shape | Parameters | Notes |
|---|---|---|
| `rect` | `offset` (near top corner), `size` | A plain box |
| `arc` | `radius`, `from`, `to` (degrees: 0 = forward, -90 = up, 90 = down), `center`, `segments`, `size`, `sweep` | A swing: boxes along an arc light up one after another (`"sweep": false` = all at once) |
| `projectile` | `offset`, `size`, `velocity`, `lifetime`, `aim`, `aim_range`, `gravity`, `pierce`, `count`, `spread` | Flies on its own. `aim` targets the nearest enemy in front (within `aim_range` px, default 520); without `pierce` it stops at the first hit |

**Motion.** These fields control how a move affects your movement:

* `speed_scale`: how fast you can run during the move.
* `gravity_scale`: gravity strength during the move.
* `max_fall_scale`: terminal velocity multiplier.
* `lock_facing`: you can't turn around mid-move.
* `lunge`: a velocity applied when the active phase starts.
* `hold_velocity`: keeps the lunge speed through the active phase.
* `land_cancel`: landing ends the active phase and spawns `land_hitboxes`.

**Requirements:**

* `on_ground`, `in_air`, `holding_down`, `holding_up`, `moving` (true or false);
* `min_fall_speed` (a number);
* `health_below` (a fraction of max health);
* `pool_at_least` (e.g. `{"rage": 50}`).

**Scalers** (damage multipliers):

| Scaler | Parameters | Multiplier |
|---|---|---|
| `fall_speed` | `per`, `bonus`, `max` | 1 + bonus × (fastest fall during the move ÷ per) |
| `speed` | `per`, `bonus`, `max` | the same, using horizontal speed when the hit lands |
| `charge` | `bonus` | 1 + bonus × charge (0–1) |
| `pool_fraction` | `pool`, `bonus` | 1 + bonus × how full the pool is (`"health"` works too) |
| `missing_health` | `bonus` | 1 + bonus × fraction of health missing |
| `airborne` | `bonus` | 1 + bonus while in the air |

**Effects.** Each effect has an event: `"on": "hit"`, `"hurt"` or `"kill"`.
They can be placed on moves, on weapons, on accessories, or globally in
`player.json`:

* `restore`: adds to a pool, or heals with `"pool": "health"`;
* `heal`: heals a flat `amount` and/or a `fraction` of the damage dealt.

### Weapons and accessories

```jsonc
"mace": {
  "name": "Iron Mace", "description": "...", "color": [150, 150, 160],
  "modifiers": [{"stat": "move_speed", "mul": 0.9}],      // while equipped
  "effects": [],
  "inputs": {"attack": ["slam", "smash"], "special": ["slam", "ground_pound"]},
  "moves": { ... }
},
"steel_mace": {"extends": "mace", "name": "Steel Mace", "moves": {"smash": {"damage": 28}}}
```

An accessory has `modifiers` (any stat), `abilities` (movement abilities it
grants) and `effects`:

```json
"feather_charm": {"name": "Feather Charm", "modifiers": [{"stat": "air_jumps", "add": 1}]}
```

The loader checks `items.json` against `player.json` and reports every
problem at once. For example, it catches modifiers for stats that don't
exist, costs in unknown pools, combos into missing moves, and unknown
shapes, scalers or effects.

For crafting later, the game code can call
`player.equipment.give_weapon(id)`, `equip_weapon(id)`,
`equip_accessory(id)` and `unequip_accessory(id)`. Stats update immediately.

### Extending the systems in code

Each building block is a registry entry. Once registered, it can be used
from JSON straight away, and the validator knows about it:

```python
from platform_fighter.combat_rules import requirement, scaler, shape, effect
from platform_fighter.movement import Ability, ability

@scaler("combo_count", {"bonus"}, {"bonus"})            # damage multiplier
def _combo_count(ctx, params): ...

@requirement("near_wall")                               # "requires": {"near_wall": true}
def _near_wall(ctx, value): ...

@effect("ignite", {"duration"})                         # {"on": "hit", "type": "ignite", ...}
def _ignite(ctx, params): ...

@ability("wall_jump")                                   # granted by player.json or an accessory
class WallJump(Ability):
    def update(self, frame): ...                        # read frame.input, set self.body.vel
    def on_land(self): ...
```

## Making levels

Levels live in `levels.txt`:

```
// Comments start with two slashes.
room 3 name="Collapsed Tunnel" tier=1
reward scrap=5                      (optional; otherwise the tier default)
door 2 -> 6:1                       (door 2 here <-> door 1 of room 6)
door 3 -> 24:1
#########################
#.........W.E.3.........#
...
#1...........G.........2#
#########################
```

| Grid symbol | Meaning |
|---|---|
| `#` | Solid tile |
| `.` | Empty space |
| `P` | Player start. There must be exactly one in the whole file. |
| `1`–`9` | A door. Each digit can appear once per room, and the door must stand on a `#`. |
| `A`–`Z` | An enemy spawn. The letter is the enemy's `symbol` from `enemies.json`. |
| `a`–`z` | An **object** (chest, crafting station) declared with an `object` line; it must stand on a `#` |

**Objects** are declared in the room header and placed with their letter:

```
object w crafting_station station=workbench
object c chest scrap=12 iron=2
```

Each kind checks its own parameters. A chest needs whole-number amounts,
and a station needs a station id from `crafting.json`. A new kind (a lever,
a shop...) is one class registered with `@object_kind(...)` in
`platform_fighter/objects.py`. It needs a `prompt()` (the text shown when
you stand on it) and an `interact()` (what E does).

* **Doors are two-way.** Write each link once, on either side; the reverse
  link is added automatically. Writing it on both sides is fine as long as
  both sides agree. Links that don't match, doors that don't exist, and doors
  that lead nowhere are all errors.
* **Tiers and rewards.** `tier=` sets a room's difficulty/reward level. With
  no `reward` line, the clear reward comes from `DEFAULT_CLEAR_REWARDS` in
  `config.py`. Rooms without enemies give no reward.
* **Room size.** Rooms can be any size (up to a sanity limit of 1000×1000
  tiles). Rooms bigger than the screen **scroll with the player**; smaller
  ones are centred.
* **Guarding a door** just means placing enemies next to it. Wardens (`W`, `E`)
  are designed for this: they stay at their post and return to it.
* **Big enemies** (like the 56 px boss) stand on their cell's floor and
  extend up and sideways, so leave them room. The game reports an error if
  one would overlap a wall.

### Checking your levels

```bash
python -m platform_fighter.level_check
```

This loads all the configuration files with their normal validation, prints
an overview of every room, and checks that:

* every room can be reached from the start through doors;
* inside each room, every door, chest and crafting station can be reached
  **on foot** from every door and from the start;
* every enemy fits at its spawn point, and every object is valid.

The on-foot check doesn't use a hand-written jump model. It **records real
jumps by running the actual player movement code**: full jumps, short hops,
and jumps that steer late, in both directions. It then replays them against
the room's tile grid. A recorded jump that bumps into a wall or ceiling is
thrown away, so the check is conservative, and dashing is not assumed. The
check is run once for each weapon, because weapons can change movement stats.
Changes to movement or stats are therefore picked up automatically. A test
checks that the replay matches the real game.

With the shipped movement, the player can climb ledges up to 3 tiles high
and cross gaps of up to 5 tiles at the same height.

## Configuring enemies

All enemies are defined in `enemies.json`; no Python changes are needed to
add, tune or re-behave an enemy. Any key starting with `_` is a comment. The
loader checks the whole file and reports **every** problem at once, with the
enemy, state and field it's in, e.g.
`enemy 'grunt' ai state 'chase': unknown condition 'player_near' (known: after, ...)`.

### Enemy fields

(Comments below are for explanation only; JSON itself has none. Use `"_comment"` keys instead.)

```jsonc
"grunt": {
  "symbol": "G",               // letter used in levels.txt (optional for summon-only enemies)
  "name": "Grunt",             // display name (default: from the key)
  "color": [200, 0, 0],
  "size": [28, 28],            // pixels (default 28x28)
  "health": 100,
  "speed": 150,                // base speed; movements can scale it
  "jump_speed": 420,
  "gravity": true,             // false = flies/floats
  "boss": false,               // true = big health bar at the bottom of the screen
  "knockback_resistance": 0.0, // 0 = full knockback/hitstun from hits, 1 = immovable
  "attacks": { "melee": { ...attack... } },
  "drops": [ {"resource": "scrap", "amount": [1, 3], "chance": 1.0} ],
  "ai": "melee_patroller"      // a behavior name, or an inline AI object
}
```

**Inheritance:** `"extends": "warden"` copies another enemy and merges your
changes on top. Nested objects are merged key by key, so
`"attacks": {"melee": {"damage": 16}}` changes only the damage; lists and
plain values are replaced. Inline AI objects can likewise
`"extends": "<behavior>"`.

**Attacks** are simple, single-hitbox moves. They have `offset`, `size`,
`damage`, `duration` and `cooldown`, plus optional `knockback` [x, y] and
`hitstun`. Add `velocity` to make a projectile, plus `"aim": true` to fire
it at the player, and `count` / `spread` (degrees) for a fan of
projectiles. (The player's weapons use the richer move format described in
"Weapons, moves and accessories".)

**Drops:** `amount` is a number or `[min, max]`, and `chance` (0–1) is
optional.

### Behaviors: the AI state machine

Shared AIs live under `"behaviors"`, and enemies refer to them by name. An AI
is a set of **states**. Each frame, the enemy takes at most one
**transition** (global transitions are checked first, then the current
state's, in order) and then acts out the state it is in:

```jsonc
{
  "initial": "patrol",
  "transitions": [                                 // checked from any state
    {"to": "flee", "when": {"health_below": 0.25}, "once": true}
  ],
  "states": {
    "patrol": {
      "move": {"type": "patrol", "range": 96, "speed_scale": 0.5},
      "face": "movement",                          // or "player"
      "jump": {"when_blocked": true, "when_player_above": 48, "chance": 0.01},
      "attacks": [{"attack": "melee", "when": {"player_within": 58}, "chance": 0.15}],
      "summon": {"enemy": "imp", "interval": 5, "max": 2, "count": 1},
      "contact_damage": 0,                         // damage on touch while in this state
      "tint": [255, 220, 120],                     // colour while in this state (telegraphs!)
      "transitions": [
        {"to": "chase", "when": {"player_within": 260, "line_of_sight": true}}
      ]
    }
  }
}
```

* **`when`** conditions must *all* be true, and are checked in the order
  written, so put `chance` last. For "or", write several transitions to the
  same state.
* Global transitions can be limited with `"from": [states]` and made to fire
  only once per enemy with `"once": true`. The boss uses this for its phases.
* `attacks` entries fire when their `when` holds, the attack is off
  cooldown, and their `chance` roll (if any) succeeds.

**Conditions:**

| Condition | True when… |
|---|---|
| `player_within` / `player_beyond` (px) | the player's centre is within / farther than the distance |
| `player_dy_within` (px) | the player is at about the same height |
| `player_above` / `player_below` (px) | the player is higher / lower by more than this |
| `line_of_sight` (bool) | no tile blocks the line to the player |
| `health_below` / `health_above` (0–1) | health is below / at least this fraction of the maximum |
| `after` / `before` (s) | time spent in the current state |
| `chance` (p) | a random roll; `p` is the per-frame chance at 60 FPS |
| `away_from_home` / `near_home` (px) | distance from the spawn point |
| `on_ground`, `blocked` (bool) | physics flags (`blocked` = bumped into something) |
| `minions_below` (int) | fewer than this many of its summons are alive |

**Movement types** (`move.type`). All of them accept `speed` (absolute) or
`speed_scale` (times the enemy's speed):

| Type | Extra parameters | What it does |
|---|---|---|
| `idle` | | stand still (flyers hover in place) |
| `approach` | `stop_distance`, `avoid_ledges` | go toward the player; walkers step off ledges to reach a player below |
| `flee` | `avoid_ledges` | go away from the player |
| `keep_distance` | `min`, `max`, `avoid_ledges` | kite: back off inside `min`, close in beyond `max` |
| `patrol` | `range`, `avoid_ledges` (default true) | walk back and forth around home, turning at walls and ledges |
| `return_home` | `avoid_ledges` | go back to the spawn point |
| `dash` | | charge toward where the player was when the state began (diagonal dives for flyers) |
| `hover` | `offset` [x, y], `bob` | flyers: hold a point relative to the player |
| `wander` | `interval` | pick a random direction every `interval` seconds |

### Adding new AI building blocks in code

New conditions and movements are registered with decorators in
`platform_fighter/ai.py`. They can then be used from JSON straight away, and
the validator knows about them:

```python
from platform_fighter.ai import condition, movement

@condition("player_airborne", bool)
def _player_airborne(ctx, expected):
    return (not ctx.player.on_ground) == expected

@movement("strafe", params={"amplitude"})
def _strafe(ctx, params):
    ...  # set ctx.enemy.vel
```

## Performance (big rooms)

How expensive a frame is depends on the screen and on nearby things, not
on the size of the room:

* **Collision.** Tiles are indexed in a grid (`TileMap`), and characters in
  a per-frame spatial index (`SpatialIndex`). Movement, hitboxes, AI line of
  sight and ledge checks only look at nearby cells.
* **Drawing.** Tiles are pre-rendered into 512 px chunks the first time
  they come into view. Only chunks under the camera are drawn, and at most
  64 chunks are cached, so memory stays flat. Off-screen doors, objects,
  characters and hitboxes are skipped. HUD text, swing overlays and the menu
  backdrop are cached, and characters only repaint when their colour
  changes.

In a 1000×120-tile room (11,800 tiles) with 60 enemies, a frame takes about
2.5 ms to update and 3 ms to draw at full HD when run headless. A 250×60 room was
about 29 ms before these changes. The cost still grows with the number of
*enemies*, because every enemy's AI runs every frame (about 8 ms for 240
enemies). Putting far-away enemies to sleep would be the next step if rooms
get very crowded.

## Screen and layout

* **Resolution.** The game draws at **1920×1080**. The window can be
  resized, and **F11** switches to fullscreen. The picture is scaled to fit
  the window, so the layout never changes, and it also works on screens
  smaller than 1080p.
* **UI scaling.** The HUD, menus and text were designed for 800×600. Every
  measurement goes through `ui()` in `config.py`, which scales it by
  1080 / 600 = 1.8, so everything keeps its proportions and alignment.
* **World zoom.** The world is drawn at **1.75×** (`WORLD_ZOOM`), so 32 px
  tiles appear 56 px on screen. That's the largest zoom at which a full
  25×16-tile room fits below the HUD. Because 32 × 1.75 is a whole number,
  tile edges stay crisp. Physics is unaffected; only drawing uses the zoom,
  through the camera.
* **The HUD** has three columns: health and resources, then room, gear and
  inventory, then the "[E] ..." prompt. The prompt has the top-right corner
  to itself, and long text is shortened with "...", so nothing can overlap.
  A test checks this with the longest text it can produce.
* **Long lists scroll.** This covers every menu, including fast travel with
  many rooms and the crafting menus. The crafting menu's cost column is
  placed after the longest recipe name at that station, so it doesn't move
  while you scroll. The full inventory is shown on the left of the pause
  menu.
* **Cached menu background.** While a menu is open the world is frozen, so
  the dimmed world behind the menu is drawn once and reused, and redrawn
  only when something behind it changes.

## Project structure

```
platform_fighter_basic.py   Original entry point; a thin launcher that re-exports the main names
levels.txt                  The world: rooms, doors, tiers, rewards, grids
enemies.json                Enemy roster, attacks, drops and AI behaviors
player.json                 Player stats, resource pools, abilities, effects, starting equipment
items.json                  Weapons (moves) and accessories
crafting.json               Crafting stations and recipes
keybinds.ini                Key bindings (plain text, shared by all saves, editable by hand)
platform_fighter/
  config.py                 Screen, physics, colours, states, default rewards, file paths
  levels.py                 Level file format: parsing, validation, two-way door links
  world.py                  Progress through the world: cleared/visited rooms, clear rewards (pure Python)
  room.py                   A live room: tiles, Door sprites, enemy spawning, summon placement
  level_check.py            Authoring tool: can every door and room actually be reached?
  ai.py                     AI state machine: conditions, movements, Brain, validation
  enemy_config.py           Loads enemies.json: extends/behaviors, validation, EnemySpec/EnemyRegistry
  enemies.py                The single, data-driven Enemy class
  inventory.py              The player's resource inventory
  loot.py                   Drop tables
  attack_data.py            Enemy attack format + validation
  attacks.py                Attack hitboxes / projectiles and the Hit they deliver
  entities.py               Tile and Entity (physics, collisions, hits, knockback, healing)
  config_tools.py           Shared JSON helpers (extends, comments, errors)
  stats.py                  Stats and Modifiers (equipment changes stats by source)
  pools.py                  Resource pools: stamina, mana, rage...
  input.py                  Key map, PlayerInput snapshots, InputTracker (edges + buffering)
  movement.py               MovementController + abilities (jump, dash, fast_fall)
  combat_rules.py           Registries: requirements, scalers, hitbox shapes, effects
  items.py                  items.json: WeaponSpec, MoveSpec, AccessorySpec + validation
  combat.py                 CombatController: runs moves (phases, combos, charge, damage)
  equipment.py              Owned weapons, equipped weapon, accessory slots
  player_config.py          player.json loading + cross-checks with items.json
  player.py                 Player: assembles all of the above
  app.py                    App: main menu, new / load / continue, autosave on exit (the entry point)
  ui.py                     Menu widgets (main menu, pause menu, save-slot lists)
  keybinds.py               keybinds.ini: load / save / validate key bindings
  controls_ui.py            The Controls (rebinding) menu
  saves.py                  Save slots: SaveManager, capture() / apply()
  crafting.py               crafting.json: stations, recipes, requirements, grant types, craft()
  crafting_ui.py            The crafting menu
  objects.py                Room objects: Interactable base, chest, crafting station (registry)
  tilemap.py                TileMap (tile grid) and SpatialIndex (characters) for fast collision
  camera.py                 Camera: world zoom, centres small rooms, scrolls big ones
  display.py                Window creation (scaled / resizable) and fullscreen
  render.py                 Chunked, cached tile rendering; text cache
  timing.py                 Frame-rate independent helpers
  game.py                   Game: room travel, kills and rewards, respawning, HUD, main loop
tests/                      pytest suite
```

## Running the tests

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests run without a screen or sound card (PyGame's dummy SDL drivers are
set in `tests/conftest.py`). Randomness and input are passed in by the tests
(`Game(rng=..., player=...)`, `enemy.rng`, `PlayerInput`), so results are
the same every run. Most tests use small built-in enemy, player and item
configurations with round numbers (`tests/helpers.py`), so re-tuning the
shipped JSON files won't break them. Separate tests check the shipped
content itself. For example, every move of every weapon must be usable and
must connect, and the mace slam must hit harder from higher up.
`tests/test_shipped_content.py` checks that the shipped world meets its
design rules:

* 20–30 rooms, all doors two-way and working in-game;
* exactly one boss room, at the top tier;
* every door to a better room is guarded, and within a room, better doors
  are guarded more strongly;
* guards get stronger toward higher tiers, and clear rewards grow with tier;
* every room is reachable.

For a coverage report, also install `pytest-cov` and run:

```bash
python -m pytest --cov=platform_fighter --cov-report=term-missing
```

## Changes made during the refactor

These bugs in the original prototype were found while writing the tests, and
are now fixed:

* **The level file was loaded relative to the current directory.** Starting
  the game from another folder crashed with `FileNotFoundError`. `levels.txt`
  is now found relative to the project.
* **`on_ground` switched on and off every frame while standing still.** Gravity
  moved characters less than a pixel per frame, so they were touching the floor
  without overlapping it. As a result, about half of all quick jump presses were
  ignored. A 1-pixel ground check fixes this.
* **Characters could fall through floors after a long frame.** Dragging the
  window, for example, could produce a huge time step. Frame time is now capped
  at `MAX_FRAME_TIME` (1/20 s).
* **Enemies damaged each other.** An enemy's slash could kill another enemy,
  and that counted toward the player's victory. Characters now have a `team`,
  and attacks skip targets on the same team.
* **Shooter projectiles went through walls.** They now disappear when they
  hit a solid tile.
* **Loading an invalid level left the game half-built.** The level is now
  fully checked before the current one is cleared.
* **Level file parsing:** a Unicode digit such as `²` crashed the loader
  instead of giving a useful error, and a repeated level id silently replaced
  the earlier level. Both now raise a clear `ValueError`.

Smaller additions: `try_attack` returns whether an attack started, and
entities have `max_health` and `is_alive`.

## Changes in the rooms & doors update

* **Progression** works through two-way doors between 25 rooms; beating
  every enemy is no longer how you advance. There is no "victory" state any
  more. `STATE_WON` and the `Game.levels` / `load_levels` API are gone.
  Instead there are `World`, `Room`, `load_world` and `parse_world`.
* **Enemies are data-driven.** The fixed `GroundEnemy` / `FlyingEnemy` /
  `ChargerEnemy` / `ShooterEnemy` classes and their `*_ENEMY_ATTACKS` tables
  were replaced by one `Enemy` class configured from `enemies.json`. The old
  four enemies live on as the grunt, bat, charger and turret, with new AIs.
* **Resources:** enemy drops, room clear rewards and the player's `Inventory`.
* **Level file format:** the old `<id>` + grid format was replaced by the
  `room` / `door` / `reward` format described above.
* **HUD:** shows the room name, tier and status, the inventory, and a prompt
  when you stand in a doorway. Enemies show a small health bar once they are
  hurt, and the boss has a large one.


## Changes in the movement & weapons update

* **Death and healing:** dying restores the exact state from when you entered
  the room, including your health on entry. Clearing a room, or entering a
  cleared one, fully heals you.
* **Movement:** the instant start/stop movement was replaced by:
  acceleration; coyote time; jump buffering; variable jump height; dash;
  fast-fall; knockback and hitstun; stat-driven air jumps.
* **Combat:** the two hard-coded attacks (`PLAYER_ATTACKS`) were replaced by
  data-driven weapons in `items.json`. These support move phases, combos,
  charging, costs in any resource pool, requirements, timed and arc-shaped
  hitboxes, projectiles, damage scaling and effects. Hits now carry
  knockback and hitstun for everyone. Enemies can define
  `knockback_resistance`, and enemy attacks may set `knockback` and
  `hitstun`.
* **New config files:** `player.json` and `items.json`.
* **Controls:** the original keys are unchanged. Dash, fast-fall/plunge and
  weapon switching were added.
* **Level checker:** it now uses jumps recorded from the real movement code,
  once per weapon, instead of a hand-written model. All 25 rooms pass with
  the new movement.
* **Bugs fixed:**
  * Two characters that already overlapped (e.g. after knockback) made the
    moving one teleport to the other's far side.
  * A player killed on the same frame as the last enemy could be saved by
    the room clear.
  * Move timings ran one frame long because of floating-point build-up.
  * Two bugs in the level checker's replay (landing back on the start tile,
    and landing exactly on a tile edge). Both were found by comparing the
    checker against the real game.


## Changes in the crafting & chests update

* **Starting loadout:** the Iron Sword plus the playtest **Kill Rod**
  (invincible while held, one-hit kills). It uses a new `invulnerable`
  stat. Every other weapon is crafted.
* **Crafting:** the Workbench is in the start room and the Master Forge in
  the Foundry. Recipes are in `crafting.json`: four weapons, the Feather
  Charm (double jump) and iron smelting at the workbench, plus the Steel
  Sword at the forge. Recipes can give weapons, accessories, resources or
  permanent stat upgrades.
* **Chests:** 8 chests with fixed contents that stay open for good.
  Objects are a new general mechanism in the level format.
* **Level fixes:** stepping platforms were added in the Bat Roost, Hidden
  Cache, Treasury and Royal Garden, so their chests can be reached. The
  level checker now verifies objects too.
* **Performance:** tile grid and character index for collision; a camera
  with scrolling; chunked tile rendering with culling; cached text and
  overlays; the room-size limit raised from one screen to 1000×1000 tiles.
* **Bugs fixed:**
  * Any lowercase letter was counted as an enemy symbol, so objects would
    have counted as enemies.
  * Aimed projectiles had a fixed 520 px range (now `aim_range`).
  * A recipe error message said "accessorie".
  * Rooms larger than the screen would have been drawn off-screen.
  * Some avoidable per-frame allocations and repaints were removed.


## Changes in the menus, saves & endgame update

* **Main menu, pause menu, saves:** there are 3 save slots, plus Continue,
  New game and Load. The game autosaves when you quit, close the window or
  go back to the main menu. The pause menu shows your victory progress and
  your full inventory.
* **Crafting:** recipes are about five times more expensive. Longer chains
  run through five crafted materials. Recipes can require items you already
  own. The Master Forge gained three expensive extras, and a new Ascension
  Altar ascends weapons. Long recipe lists scroll.
* **Endgame:** ascended versions of the five main weapons; the Sanctum of
  Ascension and the Abyssal Throne (tier 6) with The Hollow Emperor; and a
  victory condition with its own screen.
* **Bugs fixed:**
  * `extends` merged objects even when their `"type"` changed, leaving
    stray parameters behind. Such objects are now replaced.
  * The HUD inventory line and the crafting cost column overflowed with
    more resources.
  * The HUD pool labels overlapped each other.
  * The recipe list could grow taller than the screen.
  * A save that already met every victory condition would never show the
    victory screen.


## Changes in the controls & fast travel update

* **Key rebinding:** a Controls menu (main menu and pause menu) backed by a
  hand-editable `keybinds.ini`. On-screen hints follow your bindings.
* **Fast travel:** the craftable Wayfinder's Compass plus a travel menu
  (M or the pause menu), limited to cleared rooms along cleared routes.
  This adds the new `unlock` recipe output.
* **Delete save:** in the main menu, with confirmation.
* **Bugs fixed:**
  * On-screen key hints ("[E]", "[Tab]", "Press Space", "W/S select")
    were fixed text and would have been wrong after rebinding.
  * Messages kept expiring while the game was paused.
  * Loading key bindings before the game started could give wrong key
    codes.
  * Tests for the app would have written to the real `keybinds.ini`; they
    now use temporary files.


## Changes in the full HD update

* **Full HD:** the game is now 1920×1080, with UI scaling, a 1.75× world
  zoom, a resizable window and F11 fullscreen.
* **HUD:** a new layout where the door prompt and the weapon/accessories
  line can no longer overlap.
* **Menus:** every menu scrolls when it's too long, so the fast-travel list
  no longer overflows. The crafting menu's cost column no longer moves
  while scrolling. The full inventory sits on the left of the pause menu.
* **Bosses** wake up when damaged, so they can't be sniped from the door
  while still asleep.
* **Coyote time** is 0.14 s (was 0.09 s).
* **Performance at full HD:** the dimmed background behind menus is cached,
  and zoomed door, chest and station images are cached.
