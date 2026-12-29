"""C0 board shared by synthetic replay and live inference."""
from copy import deepcopy
from dataclasses import dataclass

from spatial_observation import project

# Match HexGrid.AXIAL_DIRECTIONS.
DIRECTIONS = ((1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1))
CHANNELS = ("unseen", "empty", "own", "enemy", "home", "goal")
Cell = tuple[int, int]


@dataclass
class Entity:
    cell: int
    own: bool
    condition: dict
    sight_range: int
    abilities: dict[str, dict]


@dataclass
class Option:
    actor: int
    source: int
    target: int
    path: tuple[int, ...]
    mechanics: dict
    area: tuple[int, ...]


@dataclass
class Board:
    cells: list[Cell]
    channels: list[tuple[int, ...]]
    neighbors: list[tuple[int, ...]]  # -1 is padding. Zero-fill before gathering.

    entities: list[Entity]
    options: list[Option]
    _orders: list[dict]

    def order(self, option_index):
        """Restore the exact Godot legal order, including any path tie breaks."""
        if not 0 <= option_index < len(self.options):
            raise ValueError("invalid legal option")
        return deepcopy(self._orders[option_index])


def _splash(source, target, area):
    # HexGrid.get_direction_index breaks equal cube dots by first direction.
    # Resolve in original coordinates before changing the frame.
    if source == target or not area:
        return
    q, r = target
    x, z = q - source[0], r - source[1]

    def dot(i):
        a, b = DIRECTIONS[i]
        return x*a + z*b + (x+z)*(a+b)

    facing = max(range(6), key=dot)
    distance = area.get("distance", 1)
    for relative in area.get("directions", []):
        dq, dr = DIRECTIONS[(facing + relative) % 6]
        yield q + dq*distance, r + dr*distance


def encode(state, inputs, turn, *, mask=None, rotation=0, reflected=False):
    """Encode a verified row or the corresponding live observation.

    Mask is a set of valid axial pairs in the original frame. Reflect across
    the east axis first, then rotate by steps of 60 degrees toward NE. This
    changes coordinates only. Replaying a reflected order as a new game
    would be unsafe for asymmetric effects. Option order follows Godot.
    Entity ability keys are lookup metadata, excluded from numeric features.
    """
    def transform(point):
        q, r = point
        if reflected:
            q, r = q+r, -r
        for _ in range(rotation % 6):
            q, r = q+r, -q
        return q, r

    observation = project(state, inputs, turn)
    side = state["observer_group"]
    commands = state["command_hexes"]
    home = tuple(commands[side])
    goal, = (tuple(cell) for name, cell in commands.items() if name != side)
    visible = observation["cells"]
    valid = set(visible) if mask is None else set(mask)
    if not valid <= visible.keys() or not {home, goal} <= valid:
        raise ValueError("invalid board mask or Command position")
    original = sorted(valid, key=transform)
    cells = list(map(transform, original))
    indices = {cell: i for i, cell in enumerate(original)}
    transformed = {cell: i for i, cell in enumerate(cells)}

    def index(point):
        if tuple(point) not in indices:
            raise ValueError("observation outside board mask")
        return indices[tuple(point)]

    entities, actors, own = [], {}, set()
    for group in sorted(state["groups"], key=lambda group: group["name"] != side):
        allied = group["name"] == side
        for unit in group["units"]:
            uid = unit["unit_id"]
            if uid in actors:
                raise ValueError("duplicate observed unit")
            actors[uid] = len(entities)
            if allied:
                own.add(tuple(unit["cell"]))
            capability = inputs["capabilities"][str(uid)]
            condition = {k: deepcopy(v) for k, v in unit.items() if k not in {"unit_id", "def_path", "cell"}}
            abilities = {key: {k: deepcopy(v) for k, v in config.items() if k not in {"key", "name", "color"}}
                         for key, config in capability["actions"].items()}
            if reflected:
                for ability in abilities.values():
                    area = ability.get("area_of_effect", {})
                    if "directions" in area:
                        area["directions"] = [-d % 6 for d in area["directions"]]
            entities.append(Entity(index(unit["cell"]), allied, condition, capability["sight_range"], abilities))

    options = []
    for action in inputs["legal_actions"]:
        actor = actors[action["unit_id"]]
        entity = entities[actor]
        key = action["action_key"]
        config = inputs["capabilities"][str(action["unit_id"])]["actions"][key]
        splash = _splash(original[entity.cell], tuple(action["end_point"]), config.get("area_of_effect"))
        options.append(Option(actor, entity.cell, index(action["end_point"]),
                              tuple(map(index, action["path"])), entity.abilities[key],
                              tuple(indices[c] for c in splash if c in indices)))

    channels, neighbors = [], []
    for cell in original:
        visibility = visible[cell]
        channels.append(tuple(map(int, (visibility == "unseen", visibility == "empty",
                                        cell in own, visibility == "occupied" and cell not in own,
                                        cell == home, cell == goal))))
        q, r = transform(cell)
        neighbors.append(tuple(transformed.get((q+dq, r+dr), -1) for dq, dr in DIRECTIONS))
    return Board(cells, channels, neighbors, entities, options, deepcopy(inputs["legal_actions"]))
