with open('api.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i, line in enumerate(lines):
    if line.startswith('    strategy = ge.user_engines.get(user_id) if ge else None'):
        lines[i] = '        strategy = ge.user_engines.get(user_id) if ge else None\n'
    if line.startswith('    if not strategy: return {'):
        lines[i] = '        if not strategy: return {\'status\': \'error\', \'message\': \'Engine not started\'}\n'
        
with open('api.py', 'w', encoding='utf-8') as f:
    f.writelines(lines)
