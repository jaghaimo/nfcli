from __future__ import annotations

import json
import logging
import math
import re
from collections import Counter

import arrow
from rich.console import Console
from rich.text import Text

from nfcli.printers import CraftPrinter, FleetPrinter, MissilePrinter, Printable, ShipPrinter, print_any, write_any


class Lobby:
    """Plain object for lobby."""

    def __init__(self, in_progress: int, has_password: int) -> None:
        self.in_progress = in_progress == 1
        self.has_password = has_password == 1


class Lobbies:
    """Parses and provides additional lobby operations."""

    def __init__(self, timestamp: float, lobby_data: str | None) -> None:
        self.timestamp = timestamp
        self.lobbies: list[Lobby] | None = None
        if lobby_data is not None:
            self.author, self.lobbies = self._parse_data(lobby_data)

    @property
    def total_lobbies(self) -> int:
        if self.lobbies is None:
            return 0
        return len(self.lobbies)

    @classmethod
    def _parse_data(cls, lobby_data: str) -> tuple[int, list[Lobby]]:
        data = json.loads(lobby_data)
        user = int(data["u"])
        lobbies = data["l"]
        lobby_list = [(Lobby(lobby["i"], lobby["h"])) for lobby in lobbies]
        return user, lobby_list

    def __str__(self) -> str:
        if not self.is_valid:
            return (
                "I don't have any recent lobby data at hand :four::zero::four: :scream_cat:!\n"
                "Could you help by running a data gathering mod while you play, or a standalone app otherwise?\n"
                "Mod: <https://steamcommunity.com/sharedfiles/filedetails/?id=2849396705>\n"
                "App: <https://github.com/jaghaimo/nfcli/releases/download/lw/LobbyWatcher.zip>"
            )
        if self.total_lobbies == 0:
            return f"As of {self.time} there were no lobbies present in the game."
        lobby_or_lobbies = (
            "there was one lobby" if self.total_lobbies == 1 else f"there were {self.total_lobbies} lobbies"
        )
        open_lobbies = len(self.open)
        open_private = len(self.with_password(self.open))
        open_public = open_lobbies - open_private
        in_progress = len(self.in_progress)
        in_progress_private = len(self.with_password(self.in_progress))
        in_progress_public = in_progress - in_progress_private
        return (
            f"As of {self.time} {lobby_or_lobbies} present in the game.\n"
            "```yaml\n"
            f"Open Lobbies : {open_lobbies} [{open_public} public and {open_private} private]\n"
            f" In Progress : {in_progress} [{in_progress_public} public and {in_progress_private} private]\n"
            "```"
        )

    @property
    def is_valid(self) -> bool:
        if self.lobbies is None:
            return False

        timedelta = arrow.now() - arrow.get(self.timestamp)
        return timedelta.seconds < 1800

    @property
    def time(self) -> str:
        return arrow.get(self.timestamp).humanize()

    @property
    def open(self) -> list[Lobby]:
        if self.lobbies is None:
            return []
        return [lobby for lobby in self.lobbies if not lobby.in_progress]

    @property
    def in_progress(self) -> list[Lobby]:
        if self.lobbies is None:
            return []
        return [lobby for lobby in self.lobbies if lobby.in_progress]

    def with_password(self, lobbies: list[Lobby] | None = None) -> list[Lobby]:
        if lobbies is None:
            lobbies = self.lobbies
        if lobbies is None:
            return []
        return [lobby for lobby in lobbies if lobby.has_password]


class Named:
    """Adds a cleaned, un-namespaced name."""

    def __init__(self, name: str) -> None:
        self._name = str(name)

    @property
    def name(self) -> str:
        return self.get_name(self._name)

    @classmethod
    def get_name(cls, name: str) -> str:
        suffix = name.split("/")[-1]
        cleaned = suffix.split("_")[-1]
        return cleaned[0].upper() + cleaned[1:]


class Content(Named):
    """Models content of a socket (ammo in magazine / launcher or a craft type)."""

    def __init__(self, name: str, quantity: int) -> None:
        super().__init__(name)
        self.quantity = quantity


class Socket(Named):
    """Models simplified socket info from a fleet/ship file."""

    def __init__(self, key: str, name: str, contents: list[Content], tag: str | None) -> None:
        super().__init__(name)
        self.key = key
        self.contents = contents
        self.tag = tag


class Component:
    """Models full component info (socket + db data)."""

    def __init__(self, socket: Socket, number: int, size: str) -> None:
        self.socket = socket
        self.slot_number = number
        self.slot_size = size
        try:
            self.slot_weight = math.prod([int(x) for x in size.split("x")])
        except ValueError:
            self.slot_weight = 1

    @property
    def name(self) -> str:
        return self.socket.name

    @property
    def contents(self) -> list[Content]:
        return self.socket.contents


