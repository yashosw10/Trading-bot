import dotenv
import os
dotenv.load_dotenv('.env')

from database import get_cipher

try:
    get_cipher()
    print("Test 1 (with MASTER_ENCRYPTION_KEY): Boot success!")
except Exception as e:
    print(f"Test 1 failed: {e}")

os.environ.pop("MASTER_ENCRYPTION_KEY", None)
try:
    get_cipher()
    print("Test 2: Should have failed!")
except RuntimeError as e:
    print(f"Test 2 (without MASTER_ENCRYPTION_KEY) correctly failed: {e}")
