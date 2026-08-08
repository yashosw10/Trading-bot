with open('api.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

new_lines = lines[32:]

with open('api.py', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)