class Missile(Named, Printable):
    """Models content of a missile template."""

    def __init__(
        self,
        designation: str,
        nickname: str,
        description: str,
        long_description: str,
        cost: int,
        body_key: str,
        reject_unvalidated: bool = False,
    ) -> None:
        super().__init__(body_key)
        self.designation = designation
        self.nickname = nickname
        self.full_name = f"{designation} {nickname}"
        self.description = description
        self.cost = cost
        self.reject_unvalidated = reject_unvalidated

        full_stats = [stats.replace("\n\t", " ") for stats in long_description.split("\n\n")]
        avionics_end = 3 if len(full_stats) > 5 else 2

        self.long_description = full_stats[0]
        self.avionics = "\n".join(full_stats[1:avionics_end])
        self.flight_characteristics = "\n".join(full_stats[avionics_end:-2])
        self.damage = full_stats[-2]
        self.additional_stats = full_stats[-1]

    @property
    def size(self) -> str:
        return re.search("[1-9]+", self.name).group()  # type: ignore

    @property
    def title(self) -> str:
        return f"{self.full_name} is a size {self.size} missile that costs {self.cost} points"

    @property
    def text(self) -> str:
        return Text.from_markup(self.title).plain + "."

    @property
    def is_valid(self) -> bool:
        return True

    def print(self, console: Console, with_title: bool, mods: list[str]) -> None:
        print_any(MissilePrinter(console), self, mods, with_title)

    def write(self, filename: str) -> None:
        title = Text.from_markup(self.title).plain
        write_any(self, 3, title, filename)


class Craft(Named, Printable):
    """Models content of a craft template."""

    def __init__(
        self, designation: str | None, nickname: str, long_description: str, cost: int, frame_key: str
    ) -> None:
        super().__init__(frame_key)
        self.designation = designation
        self.nickname = nickname
        self.full_name = f"{designation or ''} {nickname}".strip()
        self.cost = cost
        self.frame_class = next(
            (
                line.partition(":")[2].strip()
                for line in long_description.splitlines()
                if line.partition(":")[0].strip() == "Frame Model"
            ),
            None,
        )

        full_stats = [stats.replace("\n\t", " ") for stats in long_description.split("\n\n")]
        avionics_start = 1 if len(full_stats) < 7 else 2

        self.general = full_stats[0]
        self.avionics = "\n".join(full_stats[avionics_start:4])

        components_start = next(
            (index for index, stats in enumerate(full_stats) if stats.startswith("Components:")),
            None,
        )
        if components_start is None:
            loadouts_start = next(
                (index for index, stats in enumerate(full_stats) if stats.startswith("Loadouts:")),
                len(full_stats),
            )
            self.loadouts = "\n\n".join(full_stats[loadouts_start:])
        else:
            component_lines = [
                line.partition(":")[2].strip()
                for line in full_stats[components_start].splitlines()[1:]
                if line.strip()
            ]
            component_summary = "Components: " + ", ".join(component_lines)
            following_sections = "\n\n".join(full_stats[components_start + 1 :])
            self.loadouts = component_summary
            if following_sections:
                self.loadouts += "\n" + following_sections

        self.additional_info = "\n".join(full_stats[avionics_start + 3 :])

    @property
    def title(self) -> str:
        return f"{self.full_name} is a craft that costs {self.cost} points"

    @property
    def text(self) -> str:
        return Text.from_markup(self.title).plain + "."

    def print(self, console: Console, with_title: bool, mods: list[str]) -> None:
        print_any(CraftPrinter(console), self, mods, with_title)

    def write(self, filename: str) -> None:
        title = Text.from_markup(self.title).plain
        write_any(self, 3, title, filename)


