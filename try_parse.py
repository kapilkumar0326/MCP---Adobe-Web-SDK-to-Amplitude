from migrator.js_parse import parse_object, flatten

src = '{ xdm: { eventType: "a.b", web: { name: pageName } }, items: [ { SKU: p.sku, qty: n } ], x: ok ? "in" : "out" }'
obj, end = parse_object(src, 0)
print(obj)
print(flatten(obj))