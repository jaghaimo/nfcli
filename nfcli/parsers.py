import logging
from collections import Counter

import xmltodict

from nfcli import clean_text
from nfcli.data import Components, Hulls, Munitions, Tags
from nfcli.models import Content, Craft, Fleet, Missile, Ship, Socket
from nfcli.printers import Printable


def get_content(
    content_data: dict, missile_lookup: dict | None = None, craft_lookup: dict | None = None
) -> list[Content]:
    all_munitions = []
    for key in ["MissileLoad", "Load"]:
        if content_data.get(key):
            all_munitions += [
                Content(_resolve_munition(load["MunitionKey"], missile_lookup), load["Quantity"])
                for load in content_data[key]["MagSaveData"]
            ]

    all_crafts = []
    if content_data.get("StoredCraft"):
        all_hangar_loads = Counter(
            craft["CraftTemplateKey"] for craft in content_data["StoredCraft"]["SavedStoredCraft"]
        )
        all_crafts = [
            Content(_resolve_craft(craft_key, craft_lookup), quantity)
            for craft_key, quantity in all_hangar_loads.items()
        ]

    return all_munitions + all_crafts


def _resolve_munition(munition_key: str, missile_lookup: dict | None) -> str:
    if missile_lookup and munition_key in missile_lookup:
        return missile_lookup[munition_key]
    return Munitions.get_name_or_key(munition_key)


def _resolve_craft(craft_key: str, craft_lookup: dict | None) -> str:
    if craft_lookup and craft_key in craft_lookup:
        return craft_lookup[craft_key]
    return craft_key


def _build_missile_lookup(missile_types: dict) -> dict[str, str]:
    lookup: dict[str, str] = {}
    if not missile_types:
        return lookup
    missile_templates = missile_types.get("MissileTemplate", [])
    for missile_template in missile_templates:
        key = missile_template.get("SaveKey", "")
        designation = missile_template.get("Designation", "")
        nickname = missile_template.get("Nickname", "")
        full_name = f"{designation} {nickname}".strip()
        if key and full_name:
            lookup[key] = full_name
    return lookup


def _build_craft_lookup(craft_types: dict) -> dict[str, str]:
    lookup: dict[str, str] = {}
    if not craft_types:
        return lookup
    craft_templates = craft_types.get("CraftTemplate", [])
    for craft_template in craft_templates:
        key = craft_template.get("SaveKey", "")
        designation = craft_template.get("DesignationSuffix") or ""
        nickname = craft_template.get("Nickname", "")
        full_name = f"{designation} {nickname}".strip()
        if key and full_name:
            lookup[key] = full_name
    return lookup


def get_socket(socket_data: dict, missile_lookup: dict | None = None, craft_lookup: dict | None = None) -> Socket:
    name = socket_data["ComponentName"]
    content = []
    if "ComponentData" in socket_data:
        content = get_content(socket_data["ComponentData"], missile_lookup, craft_lookup)
    return Socket(socket_data["Key"], Components.get_name_or_key(name), content, Tags.get(name))


def get_ship(ship_data: dict, missile_lookup: dict | None = None, craft_lookup: dict | None = None) -> Ship:
    hull = ship_data["HullType"]
    ship = Ship(
        ship_data["Name"],
        ship_data["Cost"],
        ship_data["Number"],
        ship_data["SymbolOption"],
        hull,
        Hulls.get_data(hull),
    )
    socket_map = ship_data["SocketMap"]
    hull_socket = socket_map["HullSocket"] if socket_map else []
    for socket_data in hull_socket:
        socket = get_socket(socket_data, missile_lookup, craft_lookup)
        ship.add_socket(socket)

    return ship


