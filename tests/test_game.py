"""Tests for the Game: doors, rewards, respawning, drawing and the main loop."""

from __future__ import annotations

import random

import pygame
import pytest

from platform_fighter import game as game_module
from platform_fighter.config import (
    DEFAULT_CLEAR_REWARDS,
    HUD_HEIGHT,
    RESPAWN_DELAY,
    ROOM_ENTRY_GRACE,
    STATE_LOST,
    STATE_PLAYING,
    TILE_SIZE,
    WHITE,
)
from platform_fighter.game import Game
from platform_fighter.player import PlayerInput
from platform_fighter.world import World
from tests.helpers import DT, EMPTY_START, TWO_ROOMS, mini_registry, never

IDLE = PlayerInput()
USE = PlayerInput(interact=True)


@pytest.fixture
def registry():
    return mini_registry()


def make_game(registry, text=TWO_ROOMS, **kwargs) -> Game:
    game = Game(world=World.from_text(text, registry.symbols), registry=registry,
                rng=kwargs.pop("rng", random.Random(0)), **kwargs)
    return game


@pytest.fixture
def game(registry):
    return make_game(registry)


def stand_on_door(game: Game, digit: str) -> None:
    game.player.teleport(*game.room.spawn_point(game.player.rect.size, digit))


def kill_all(game: Game) -> None:
    for enemy in game.enemies:
        enemy.health = 0


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------
def test_starts_in_the_start_room(game):
    assert game.state == STATE_PLAYING
    assert game.current_room_id == 0
    assert game.entry_door is None
    assert game.player.rect.bottom == 3 * TILE_SIZE
    assert game.player.rect.centerx == TILE_SIZE + TILE_SIZE // 2
    assert [e.kind for e in game.enemies] == ["dummy"]
    assert game.world.visited == {0}
    assert game.inventory.total == 0


def test_explicit_start_room(registry):
    game = make_game(registry, start_room=1)
    assert game.current_room_id == 1
    assert game.player.rect.colliderect(game.room.doors["1"].rect), "no P: spawn at first door"


def test_default_content_loads(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # independent of the working directory
    game = Game()
    assert len(game.world.rooms) >= 20
    assert game.current_room_id == game.world.start_room


# ---------------------------------------------------------------------------
# Doors
# ---------------------------------------------------------------------------
def test_door_under_player(game):
    assert game.door_under_player() is None
    stand_on_door(game, "1")
    assert game.door_under_player() is game.room.doors["1"]


def test_pressing_interact_on_a_door_changes_room(game):
    stand_on_door(game, "2")
    game.update(DT, USE)
    assert game.current_room_id == 1
    assert game.entry_door == "2"
    assert game.player.rect.colliderect(game.room.doors["2"].rect), "arrives at the linked door"
    assert game.world.visited == {0, 1}
    assert any("Entered Next" in m[0] for m in game.messages)


def test_interact_away_from_doors_does_nothing(game):
    game.update(DT, USE)
    assert game.current_room_id == 0


def test_doors_trigger_on_press_not_hold(game):
    stand_on_door(game, "2")
    game.update(DT, USE)
    assert game.current_room_id == 1
    for _ in range(10):  # still holding E on the arrival door
        game.update(DT, USE)
    assert game.current_room_id == 1
    game.update(DT, IDLE)  # release...
    game.update(DT, USE)  # ...and press again: back through
    assert game.current_room_id == 0
    assert game.entry_door == "2"


def test_backtracking_through_the_same_door(game):
    stand_on_door(game, "1")
    game.update(DT, USE)
    assert (game.current_room_id, game.entry_door) == (1, "1")
    game.update(DT, IDLE)
    game.update(DT, USE)
    assert (game.current_room_id, game.entry_door) == (0, "1")


def test_entering_a_room_grants_brief_invulnerability(game):
    stand_on_door(game, "1")
    game.update(DT, USE)
    assert game.player.invuln_timer == pytest.approx(ROOM_ENTRY_GRACE)


def test_entering_resets_velocity_and_attacks(game):
    game.player.combat.try_start("attack")
    assert game.player.combat.busy
    game.player.vel.update(300, -200)
    game.use_door(game.room.doors["1"])
    assert game.player.vel == (0, 0)
    assert game.player.attacks == [] and not game.player.combat.busy


def test_player_keeps_health_and_inventory_between_rooms(game):
    game.player.health = 77
    game.inventory.add("scrap", 3)
    game.use_door(game.room.doors["1"])
    assert game.player.health == 77
    assert game.inventory.count("scrap") == 3


def test_game_clock_never_goes_backwards(game):
    # Regression: the clock used to reset on room entry; cooldowns are
    # timestamps on it, so everything used before froze for that long.
    for _ in range(600):
        game.update(DT, IDLE)
    before = game.elapsed_time
    game.use_door(game.room.doors["1"])
    game.update(DT, IDLE)
    assert game.elapsed_time > before
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(attack=True))
    assert game.player.combat.busy, "can attack right away in the new room"


