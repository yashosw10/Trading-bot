with open('api.py', 'r', encoding='utf-8') as f:
    code = f.read()
code = code.replace('request.app.state.global_engine', 'getattr(request.app.state, "global_engine", None)')
with open('api.py', 'w', encoding='utf-8') as f:
    f.write(code)