def get_missile(missile_data: dict) -> Missile:
    missile_sockets = (missile_data.get("Sockets") or {}).get("MissileSocket") or []
    if isinstance(missile_sockets, dict):
        missile_sockets = [missile_sockets]
    reject_unvalidated = False
    for socket in missile_sockets:
        installed_component = socket.get("InstalledComponent")
        if not isinstance(installed_component, dict):
            continue
        active_seeker = any(
            key.endswith(":type") and value == "ActiveSeekerSettings"
            for key, value in installed_component.items()
        )
        if active_seeker and installed_component.get("RejectUnvalidated", "").lower() == "true":
            reject_unvalidated = True
            break

    return Missile(
        missile_data["Designation"],
        missile_data["Nickname"],
        clean_text(missile_data["Description"]),
        clean_text(missile_data["LongDescription"]),
        int(missile_data["Cost"]),
        missile_data["BodyKey"],
        reject_unvalidated,
    )


def get_craft(craft_data: dict) -> Craft:
    return Craft(
        craft_data.get("DesignationSuffix"),
        craft_data["Nickname"],
        clean_text(craft_data["LongDescription"]),
        int(craft_data["Cost"]),
        craft_data["FrameKey"],
    )


def parse_mods(xml_data: str) -> list[str]:
    xmld = xmltodict.parse(xml_data, force_list=("unsignedLong"))
    _, entity = xmld.popitem()
    mod_deps_node = entity.get("ModDependencies") or {}
    mod_deps = mod_deps_node.get("unsignedLong") or []
    return list(mod_deps)


def parse_craft(xml_data: str) -> Craft:
    xmld = xmltodict.parse(xml_data)
    craft_template: dict = xmld.get("CraftTemplate")  # type: ignore
    return get_craft(craft_template)


def parse_missile(xml_data: str) -> Missile:
    xmld = xmltodict.parse(xml_data)
    missile_template: dict = xmld.get("MissileTemplate")  # type: ignore
    return get_missile(missile_template)


def parse_ship(xml_data: str) -> Ship:
    xmld = xmltodict.parse(
        xml_data,
        force_list=("MagSaveData", "HullSocket", "MissileTemplate", "CraftTemplate", "SavedStoredCraft"),
    )
    ship_data: dict = xmld.get("Ship")  # type: ignore
    missile_lookup = _build_missile_lookup(ship_data.get("TemplateMissileTypes", {}))
    craft_lookup = _build_craft_lookup(ship_data.get("TemplateSpacecraftTypes", {}))
    return get_ship(ship_data, missile_lookup, craft_lookup)


def parse_fleet(xml_data: str) -> Fleet:
    xmld = xmltodict.parse(
        xml_data,
        force_list=("MagSaveData", "Ship", "HullSocket", "MissileTemplate", "CraftTemplate", "SavedStoredCraft"),
    )
    fleet_data: dict = xmld.get("Fleet")  # type: ignore
    fleet = Fleet(fleet_data["Name"], fleet_data["TotalPoints"], fleet_data["FactionKey"])

    missile_types = fleet_data.get("MissileTypes", {})
    missile_lookup = _build_missile_lookup(missile_types)
    if missile_types:
        missile_templates = missile_types.get("MissileTemplate", [])
        for missile_template in missile_templates:
            missile = get_missile(missile_template)
            fleet.add_missile(missile)

    craft_types = fleet_data.get("CraftTypes", {})
    craft_lookup = _build_craft_lookup(craft_types)
    if craft_types:
        craft_templates = craft_types.get("CraftTemplate", [])
        for craft_template in craft_templates:
            craft = get_craft(craft_template)
            fleet.add_craft(craft)

    logging.debug("Parsing ships.")
    for idx, ship_data in enumerate(fleet_data["Ships"]["Ship"]):
        logging.debug(f"Parsing ship #{idx!s}")
        ship = get_ship(ship_data, missile_lookup, craft_lookup)
        fleet.add_ship(ship)

    return fleet


def parse_any(filename: str, xml_data: str) -> Printable:
    if filename.endswith("fleet"):
        return parse_fleet(xml_data)
    elif filename.endswith("ship"):
        return parse_ship(xml_data)
    elif filename.endswith("missile"):
        return parse_missile(xml_data)
    elif filename.endswith("craft"):
        return parse_craft(xml_data)

    raise ValueError("Unrecognizable file format")