# ---------------------------------------------------------------------------
# Kills, drops and clearing rooms
# ---------------------------------------------------------------------------
def test_killing_an_enemy_gives_its_drops(game):
    kill_all(game)
    game.update(DT, IDLE)
    assert len(game.enemies) == 0
    assert game.inventory.count("scrap") >= 2  # dummy drops 2 scrap
    assert any("Dummy: +2 scrap" in m[0] for m in game.messages)


def test_clearing_a_room_pays_the_reward_once(game):
    kill_all(game)
    game.update(DT, IDLE)
    expected = {"scrap": 2 + DEFAULT_CLEAR_REWARDS[1]["scrap"]}
    assert game.inventory.as_dict() == expected
    assert game.world.is_cleared(0)
    assert any(m[0].startswith("Room cleared") for m in game.messages)
    game.update(DT, IDLE)
    assert game.inventory.as_dict() == expected


def test_custom_room_reward(game):
    game.use_door(game.room.doors["1"])
    kill_all(game)
    game.update(DT, IDLE)
    assert game.inventory.as_dict() == {"iron": 1, "gold": 7}


def test_cleared_rooms_stay_empty_when_returning(game):
    kill_all(game)
    game.update(DT, IDLE)
    game.use_door(game.room.doors["1"])
    game.use_door(game.room.doors["1"])
    assert game.current_room_id == 0
    assert len(game.enemies) == 0
    before = game.inventory.as_dict()
    game.update(DT, IDLE)
    assert game.inventory.as_dict() == before, "no second reward"


def test_uncleared_rooms_respawn_their_enemies(game):
    game.use_door(game.room.doors["1"])
    chaser = next(iter(game.enemies))
    chaser.health = 1
    game.use_door(game.room.doors["1"])  # leave...
    game.use_door(game.room.doors["1"])  # ...and come back
    (fresh,) = game.enemies
    assert fresh is not chaser
    assert fresh.health == fresh.max_health


def test_partial_kills_still_pay_drops_but_do_not_clear(registry):
    text = TWO_ROOMS.replace("#P.2...D1#", "#PD2...D1#")
    game = make_game(registry, text)
    first = next(iter(game.enemies))
    first.health = 0
    game.update(DT, IDLE)
    assert game.inventory.count("scrap") == 2
    assert not game.world.is_cleared(0)


def test_rooms_without_enemies_count_as_cleared_without_reward(registry):
    game = make_game(registry, EMPTY_START)
    assert game.world.is_cleared(0)
    assert game.inventory.total == 0
    game.update(DT, IDLE)
    assert game.inventory.total == 0


def test_drops_are_rolled_with_the_game_rng(registry):
    registry = mini_registry(dummy={"symbol": "D", "health": 1, "ai": "stand",
                                    "drops": [{"resource": "gem", "chance": 0.5}]})
    hits = 0
    for seed in range(40):
        game = make_game(registry, rng=random.Random(seed))
        kill_all(game)
        game.update(DT, IDLE)
        hits += game.inventory.count("gem")
    assert 5 < hits < 35


# ---------------------------------------------------------------------------
# Summons
# ---------------------------------------------------------------------------
BOSS_ROOM = """\
room 0
############
#..........#
#..........#
#..........#
#..........#
#P.......M.#
############
"""


