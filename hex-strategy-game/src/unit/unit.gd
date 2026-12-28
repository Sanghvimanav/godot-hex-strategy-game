class_name Unit
extends Node2D
	## Uses global Actions autoload for ACTION_ORDER etc. (do not preload actions.gd here).

signal movement_complete
signal attack_beginning(ac)
signal attack_complete
signal death_animation_complete

@export var def: UnitDefinition
## Hex coordinate (q, r) for starting position. Use (-9999, -9999) to use scene position.
@export var starting_cell: Vector2i = Vector2i(-9999, -9999)
@export var move_speed_per_cell: float = 0.15
@export var flash_color: Color = Color('#b76954')

@onready var abilities_db: Node = %abilities_db
@onready var sprite: AnimatedSprite2D = %sprite
@onready var health_bar: Node2D = %health_bar
@onready var energy_bar: Node2D = %energy_bar
var _planned_checkmark: Label

var cell: Vector2:
	get:
		return Navigation.world_to_cell(global_position)

var initial_stats := {}
var max_health: int = 2
var health: int = 2: set = _set_health
var flash_tween: Tween
var move_tween: Tween
var _death_timeout: Tween
var _animation_rate := 1.0
var _sprite_base_speed := 1.0
var max_energy: int = 0
var energy: int = 0

## Active status effects (Stun, HealOverTime, MovementBuff, etc.). Ticked at end of turn.
var active_effects: Array = []

var is_active: bool:
	get:
		return health > 0

## Assigned during planning phase. Null until assigned.
var _planned_action_backing: ActionInstance = null
var planned_action: ActionInstance:
	get: return _planned_action_backing
	set(v):
		_planned_action_backing = v
		if _planned_checkmark:
			_planned_checkmark.visible = (v != null)
var planned_action_is_move: bool = false

func _ready() -> void:
	if starting_cell.x != -9999 or starting_cell.y != -9999:
		global_position = Navigation.cell_to_world(Vector2(starting_cell.x, starting_cell.y), true)
	else:
		global_position = Navigation.snap_to_tile(global_position, true)
	abilities_db.unit = self
	max_health = int(initial_stats.get("max_health", def.max_health if def.max_health > 0 else 2))
	health = int(initial_stats.get("health", max_health))
	if health_bar:
		health_bar.init(health, max_health)
	max_energy = int(initial_stats.get("max_energy", def.max_energy))
	energy = int(initial_stats.get("energy", def.start_energy if def.start_energy >= 0 else max_energy))
	initial_stats = {}
	if energy_bar:
		energy_bar.visible = max_energy > 0
		if max_energy > 0:
			energy_bar.init(energy, max_energy)
	_setup_planned_checkmark()
	_init_def()

func _setup_planned_checkmark() -> void:
	_planned_checkmark = Label.new()
	_planned_checkmark.text = "✓"
	_planned_checkmark.add_theme_font_size_override("font_size", 18)
	_planned_checkmark.add_theme_color_override("font_color", Color(0.2, 0.9, 0.2))
	_planned_checkmark.position = Vector2(12, -28)
	_planned_checkmark.visible = false
	_planned_checkmark.z_index = 2
	add_child(_planned_checkmark)

func _init_def() -> void:
	sprite.sprite_frames = def.frames
	sprite.scale = def.sprite_scale
	sprite.position += def.sprite_offset
	sprite.play()


func begin_ability_animation(ac: ActionInstance, play_animation := true) -> bool:
	attack_beginning.emit(ac)
	if not play_animation or not sprite.sprite_frames or not sprite.sprite_frames.has_animation("attack"):
		attack_complete.emit()
		return false
	sprite.play("attack")
	if ac.end_point.x != cell.x:
		sprite.flip_h = ac.end_point.x < cell.x
	sprite.animation_finished.connect(_on_ability_finished, CONNECT_ONE_SHOT)
	return true


func _on_ability_finished() -> void:
	attack_complete.emit()
	sprite.play("idle")


func set_animation_rate(rate: float) -> void:
	if _animation_rate == 1.0:
		_sprite_base_speed = sprite.speed_scale
	_animation_rate = rate
	sprite.speed_scale = _sprite_base_speed * rate
	for tween in [move_tween, flash_tween, _death_timeout]:
		if tween and tween.is_valid():
			tween.set_speed_scale(rate)


func animation_pending() -> bool:
	return move_tween != null or sprite.animation_finished.is_connected(_on_ability_finished)


func animation_interrupted() -> bool:
	if move_tween:
		return not move_tween.is_running()
	if sprite.animation_finished.is_connected(_on_ability_finished):
		return sprite.animation != &"attack" or not sprite.is_playing()
	return false


func move_along_path(path: Array) -> void:
	if path.is_empty():
		movement_complete.emit()
		return
	move_tween = create_tween().set_speed_scale(_animation_rate)
	move_tween.set_ease(Tween.EASE_OUT)
	move_tween.set_trans(Tween.TRANS_CUBIC)
	for pcell in path:
		move_tween.tween_property(
			self,
			'global_position',
			Navigation.cell_to_world(pcell, true),
			move_speed_per_cell
		)
		if pcell.x < cell.x:
			sprite.flip_h = true
		elif pcell.x > cell.x:
			sprite.flip_h = false
	move_tween.finished.connect(_on_move_finished, CONNECT_ONE_SHOT)


func _on_move_finished() -> void:
	move_tween = null
	movement_complete.emit()

