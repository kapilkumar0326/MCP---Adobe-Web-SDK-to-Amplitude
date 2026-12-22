from migrator.scanner import scan_path

calls, sources = scan_path("sample_site")
for c in calls:
    print(c.file, "line", c.line, c.command)
    if c.args:
        print("   ", c.args)