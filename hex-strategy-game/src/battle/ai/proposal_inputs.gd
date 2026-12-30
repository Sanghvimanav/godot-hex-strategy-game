extends RefCounted
## Shared by the proposal learner and live inference. Never pass the world.
const SCHEMA := "proposal_inputs_v1"


static func from_view(view: Dictionary) -> Dictionary:
	var capabilities := {}
	var legal := []
	for group in view.groups:
		for unit in group.units:
			capabilities[str(unit.unit_id)] = capability(unit)
			if group.name == view.observer_group:
				legal.append_array(PureStateLegalActions.get_legal_actions(view, unit.unit_id))
	return {"legal_actions": legal, "capabilities": capabilities}


static func capability(unit: Dictionary) -> Dictionary:
	var definition := load(unit.def_path) as UnitDefinition
	var actions := {}
	var keys := definition.get_move_action_keys_resolved() + definition.get_ability_action_keys_resolved()
	for key in keys + definition.passive_action_keys:
		actions[key] = Actions.get_action_config(key)
	return {"sight_range": definition.sight_range, "actions": actions}