def test_summons_appear_and_drop_nothing(registry):
    game = make_game(registry, BOSS_ROOM)
    for _ in range(30):
        game.update(DT, IDLE)
    minions = [e for e in game.enemies if e.summoned]
    assert len(minions) == 2, "capped by 'max'"
    for minion in minions:
        minion.health = 0
    game.update(DT, IDLE)
    assert game.inventory.total == 0


def test_minions_vanish_when_their_summoner_dies(registry):
    game = make_game(registry, BOSS_ROOM)
    for _ in range(30):
        game.update(DT, IDLE)
    boss = next(e for e in game.enemies if not e.summoned)
    boss.health = 0
    game.update(DT, IDLE)
    assert len(game.enemies) == 0
    assert game.world.is_cleared(0)
    assert game.inventory.count("crystal") == 3 + 0, "boss drop only"


# ---------------------------------------------------------------------------
# Death and respawning
# ---------------------------------------------------------------------------
def die(game: Game) -> None:
    game.player.health = 0
    game.update(DT, IDLE)
    assert game.state == STATE_LOST
    game.update(RESPAWN_DELAY + 0.1, IDLE)
    assert game.state == STATE_PLAYING


def test_death_shows_banner_then_respawns_at_entry_door(game):
    game.use_door(game.room.doors["1"])
    game.player.health = 0
    game.update(DT, IDLE)
    assert game.state == STATE_LOST
    assert game.banner_for_state() == ("YOU DIED", WHITE)
    game.update(RESPAWN_DELAY / 2, IDLE)
    assert game.state == STATE_LOST
    game.update(RESPAWN_DELAY, IDLE)
    assert game.state == STATE_PLAYING
    assert game.current_room_id == 1
    assert game.player.rect.colliderect(game.room.doors["1"].rect)


def test_death_restores_health_from_room_entry(game):
    game.player.health = 40
    game.use_door(game.room.doors["1"])  # enter room 1 (not cleared) with 40 hp
    assert game.player.health == 40
    game.player.health = 7
    die(game)
    assert game.player.health == 40, "same health as when entering, not full"


def test_death_restores_inventory_resources_and_equipment(game):
    game.inventory.add("scrap", 4)
    game.player.pools["rage"].current = 30
    game.use_door(game.room.doors["1"])
    game.inventory.add("scrap", 50)
    game.player.pools["rage"].current = 90
    game.player.pools["stamina"].current = 1
    game.player.equipment.cycle_weapon()
    die(game)
    assert game.inventory.as_dict() == {"scrap": 4}
    assert game.player.pools["rage"].current == 30
    assert game.player.pools["stamina"].current == game.player.pools["stamina"].maximum
    assert game.player.weapon.id == "sword"


def test_death_resets_the_room_and_its_enemies(game):
    enemy = next(iter(game.enemies))
    enemy.health = 5
    die(game)
    (fresh,) = game.enemies
    assert fresh.health == fresh.max_health
    assert game.player.rect.bottom == 3 * TILE_SIZE, "back at the start"


def test_death_undoes_progress_made_in_the_room(registry):
    text = TWO_ROOMS.replace("#P.2...D1#", "#PD2...D1#")  # two dummies in room 0
    game = make_game(registry, text)
    first, second = list(game.enemies)
    first.health = 0
    game.update(DT, IDLE)
    assert game.inventory.count("scrap") == 2
    die(game)
    assert game.inventory.count("scrap") == 0, "drops from this visit are lost"
    assert len(game.enemies) == 2


def test_dying_on_the_clearing_frame_does_not_heal_or_clear(game):
    # Regression: the room-clear heal must not rescue a player killed on the
    # same frame as the last enemy.
    kill_all(game)
    game.player.health = 0
    game.update(DT, IDLE)
    assert game.state == STATE_LOST
    assert not game.world.is_cleared(0)
    assert game.inventory.total == 0


# ---------------------------------------------------------------------------
# Healing
# ---------------------------------------------------------------------------
def test_clearing_a_room_fully_heals(game):
    game.player.health = 12
    kill_all(game)
    game.update(DT, IDLE)
    assert game.player.health == game.player.max_health
    assert any("Fully healed" in m[0] for m in game.messages)


