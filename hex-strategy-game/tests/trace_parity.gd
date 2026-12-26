extends RefCounted


static func check(tests: Node, plain: Dictionary, traced: Dictionary, flag: String) -> bool:
	var expected: Dictionary = plain.diagnostics.duplicate()
	var actual: Dictionary = traced.diagnostics.duplicate()
	var trace: Dictionary = actual.get("replacement_trace", {})
	actual.erase("replacement_trace")
	expected.erase("elapsed_ms")
	actual.erase("elapsed_ms")
	if traced.actions != plain.actions or trace.get("selected_actions") != plain.actions or actual != expected:
		tests._fail("tracing changed search or selection for %s" % flag)
		return false
	return true
