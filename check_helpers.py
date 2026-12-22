from migrator.js_parse import skip_ws, read_string, read_expr

print(skip_ws("  x", 0))
print(read_string('"ab" z', 0))
print(read_expr("a.b, c", 0))