def test_entering_a_cleared_room_fully_heals(game):
    kill_all(game)
    game.update(DT, IDLE)
    game.use_door(game.room.doors["1"])
    game.player.health = 20
    game.use_door(game.room.doors["1"])  # back into cleared room 0
    assert game.player.health == game.player.max_health


def test_entering_an_uncleared_room_does_not_heal(game):
    game.player.health = 20
    game.use_door(game.room.doors["1"])
    assert game.player.health == 20


def test_rooms_without_enemies_heal_on_entry(registry):
    game = make_game(registry, EMPTY_START)
    game.player.health = 10
    game.use_door(game.room.doors["1"])
    assert game.player.health == 10, "room 1 has a dummy"
    game.use_door(game.room.doors["1"])
    assert game.player.health == game.player.max_health, "the hub has no enemies"


def test_death_after_entering_a_cleared_room_restores_full_health(game):
    kill_all(game)
    game.update(DT, IDLE)
    game.use_door(game.room.doors["1"])
    game.player.health = 20
    game.use_door(game.room.doors["1"])
    game.player.health = 1
    die(game)
    assert game.player.health == game.player.max_health


def test_player_can_be_injected(registry):
    from tests.helpers import make_player

    player = make_player()
    game = make_game(registry, player=player)
    assert game.player is player
    assert game.player.weapon.id == "blade"


def test_world_is_frozen_while_dead(game):
    game.player.health = 0
    game.update(DT, IDLE)
    t = game.elapsed_time
    game.update(0.1, PlayerInput(right=True))
    assert game.elapsed_time == t


def test_update_reads_keyboard_when_no_controls_given(game, monkeypatch):
    calls = []
    monkeypatch.setattr(PlayerInput, "from_keyboard", staticmethod(lambda: calls.append(1) or IDLE))
    game.update(DT)
    assert calls


def test_enemies_can_hurt_the_player(registry):
    game = make_game(registry, TWO_ROOMS)
    game.use_door(game.room.doors["1"])
    game.player.invuln_timer = 0
    for enemy in game.enemies:
        enemy.rng = never
    for _ in range(180):
        game.update(DT, IDLE)
    assert game.player.health < game.player.max_health


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
def test_messages_expire_and_are_capped(game):
    for i in range(8):
        game.add_message(f"m{i}")
    assert [m[0] for m in game.messages] == ["m3", "m4", "m5", "m6", "m7"]
    game.update(10.0, IDLE)
    assert game.messages == []


# ---------------------------------------------------------------------------
# Events and drawing
# ---------------------------------------------------------------------------
def test_f1_toggles_hitboxes(game):
    event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F1)
    before = game.show_hitboxes
    game.handle_event(event)
    assert game.show_hitboxes is not before


def test_quit_event(game):
    game.handle_event(pygame.event.Event(pygame.QUIT))
    assert not game.running


def test_room_is_centred_below_the_hud(game):
    from platform_fighter.config import WORLD_ZOOM

    ox, oy = game.room_offset
    view = game.camera.view
    assert ox == view.x + round((view.width - game.room.width * WORLD_ZOOM) / 2)
    assert oy == view.y + round((view.height - game.room.height * WORLD_ZOOM) / 2)
    assert oy >= HUD_HEIGHT


@pytest.mark.parametrize("state", [STATE_PLAYING, STATE_LOST])
def test_draw_all_states(game, state):
    game.state = state
    game.show_hitboxes = True
    next(iter(game.enemies)).health -= 1  # show an enemy health bar
    game.add_message("hello")
    stand_on_door(game, "1")  # show the door prompt (teleporting clears attacks...)
    game.player.combat.try_start("attack")  # ...so attack afterwards to draw a hitbox
    game.player.combat.update(0.2, game.elapsed_time, None)
    assert game.player.attacks
    game.draw()
    tile = max(game.tiles, key=lambda t: (t.rect.bottom, t.rect.right))
    assert game.screen.get_at(game.camera.to_screen(tile.rect).center)[:3] == tile.image.get_at((0, 0))[:3]