func get_attack_paths() -> Array:
	return abilities_db.get_attack_paths()

## Action types this unit cannot perform this turn. Stun disables all actions.
func get_disabled_action_types() -> Array:
	for e in active_effects:
		if e is UnitEffect and e.kind == UnitEffect.Kind.Stun:
			if e.pending_first_tick:
				continue
			return Actions.ACTION_ORDER.duplicate()
	return []

## Returns a short string for UI: e.g. "Stun (1), HealOverTime (2)" or "None".
func get_effects_display_text() -> String:
	if active_effects.is_empty():
		return "None"
	var parts: Array[String] = []
	for e in active_effects:
		if not e is UnitEffect:
			continue
		var name_str := ""
		match e.kind:
			UnitEffect.Kind.Stun: name_str = "Stun"
			UnitEffect.Kind.HealOverTime: name_str = "HealOverTime"
			UnitEffect.Kind.MovementBuff: name_str = "MovementBuff"
			_: name_str = "Effect"
		parts.append("%s (%d)" % [name_str, e.duration])
	return ", ".join(parts)

## Bonus move range from effects (e.g. MovementBuff). Summed for stacking.
func get_move_range_bonus() -> int:
	var total := 0
	for e in active_effects:
		if e is UnitEffect and e.kind == UnitEffect.Kind.MovementBuff:
			total += int(e.params.get("move_bonus", 0))
	return total

func get_move_paths() -> Array:
	return abilities_db.get_move_paths()

func _set_health(value: int) -> void:
	if not is_node_ready():
		health = value
		return
	_cancel_pending_death()
	if value < health and value != 0:
		if flash_tween and flash_tween.is_valid():
			flash_tween.kill()
		if sprite.sprite_frames.has_animation(&"hit"):
			sprite.play("hit")
			if not sprite.animation_finished.is_connected(_on_hit_finished):
				sprite.animation_finished.connect(_on_hit_finished, CONNECT_ONE_SHOT)
		sprite.modulate = flash_color
		flash_tween = create_tween().set_speed_scale(_animation_rate)
		flash_tween.set_ease(Tween.EASE_OUT)
		flash_tween.tween_property(sprite, 'modulate', Color.WHITE, 0.35)
	health = value
	if health_bar:
		health_bar.update_value(health)
	if health == 0:
		sprite.play('death')
		sprite.animation_finished.connect(_on_death_finished, CONNECT_ONE_SHOT)
		# Fall back if the animation is missing or never finishes.
		_death_timeout = create_tween().set_speed_scale(_animation_rate)
		_death_timeout.tween_interval(2.0)
		_death_timeout.finished.connect(_on_death_finished, CONNECT_ONE_SHOT)

func feedback_pending() -> bool:
	return is_death_animation_pending() or sprite.animation == &"hit"


func matches_display(spec: Dictionary) -> bool:
	var position_on_map := Navigation.cell_to_world(Vector2(spec.cell[0], spec.cell[1]), true)
	if not visible or not global_position.is_equal_approx(position_on_map) or health != spec.health \
			or energy != spec.get("energy", 0) or max_health != spec.get("max_health", max_health) \
			or max_energy != spec.get("max_energy", max_energy) or def.resource_path != spec.get("def_path", def.resource_path):
		return false
	var effects: Array = spec.get("effects", [])
	if effects.size() != active_effects.size():
		return false
	for i in effects.size():
		var actual: UnitEffect = active_effects[i]
		var expected := UnitEffect.from_dict(effects[i])
		if actual.kind != expected.kind or actual.duration != expected.duration or actual.params != expected.params \
				or actual.pending_first_tick != expected.pending_first_tick:
			return false
	return true


func is_death_animation_pending() -> bool:
	return _death_timeout != null

# Replay restore and authoritative resync can both interrupt a death.
func _cancel_pending_death() -> void:
	if _death_timeout == null:
		return
	_death_timeout.kill()
	if sprite.animation_finished.is_connected(_on_death_finished):
		sprite.animation_finished.disconnect(_on_death_finished)
	_death_timeout = null

func _on_death_finished() -> void:
	_cancel_pending_death()
	visible = false
	death_animation_complete.emit()
	# Don't queue_free: enables replay/undo to restore state

## Restore a displayed unit from a checkpoint. Sets position, health, energy, effects, and visibility.
func restore_state(target_cell: Vector2, health_val: int, energy_val: int = -1, effects_data: Array = []) -> void:
	global_position = Navigation.cell_to_world(target_cell, true)
	health = health_val
	if energy_val >= 0:
		energy = energy_val
		if energy_bar and max_energy > 0:
			energy_bar.update_value(energy)
	active_effects.clear()
	for d in effects_data:
		if d is Dictionary:
			active_effects.append(UnitEffect.from_dict(d))
	visible = true
	cancel_animation()


func cancel_animation() -> void:
	_cancel_pending_death()
	if sprite.animation_finished.is_connected(_on_hit_finished):
		sprite.animation_finished.disconnect(_on_hit_finished)
	if flash_tween and flash_tween.is_valid():
		flash_tween.kill()
	sprite.modulate = Color.WHITE
	sprite.play("idle")
	if move_tween and move_tween.is_valid():
		move_tween.kill()
	move_tween = null
	if sprite.animation_finished.is_connected(_on_ability_finished):
		sprite.animation_finished.disconnect(_on_ability_finished)


func _on_hit_finished() -> void:
	sprite.play("idle")
