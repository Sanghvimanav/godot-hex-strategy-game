extends Node
## Survive battle changes, so Submit and scene exit never join a running search.
## Reap every pool task on the main thread before the static rule autoloads exit.

var _tasks := {}


func _ready() -> void:
	set_process(false)
	process_mode = PROCESS_MODE_ALWAYS


func submit(search: RefCounted) -> void:
	# A headless development caller may submit consecutive turns without
	# advancing the scene tree.
	reap_completed()
	var id := WorkerThreadPool.add_task(search.run, false, "Local opponent")
	_tasks[id] = search
	set_process(true)


func _process(_delta: float) -> void:
	reap_completed()


func reap_completed() -> void:
	for id in _tasks.keys():
		if WorkerThreadPool.is_task_completed(id):
			WorkerThreadPool.wait_for_task_completion(id)
			_tasks.erase(id)
	set_process(not _tasks.is_empty())


func _exit_tree() -> void:
	for id in _tasks:
		_tasks[id].stop()
	for id in _tasks:
		WorkerThreadPool.wait_for_task_completion(id)
	_tasks.clear()
