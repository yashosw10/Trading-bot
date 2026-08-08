with open('api.py', 'r', encoding='utf-8') as f:
    code = f.read()

# The auth routes block is at the very beginning of the file. We need to extract it and move it after `app.state.limiter = limiter`
# Let's find the end of the get_me function
idx = code.find('async def get_me(user_id: int = Depends(auth.get_current_user)):\n    return {"user_id": user_id}')
end_idx = idx + len('async def get_me(user_id: int = Depends(auth.get_current_user)):\n    return {"user_id": user_id}')

auth_routes = code[:end_idx]
rest_of_code = code[end_idx:]

# Find where to insert auth_routes. After `app.state.limiter = limiter`
insert_target = 'app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)'
insert_idx = rest_of_code.find(insert_target) + len(insert_target)

new_code = rest_of_code[:insert_idx] + "\n\n" + auth_routes + rest_of_code[insert_idx:]

with open('api.py', 'w', encoding='utf-8') as f:
    f.write(new_code)
