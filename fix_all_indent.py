import re

with open('api.py', 'r', encoding='utf-8') as f:
    code = f.read()

# The pattern is:
#     ge = request.app.state.global_engine
#         strategy = ge.user_engines.get(user_id) if ge else None
#         if not strategy: return {'status': 'error', 'message': 'Engine not started'}
# And we need to fix it to match the indentation of ge.

lines = code.split('\n')
for i in range(len(lines)):
    if 'strategy = ge.user_engines.get(user_id) if ge else None' in lines[i]:
        # Find the indentation of the previous line (ge = ...)
        prev_line = lines[i-1]
        indent = len(prev_line) - len(prev_line.lstrip())
        
        # Re-indent this line and the next line
        lines[i] = (' ' * indent) + lines[i].lstrip()
        
        if i + 1 < len(lines) and 'if not strategy: return' in lines[i+1]:
            lines[i+1] = (' ' * indent) + lines[i+1].lstrip()
            
with open('api.py', 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines))