class Ship(Named, Printable):
    def __init__(self, name: str, cost: int, number: int, symbol_option: int, hull: str, data: dict) -> None:
        super().__init__(name)
        self.cost = cost
        self.number = number
        self.symbol_option = symbol_option
        self._hull = hull
        self.sockets: dict[str, Socket] = {}
        self._data = data

    def add_socket(self, socket: Socket) -> None:
        self.sockets[socket.key] = socket

    @property
    def name(self):
        return self._name

    @property
    def hull(self) -> str:
        name = self._data.get("name", None)
        if name is None:
            return self.get_name(self._hull)
        return name

    @property
    def tags(self) -> str:
        if not self.is_valid:
            return ""

        tag_counter = Counter()
        for component in list(self.mountings):
            tag_counter.update({component.socket.tag: component.slot_weight})
        logging.debug(tag_counter)
        return " ".join([key for key, _ in tag_counter.most_common() if key is not None])

    @property
    def title(self) -> str:
        a_or_an = "an" if self.hull[1] == "A" else "a"
        return f"'{self.name}' is {a_or_an} {self.hull} that costs {self.cost} points"

    @property
    def text(self) -> str:
        return Text.from_markup(self.title).plain + "."

    @property
    def is_valid(self) -> bool:
        return bool(self._data)

    @property
    def mountings(self) -> list[Component]:
        return self._get_components("mounts")

    @property
    def compartments(self) -> list[Component]:
        return self._get_components("compartments")

    @property
    def modules(self) -> list[Component]:
        return self._get_components("modules")

    @property
    def components(self) -> list[Component]:
        return [Component(socket, i + 1, "?x?x?") for i, (_, socket) in enumerate(self.sockets.items())]

    def _get_components(self, type: str) -> list[Component]:
        return [
            Component(self._get_socket(key), i + 1, size)
            for i, (key, size) in enumerate(self._data.get(type, []).items())
        ]

    def _get_socket(self, key: str) -> Socket:
        if key in self.sockets:
            return self.sockets[key]
        return Socket(key, "[grey]<EMPTY>", [], None)

    def print(self, console: Console, with_title: bool, mods: list[str]) -> None:
        print_any(ShipPrinter(console), self, mods, with_title)

    def write(self, filename: str):
        title = Text.from_markup(self.title).plain
        write_any(self, 3, title, filename)