def test_draw_with_boss_and_cleared_neighbour(registry):
    game = make_game(registry, BOSS_ROOM)
    game.draw()
    game2 = make_game(registry)
    game2.world.cleared.add(1)
    game2.draw()


def test_banner_only_when_dead(game):
    assert game.banner_for_state() is None


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------
def test_run_exits_on_quit_and_shuts_pygame_down(game, monkeypatch):
    frames = []
    monkeypatch.setattr(game, "update", lambda dt: frames.append(dt))
    pygame.event.post(pygame.event.Event(pygame.QUIT))
    game.run()
    assert frames == []
    assert not pygame.get_init()


def test_run_clamps_long_frames(game, monkeypatch):
    frames = []

    class SlowClock:
        def tick(self, _fps):
            return 5_000

    def fake_update(dt):
        frames.append(dt)
        game.running = False

    game.clock = SlowClock()
    monkeypatch.setattr(game, "update", fake_update)
    monkeypatch.setattr(game, "draw", lambda: None)
    game.run()
    assert frames == [pytest.approx(game_module.clamp_frame_time(5.0))]


def test_run_quits_pygame_even_on_error(game, monkeypatch):
    monkeypatch.setattr(game, "update", lambda dt: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        game.run()
    assert not pygame.get_init()


def test_main_starts_the_app_with_its_main_menu(monkeypatch):
    from platform_fighter import app as app_module

    ran = []
    monkeypatch.setattr(app_module.App, "run", lambda self: ran.append(self))
    game_module.main()
    assert len(ran) == 1
    assert ran[0].game is None, "starts at the main menu, not in a game"


def test_hud_lists_accessories_and_swings_are_visible_without_f1(registry):
    from tests.helpers import make_player

    game = make_game(registry, player=make_player())
    game.player.equipment.equip_accessory("wings")
    game.show_hitboxes = False
    game.player.combat.try_start("attack")
    game.player.combat.update(0.15, game.elapsed_time, None)
    (attack,) = game.player.attacks
    game.draw()
    center = game.camera.to_screen(attack.get_rect()).center
    assert game.screen.get_at(center)[:3] != (30, 30, 30), "translucent swing drawn over the background"


# ---------------------------------------------------------------------------
# Big rooms: camera and culling
# ---------------------------------------------------------------------------
def big_room(cols=200, rows=40) -> str:
    grid = [["." for _ in range(cols)] for _ in range(rows)]
    for c in range(cols):
        grid[0][c] = grid[rows - 1][c] = "#"
    for r in range(rows):
        grid[r][0] = grid[r][cols - 1] = "#"
    grid[rows - 2][2] = "P"
    grid[rows - 2][cols - 5] = "D"
    return "room 0\n" + "\n".join("".join(r) for r in grid) + "\n"


def test_big_rooms_scroll_with_the_player(registry):
    game = make_game(registry, big_room())
    game.player.teleport(3000, 1200)
    game.draw()
    rect = game.camera.to_screen(game.player.rect)
    assert game.camera.view.contains(rect), "the player is always on screen"
    assert game.room_offset[0] < -2000


def test_big_rooms_only_render_what_is_visible(registry):
    game = make_game(registry, big_room(400, 60))
    for x in (100, 4000, 9000):
        game.player.teleport(x, 1800)
        game.draw()
    assert game.tile_layer.renders <= 3 * 6, "a handful of chunks, not the whole room"
    assert game.tile_layer.cached_chunks <= 64


def test_physics_gets_a_spatial_tile_map(registry, monkeypatch):
    game = make_game(registry)
    seen = []
    original = game.player.update

    def spy(tiles, *args, **kwargs):
        seen.append((tiles, args[1]))
        return original(tiles, *args, **kwargs)

    monkeypatch.setattr(game.player, "update", spy)
    game.update(DT, IDLE)
    tiles, entities = seen[0]
    assert tiles is game.room.tile_map
    assert hasattr(entities, "near")


def test_big_room_performance_budget(registry):
    """A generous budget: a 400x60 room must update + draw far faster than
    real time (this used to take ~30 ms per frame in a smaller room)."""
    import time

    game = make_game(registry, big_room(400, 60))
    start = time.perf_counter()
    for _ in range(60):
        game.update(DT, PlayerInput(right=True))
        game.draw()
    assert time.perf_counter() - start < 1.0


# ---------------------------------------------------------------------------
# Pause menu
# ---------------------------------------------------------------------------
def test_escape_pauses_and_freezes_the_world(game):
    game.update(DT, PlayerInput(cancel=True))
    assert game.state == "paused"
    t = game.elapsed_time
    enemy = next(iter(game.enemies))
    pos = enemy.rect.topleft
    for _ in range(10):
        game.update(DT, PlayerInput(right=True))
    assert game.elapsed_time == t and enemy.rect.topleft == pos
    game.draw()


def test_pause_menu_resume_and_escape(game):
    game.open_pause()
    game.update(DT, PlayerInput(attack=True))  # Resume
    assert game.state == "playing"
    game.open_pause()
    game.update(DT, PlayerInput(cancel=True))
    assert game.state == "playing"


def test_pause_menu_without_a_slot_cannot_save(game):
    game.open_pause()
    items = game.pause_menus.top.items
    assert items[1].label == "Save game (no slot)" and not items[1].enabled
    assert "Rooms" in game.pause_menus.top.subtitle


def test_pause_menu_save(tmp_path, registry):
    from platform_fighter.saves import SaveManager

    saves = SaveManager(tmp_path)
    game = make_game(registry, slot=2, saves=saves)
    game.open_pause()
    game.update(DT, PlayerInput(down=True))
    game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(attack=True))
    assert game.state == "playing" and saves.info(2).usable
    assert "Saved to slot 2" in game.messages[-1][0]


