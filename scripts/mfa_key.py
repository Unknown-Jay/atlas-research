"""Print a random Atlas MFA storage key; store in private .env, never in Git."""
from cryptography.fernet import Fernet

if __name__ == '__main__':
    print('ATLAS_MFA_ENCRYPTION_KEY=' + Fernet.generate_key().decode())
    print('IMPORTANT: Back up this key securely and separately from the database.')
    print('Losing the key makes enrolled MFA credentials unusable.')
