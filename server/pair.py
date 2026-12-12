from auth import CODE_LIFETIME, create_pairing_code, init_auth_tables
from cainfo import CAError, fingerprint, read_ca_pem

init_auth_tables()
code = create_pairing_code()
print(f"Pairing code: {code}")
print(f"Valid for {int(CODE_LIFETIME.total_seconds() // 60)} minutes, single use.")

try:
    print("CA fingerprint (SHA-256):")
    print(f"  {fingerprint(read_ca_pem())}")
    print("The tablet shows one too. Only tap Trust if they match.")
except CAError as e:
    print(f"Warning: {e}")