def select(game, label):
    """Move the pause menu's cursor to the item called ``label``."""
    for _ in range(len(game.pause_menus.top.items) + 1):
        if game.pause_menus.top.current.label == label:
            return
        game.update(DT, PlayerInput(down=True))
        game.update(DT, PlayerInput())
    raise AssertionError(f"no enabled item {label!r}")


def test_pause_menu_requests(game):
    game.open_pause()
    labels = [item.label for item in game.pause_menus.top.items if item.enabled]
    assert labels == ["Resume", "Load game", "Controls", "Main menu", "Quit"], "save/travel disabled here"
    select(game, "Main menu")
    game.update(DT, PlayerInput(attack=True))
    assert game.request == "main_menu"
    game.request = None
    game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(down=True))
    game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(attack=True))
    assert game.request == "quit"


def test_cannot_pause_while_crafting_or_dead(game):
    game.player.health = 0
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(cancel=True))
    assert game.state == "lost"


def test_game_run_autosaves_when_leaving(tmp_path, registry, monkeypatch):
    from platform_fighter.saves import SaveManager

    saves = SaveManager(tmp_path)
    game = make_game(registry, slot=1, saves=saves)
    game.inventory.add("scrap", 3)
    monkeypatch.setattr(game, "draw", lambda: None)
    original = game.update

    def update(dt, controls=None):
        original(dt, IDLE)
        game.request = "main_menu"

    monkeypatch.setattr(game, "update", update)
    game.run()
    assert saves.read(1)["player"]["inventory"] == {"scrap": 3}


# ---------------------------------------------------------------------------
# Victory
# ---------------------------------------------------------------------------
def test_progress_counts(registry):
    from tests.helpers import object_game

    game = object_game()
    assert game.progress() == {"rooms": (1, 2), "chests": (0, 1), "weapons": (0, 1)}
    assert game.progress_text() == "Rooms 1/2   Chests 0/1   Weapons 0/1"


def test_victory_needs_everything(registry):
    from tests.helpers import object_game

    game = object_game()
    game.world.cleared = set(game.world.rooms)
    game.world.opened = game.chest_keys()
    assert not game.check_victory(), "the wand isn't crafted yet"
    game.player.equipment.give_weapon("wand")
    assert game.check_victory()
    assert game.won and game.state == "won"
    game.draw()
    game.update(DT, PlayerInput(attack=True))
    assert game.state == "playing"
    assert not game.check_victory(), "only once"


