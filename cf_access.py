"""Verify the owner identity asserted by Cloudflare Access."""

from urllib.parse import urlsplit

import jwt


class CloudflareAccess:
    def __init__(self, team_domain, audience, owner_emails):
        self.issuer = team_domain.strip().rstrip("/")
        self.audience = audience.strip()
        self.owner_emails = {email.strip().casefold() for email in owner_emails.split(",") if email.strip()}
        self.jwks = None
        if self.issuer and self.audience and self.owner_emails:
            url = urlsplit(self.issuer)
            if url.scheme != "https" or not url.hostname or url.username is not None or url.path or url.query or url.fragment:
                raise ValueError("CF_ACCESS_TEAM_DOMAIN must be an HTTPS origin.")
            self.jwks = jwt.PyJWKClient(f"{self.issuer}/cdn-cgi/access/certs", lifespan=300, timeout=3,
                                        cooldown_duration=30)

    @property
    def enabled(self):
        return self.jwks is not None

    def owner_email(self, token):
        if not self.jwks or not token:
            return None
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str) or not header["kid"]:
                return None
            signing_key = self.jwks.get_signing_key(header["kid"])
            if signing_key.key_type != "RSA" or signing_key.algorithm_name != "RS256":
                return None
            claims = jwt.decode(token, signing_key, algorithms=["RS256"], audience=self.audience,
                                issuer=self.issuer, leeway=30, options={"require": ["exp", "aud", "iss", "email"]})
        except (jwt.PyJWTError, OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            return None
        email = claims["email"]
        if isinstance(email, str):
            normalized = email.strip().casefold()
            if normalized in self.owner_emails:
                return normalized
        return None