class Fleet(Named, Printable):
    def __init__(self, name: str, points: int, faction: str) -> None:
        super().__init__(name)
        self.points = points
        self.faction = faction
        self._ships: list[Ship] = []
        self._missiles: list[Missile] = []
        self._crafts: list[Craft] = []

    @property
    def ships(self) -> list[Ship]:
        return sorted(self._ships, key=lambda ship: int(ship.cost), reverse=True)

    @property
    def missiles(self) -> list[Missile]:
        return sorted(self._missiles, key=lambda missile: missile.full_name)

    @property
    def is_valid(self) -> bool:
        return not bool(self.invalid_ships)

    @property
    def valid_ships(self) -> list[Ship]:
        return [ship for ship in self.ships if ship.is_valid]

    @property
    def invalid_ships(self) -> list[Ship]:
        return [ship for ship in self.ships if not ship.is_valid]

    @property
    def n_ships(self) -> int:
        return len(self._ships)

    @property
    def title(self) -> str:
        ship_or_ships = "ships that cost" if self.n_ships > 1 else "ship which costs"
        return f"Fleet '{self.name}' is composed of {self.n_ships} {ship_or_ships} {self.points} points"

    @property
    def text(self) -> str:
        return self.text_for_limit()

    def text_for_limit(self, max_length: int = 2000) -> str:
        full_text = self._summary(0)
        if len(full_text) <= max_length:
            return full_text

        for reduction_level in range(1, 10):
            summary = self._summary(reduction_level)
            removed_percent = max(0, round(100 * (len(full_text) - len(summary)) / len(full_text)))
            summary += f"\n-# setpoint ({reduction_level}/9), data removed ({removed_percent}%,"
            "{len(summary)}/{len(full_text)} chars, max {max_length})"
            if len(summary) <= max_length:
                return summary

        return (
            f"{self.title}\n\n*Skipping fleet analysis due to Discord message size limitation."
            " Yes, it would need more than 2000 characters.*\n"
        )

    def _summary(self, reduction_level: int) -> str:
        sections = [
            self._ship_list(reduction_level),
            self._missile_list(reduction_level),
            self._craft_list(reduction_level),
        ]
        return "\n\n".join(section for section in sections if section)

    @property
    def ship_list(self) -> str:
        return self._ship_list()

    def _ship_list(self, reduction_level: int = 0) -> str:
        if reduction_level >= 9:
            return f"{self.title}.\n\n*Yes, the ship list was that long.*"
        if reduction_level >= 8:
            return ""

        longest_name = max(len(ship.name) for ship in self.ships)
        if reduction_level >= 7:
            ship_list = [ship.hull.split("-class ", 1)[-1] for ship in self.ships]
        elif reduction_level >= 6:
            ship_list = [ship.hull for ship in self.ships]
        elif reduction_level >= 5:
            ship_list = [f"{ship.name.ljust(longest_name)} : {ship.hull}" for ship in self.ships]
        else:
            ship_list = [f"{ship.name.ljust(longest_name)} : {ship.hull} [{ship.tags}]" for ship in self.ships]
        return f"{self.title}:\n```yaml\n" + "\n".join(ship_list) + "\n```"

    @property
    def missile_list(self) -> str:
        return self._missile_list()

    def _missile_list(self, reduction_level: int = 0) -> str:
        if not self._missiles:
            return ""
        if reduction_level >= 8:
            return f"{self.missile_title}.\n\n*Yes, the missile list was that long.*"

        longest_name = max(len(missile.full_name) for missile in self.missiles)
        if reduction_level >= 7:
            missile_list = [
                f"{missile.full_name.ljust(longest_name)} : [{missile.cost}pts]"
                for missile in self.missiles
            ]
        else:
            missile_list = []
            for missile in self.missiles:
                description = missile.description
                if reduction_level <= 4 and missile.reject_unvalidated:
                    description = re.sub(r"(ACT\([^)]*\))", r"\1 REJECT", description, count=1)
                missile_list.append(
                    f"{missile.full_name.ljust(longest_name)} : {description} [{missile.cost}pts]"
                )
        title = self.missile_title
        if reduction_level == 0:
            logging.debug(f"{title}:\n```yaml\n" + "\n".join(missile_list) + "\n```")
        return f"{title}:\n```yaml\n" + "\n".join(missile_list) + "\n```"

    @property
    def missile_title(self) -> str:
        count = len(self._missiles)
        if count == 1:
            return "This fleet uses only one missile type"
        return f"This fleet uses {count} different missile types"

    @property
    def crafts(self) -> list[Craft]:
        return sorted(self._crafts, key=lambda craft: craft.full_name)

    @property
    def craft_list(self) -> str:
        return self._craft_list()

    def _craft_list(self, reduction_level: int = 0) -> str:
        if not self._crafts:
            return ""
        title = (
            "This fleet uses only one craft type"
            if len(self._crafts) == 1
            else f"This fleet uses {len(self._crafts)} different craft types"
        )
        if reduction_level >= 4:
            return f"{title}.\n\n*Yes, the craft list was that long.*"

        if reduction_level >= 3:
            craft_list = [
                f"{craft.full_name} : {craft.frame_class} [{craft.cost}pts]"
                for craft in self.crafts
            ]
            return f"{title}:\n```yaml\n" + "\n".join(craft_list) + "\n```"

        loadouts_by_craft = []
        for craft in self.crafts:
            loadouts = craft.loadouts
            if reduction_level == 1:
                for missile in sorted(self.missiles, key=lambda item: len(item.full_name), reverse=True):
                    loadouts = loadouts.replace(missile.full_name, missile.designation)
            loadouts_by_craft.append(loadouts)

        if reduction_level == 2:
            craft_list = []
            for craft, loadouts in zip(self.crafts, loadouts_by_craft):
                loadout_count = 0
                in_loadouts = False
                for line in loadouts.splitlines():
                    if line.strip().startswith("Loadouts:"):
                        in_loadouts = True
                    elif in_loadouts and ":" in line:
                        loadout_count += 1
                craft_line = f"{craft.full_name} : {craft.frame_class} [{craft.cost}pts]"
                if loadout_count:
                    craft_line += f"\nLoadouts : {loadout_count}"
                craft_list.append(craft_line)
            return f"{title}:\n```yaml\n" + "\n".join(craft_list) + "\n```"

        craft_labels = [
            label
            for craft in self.crafts
            for label in [craft.full_name]
            + [line.partition(":")[0] for line in craft.loadouts.splitlines() if ":" in line]
        ]
        longest_label = max(map(len, craft_labels))
        craft_list = []
        for craft, loadouts in zip(self.crafts, loadouts_by_craft):
            loadout_lines = []
            for line in loadouts.splitlines():
                if ":" not in line:
                    loadout_lines.append(line)
                    continue
                label, _, value = line.partition(":")
                separator = " " if value.strip() else ""
                loadout_lines.append(f"{label.ljust(longest_label)} :{separator}{value.strip()}")
            loadouts = "\n".join(loadout_lines)
            craft_list.append(
                f"{craft.full_name.ljust(longest_label)} : {craft.frame_class} [{craft.cost}pts]\n"
                f"{loadouts}\n"
            )
        if reduction_level == 0:
            logging.debug(f"{title}:\n```yaml\n" + "\n".join(craft_list) + "\n```")
        return f"{title}:\n```yaml\n" + "\n".join(craft_list) + "\n```"

    def add_ship(self, ship: Ship) -> None:
        self._ships.append(ship)

    def add_missile(self, missile: Missile) -> None:
        self._missiles.append(missile)

    def add_craft(self, craft: Craft) -> None:
        self._crafts.append(craft)

    def print(self, console: Console, with_title: bool, mods: list[str] = []) -> None:
        print_any(FleetPrinter(console), self, mods, with_title)

    def write(self, filename: str) -> None:
        write_any(self, self.n_ships, self.title, filename)