def test_victory_by_opening_the_last_chest(registry):
    from tests.helpers import object_game

    game = object_game()
    game.world.cleared = set(game.world.rooms)
    game.player.equipment.give_weapon("wand")
    chest = game.room.objects["c"]
    game.player.teleport(chest.rect.x + 2, chest.rect.y + 4)
    game.update(DT, IDLE)
    game.update(DT, USE)
    assert game.won and game.state == "won"


def test_victory_by_crafting_the_last_weapon(registry):
    from tests.helpers import object_game

    game = object_game()
    game.world.cleared = set(game.world.rooms)
    game.world.opened = game.chest_keys()
    game.inventory.add("scrap", 5)
    bench = game.room.objects["w"]
    game.player.teleport(bench.rect.x + 2, bench.rect.y + 4)
    game.update(DT, IDLE)
    game.update(DT, USE)
    game.update(DT, IDLE)
    game.update(DT, PlayerInput(attack=True))  # wand
    assert game.won and game.state == "won" and game.menu is None


def test_loading_a_finished_save_shows_victory(registry):
    from platform_fighter.saves import capture
    from tests.helpers import object_game

    game = object_game()
    game.world.cleared = set(game.world.rooms)
    game.world.opened = game.chest_keys()
    game.player.equipment.give_weapon("wand")
    data = capture(game)  # saved before the check ran
    fresh = object_game()
    fresh.load_save(data)
    assert fresh.won and fresh.state == "won"


def test_pause_save_failure_is_reported(tmp_path, registry, monkeypatch):
    from platform_fighter.saves import SaveManager

    saves = SaveManager(tmp_path)
    game = make_game(registry, slot=1, saves=saves)
    monkeypatch.setattr(saves, "write", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    game.open_pause()
    game.update(DT, PlayerInput(down=True))
    game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(attack=True))
    assert "Saving failed" in game.messages[-1][0] and game.state == "playing"


# ---------------------------------------------------------------------------
# Hints follow the key bindings; messages wait while paused
# ---------------------------------------------------------------------------
def test_hints_show_the_bound_keys(registry):
    import pygame as pg

    from platform_fighter.keybinds import Keybinds, default_keymap
    from tests.helpers import object_game

    keybinds = Keybinds(default_keymap())
    keybinds.bind("interact", [pg.K_f])
    keybinds.bind("switch_weapon", [pg.K_r])
    game = object_game(keybinds=keybinds)
    chest = game.room.objects["c"]
    assert chest.prompt(game) == "[F] Open chest"
    assert game.room.objects["w"].prompt(game) == "[F] Craft at the Bench"
    game.open_crafting("bench")
    assert game.menu.hint.startswith("W/S select   Space craft   F/Esc close")
    game.close_crafting()
    game.draw()


def test_messages_wait_while_paused(game):
    game.add_message("hello")
    game.open_pause()
    game.update(10.0, IDLE)
    assert game.messages, "not expired during the pause"
    game.close_pause()
    game.update(10.0, IDLE)
    assert not game.messages


def test_rebinding_from_the_pause_menu(game):
    import pygame as pg

    from platform_fighter.controls_ui import ControlsMenu

    game.open_pause()
    select(game, "Controls")
    game.update(DT, PlayerInput(attack=True))
    menu = game.pause_menus.top
    assert isinstance(menu, ControlsMenu) and menu.keybinds is game.keybinds
    while not menu.current.label.startswith("Dash"):
        game.update(DT, PlayerInput(down=True))
        game.update(DT, PlayerInput())
    game.update(DT, PlayerInput(attack=True))
    game.handle_event(pg.event.Event(pg.KEYDOWN, key=pg.K_v))
    assert game.keybinds.keys("dash") == (pg.K_v,)
    game.draw()


def test_hud_and_pause_show_a_full_inventory(game):
    for name in ("scrap", "iron", "crystal", "essence", "iron_ingot", "reinforced_haft",
                 "arcane_dust", "steel_bar", "enchanted_core", "crown_shard"):
        game.inventory.add(name, 99)
    assert [n for n, _ in game._ordered_inventory()][:4] == ["scrap", "iron", "crystal", "essence"]
    game.draw()  # HUD: "+N more (Esc)"
    game.open_pause()
    game.draw()  # pause: the full inventory panel
