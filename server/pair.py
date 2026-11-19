from auth import CODE_LIFETIME, create_pairing_code, init_auth_tables

init_auth_tables()
code = create_pairing_code()
print(f"Pairing code: {code}")
print(f"Valid for {int(CODE_LIFETIME.total_seconds() // 60)} minutes, single use.")
