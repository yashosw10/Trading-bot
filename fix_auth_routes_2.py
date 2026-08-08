with open('api.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

auth_routes_start = -1
auth_routes_end = -1
for i, line in enumerate(lines):
    if line.startswith('class AuthRequest(BaseModel):'):
        auth_routes_start = i - 1
    if line.startswith('    return {"user_id": user_id}'):
        auth_routes_end = i
        break

auth_routes = lines[auth_routes_start:auth_routes_end+1]

# Remove them from top
new_lines = lines[:auth_routes_start] + lines[auth_routes_end+1:]

# Find where to insert them
insert_idx = -1
for i, line in enumerate(new_lines):
    if line.startswith('app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)'):
        insert_idx = i + 1
        break

new_lines = new_lines[:insert_idx] + ["\n"] + auth_routes + ["\n"] + new_lines[insert_idx:]

with open('api.py', 'w', encoding='utf-8') as f:
    f.writelines(new_lines)
